"""H0 isolated, synthetic-only replacement for the HUB auth/data boundary.

This module is NOT imported by the production HUB backend. Never point it to
production credentials or serve it to the public internet.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Protocol

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

OTP_TTL = 600
ACCESS_TTL = 3600
REFRESH_TTL = 86400
RESEND_COOLDOWN = 60
MAX_ATTEMPTS = 5


class Mailer(Protocol):
    def send_code(self, email: str, code: str) -> None: ...


class DisabledMailer:
    def send_code(self, email: str, code: str) -> None:
        raise RuntimeError("H0 has no configured synthetic mail sink")


class EmailBody(BaseModel):
    email: str


class VerifyBody(EmailBody):
    code: str = Field(pattern=r"^[0-9]{6}$")


class RefreshBody(BaseModel):
    refresh_token: str = Field(min_length=30)


class Database:
    """One local SQLite database. Only synthetic .invalid profiles are allowed."""

    def __init__(self, path: str):
        if path == ":memory:":
            raise ValueError("Use a temporary file, not :memory: (per-request connections)")
        self.path = path
        self._create_tables()

    @contextmanager
    def connect(self, write: bool = False):
        con = sqlite3.connect(self.path, timeout=5)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        try:
            if write:
                con.execute("BEGIN IMMEDIATE")
            yield con
            if write:
                con.commit()
        except BaseException:
            if write:
                con.rollback()
            raise
        finally:
            con.close()

    def _create_tables(self):
        with self.connect(write=True) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS hub_profiles (
                    user_id TEXT PRIMARY KEY, ec_id TEXT UNIQUE,
                    email TEXT NOT NULL UNIQUE, full_name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('ceo','manager','operator')),
                    ecosystem_keys TEXT NOT NULL DEFAULT '[]',
                    active INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS hub_entries (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL,
                    status TEXT NOT NULL, created_by TEXT NOT NULL
                    REFERENCES hub_profiles(user_id)
                );
                CREATE TABLE IF NOT EXISTS hub_evaluations (
                    entry_id TEXT PRIMARY KEY REFERENCES hub_entries(id),
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS hub_events (
                    id TEXT PRIMARY KEY, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS hub_manager_delegations (
                    user_id TEXT PRIMARY KEY REFERENCES hub_profiles(user_id),
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS hub_project_plans (
                    entry_id TEXT PRIMARY KEY REFERENCES hub_entries(id),
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS h0_challenges (
                    email TEXT PRIMARY KEY, code_digest TEXT NOT NULL,
                    issued_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS h0_sessions (
                    access_digest TEXT PRIMARY KEY,
                    refresh_digest TEXT NOT NULL UNIQUE,
                    user_id TEXT NOT NULL REFERENCES hub_profiles(user_id),
                    access_expires_at INTEGER NOT NULL,
                    refresh_expires_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS h0_sessions_user_idx
                    ON h0_sessions(user_id);
            """)

    def seed_synthetic(self, email: str, role: str = "ceo") -> str:
        email = email.strip().lower()
        if not email.endswith(".invalid"):
            raise ValueError("H0 fixture emails must end with .invalid")
        if role not in ("ceo", "manager", "operator"):
            raise ValueError("Unknown role")
        user_id = str(uuid.uuid4())
        with self.connect(write=True) as db:
            db.execute(
                "INSERT INTO hub_profiles (user_id,email,full_name,role) VALUES (?,?,?,?)",
                (user_id, email, "Synthetic H0", role),
            )
        return user_id

    def profile(self, db: sqlite3.Connection, email: str):
        return db.execute(
            "SELECT user_id,email,full_name,role,active FROM hub_profiles WHERE email=?",
            (email,),
        ).fetchone()


class Recovery:
    def __init__(self, db: Database, pepper: str, mailer: Mailer,
                 now: Callable[[], int] | None = None):
        if len(pepper) < 32:
            raise ValueError("H0 pepper must contain at least 32 characters")
        self.db = db
        self.key = pepper.encode("utf-8")
        self.mailer = mailer
        self.now = now or (lambda: int(time.time()))

    @staticmethod
    def _email(value: str) -> str:
        email = value.strip().lower()
        if len(email) > 254 or not email.endswith(".invalid") or "@" not in email:
            raise HTTPException(400, "H0 accetta soltanto account sintetici .invalid")
        return email

    def _digest(self, purpose: str, value: str) -> str:
        return hmac.new(self.key, (purpose + ":" + value).encode(),
                        hashlib.sha256).hexdigest()

    @staticmethod
    def _public_user(profile):
        return {
            "id": profile["user_id"], "email": profile["email"],
            "full_name": profile["full_name"], "role": profile["role"],
        }

    def request_code(self, value: str):
        email, now = self._email(value), self.now()
        code = f"{secrets.randbelow(1_000_000):06d}"
        digest = self._digest("otp:" + email, code)
        with self.db.connect(write=True) as db:
            profile = self.db.profile(db, email)
            if profile is None or not profile["active"]:
                return {"accepted": True}  # Do not reveal whether profile exists
            previous = db.execute(
                "SELECT issued_at FROM h0_challenges WHERE email=?", (email,)
            ).fetchone()
            if previous and now - previous["issued_at"] < RESEND_COOLDOWN:
                raise HTTPException(429, "Riprova tra un minuto")
            db.execute(
                """INSERT INTO h0_challenges(email,code_digest,issued_at,expires_at,attempts)
                   VALUES (?,?,?,?,0)
                   ON CONFLICT(email) DO UPDATE SET code_digest=excluded.code_digest,
                   issued_at=excluded.issued_at,expires_at=excluded.expires_at,attempts=0""",
                (email, digest, now, now + OTP_TTL),
            )
            # A failed send rolls back challenge creation. H0 mailer is injected;
            # there is no SMTP client, provider key, or external network access.
            self.mailer.send_code(email, code)
        return {"accepted": True}

    def _create_session(self, db, profile):
        now = self.now()
        access = secrets.token_urlsafe(36)
        refresh = secrets.token_urlsafe(48)
        db.execute(
            """INSERT INTO h0_sessions
               (access_digest,refresh_digest,user_id,access_expires_at,refresh_expires_at)
               VALUES (?,?,?,?,?)""",
            (self._digest("access", access), self._digest("refresh", refresh),
             profile["user_id"], now + ACCESS_TTL, now + REFRESH_TTL),
        )
        return {
            "access_token": access, "refresh_token": refresh,
            "expires_in": ACCESS_TTL, "expires_at": now + ACCESS_TTL,
            "user": self._public_user(profile),
        }

    def verify_code(self, value: str, code: str):
        email, now = self._email(value), self.now()
        with self.db.connect(write=True) as db:
            challenge = db.execute(
                "SELECT * FROM h0_challenges WHERE email=?", (email,)
            ).fetchone()
            profile = self.db.profile(db, email)
            if (not challenge or not profile or not profile["active"] or
                    challenge["expires_at"] <= now or challenge["attempts"] >= MAX_ATTEMPTS):
                raise HTTPException(401, "Codice non valido oppure scaduto")
            good = hmac.compare_digest(challenge["code_digest"],
                                       self._digest("otp:" + email, code))
            if not good:
                attempts = challenge["attempts"] + 1
                if attempts >= MAX_ATTEMPTS:
                    db.execute("DELETE FROM h0_challenges WHERE email=?", (email,))
                else:
                    db.execute("UPDATE h0_challenges SET attempts=? WHERE email=?",
                               (attempts, email))
                # Do not raise until the failed attempt has been committed.
            else:
                db.execute("DELETE FROM h0_challenges WHERE email=?", (email,))
                return self._create_session(db, profile)
        raise HTTPException(401, "Codice non valido oppure scaduto")

    def refresh(self, token: str):
        digest, now = self._digest("refresh", token), self.now()
        with self.db.connect(write=True) as db:
            session = db.execute(
                "SELECT * FROM h0_sessions WHERE refresh_digest=?", (digest,)
            ).fetchone()
            if not session or session["refresh_expires_at"] <= now:
                raise HTTPException(401, "Sessione scaduta")
            profile = db.execute(
                "SELECT user_id,email,full_name,role,active FROM hub_profiles WHERE user_id=?",
                (session["user_id"],),
            ).fetchone()
            if not profile or not profile["active"]:
                raise HTTPException(403, "Utente non abilitato")
            db.execute("DELETE FROM h0_sessions WHERE refresh_digest=?", (digest,))
            return self._create_session(db, profile)

    def user(self, authorization: str | None):
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "Sessione mancante")
        token = authorization[7:].strip()
        if len(token) < 30:
            raise HTTPException(401, "Sessione non valida")
        digest, now = self._digest("access", token), self.now()
        with self.db.connect() as db:
            profile = db.execute(
                """SELECT p.user_id,p.email,p.full_name,p.role,p.active
                   FROM h0_sessions s JOIN hub_profiles p ON p.user_id=s.user_id
                   WHERE s.access_digest=? AND s.access_expires_at>?""",
                (digest, now),
            ).fetchone()
            if not profile or not profile["active"]:
                raise HTTPException(401, "Sessione scaduta o non valida")
            return self._public_user(profile)

    def logout(self, authorization: str | None):
        self.user(authorization)
        with self.db.connect(write=True) as db:
            db.execute("DELETE FROM h0_sessions WHERE access_digest=?",
                       (self._digest("access", authorization[7:].strip()),))
        return {"revoked": True}


def create_app(db: Database, pepper: str, mailer: Mailer,
               now: Callable[[], int] | None = None) -> FastAPI:
    """Strictly lab-only; cannot accidentally become a production entrypoint."""
    if os.getenv("H0_LAB_ONLY") != "1":
        raise RuntimeError("H0_LAB_ONLY=1 required; H0 is not production ready")
    engine = Recovery(db, pepper, mailer, now)
    app = FastAPI(title="ECCOMI HUB H0 Synthetic Recovery Lab")

    def authenticated(authorization: str | None = Header(default=None)):
        return engine.user(authorization)

    @app.get("/health")
    def health():
        return {"status": "lab-only", "production_ready": False}

    @app.post("/v1/auth/request-code", status_code=202)
    def request_code(payload: EmailBody):
        return engine.request_code(payload.email)

    @app.post("/v1/auth/verify-code")
    def verify_code(payload: VerifyBody):
        return engine.verify_code(payload.email, payload.code)

    @app.post("/v1/auth/refresh")
    def refresh(payload: RefreshBody):
        return engine.refresh(payload.refresh_token)

    @app.get("/v1/auth/me")
    def me(user=Depends(authenticated)):
        return {"user": user}

    @app.post("/v1/auth/logout")
    def logout(authorization: str | None = Header(default=None)):
        return engine.logout(authorization)

    @app.get("/v1/entries")
    def entries(user=Depends(authenticated)):
        if user["role"] != "ceo":
            raise HTTPException(403, "Operazione riservata al CEO")
        with db.connect() as conn:
            rows = conn.execute(
                "SELECT id,name,status,created_by FROM hub_entries ORDER BY name"
            ).fetchall()
        return {"entries": [dict(row) for row in rows]}

    @app.get("/v1/ecosystems/posta/summary")
    def posta(user=Depends(authenticated)):
        if user["role"] == "operator":
            raise HTTPException(403, "Permesso insufficiente")
        return {
            "source": "h0-synthetic-fixture", "safe_read_only": True,
            "generated_at": "LAB", "sample_limited": True,
            "summary": {
                "total": 0, "open": 0, "completed": 0, "sent": 0,
                "errors": 0, "manual": 0, "created_today": 0,
            },
            "by_service": {}, "recent": [],
        }

    @app.get("/v1/ecosystems/noleggio/summary")
    def noleggio(user=Depends(authenticated)):
        if user["role"] == "operator":
            raise HTTPException(403, "Permesso insufficiente")
        return {
            "source": "h0-synthetic-fixture", "safe_read_only": True,
            "generated_at": "LAB", "summary": {
                "promotions_total": 0, "pending_approval": 0, "approved": 0,
                "active": 0, "expiring": 0, "expired": 0,
                "leads_total": 0, "new_leads": 0, "working_leads": 0,
                "contracts": 0, "commission_cents": 0,
            },
            "pipeline": {}, "alerts": [], "recent": [],
        }

    return app
