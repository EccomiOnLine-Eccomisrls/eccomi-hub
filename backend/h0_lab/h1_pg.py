"""H1: isolated PostgreSQL-backed HUB auth adapter.

Only for synthetic local tests. Never imported from backend.app.main.
Every connection is blocked unless its host is loopback.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from contextlib import contextmanager
from typing import Callable

import psycopg
from fastapi import HTTPException
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

OTP_TTL = 600
ACCESS_TTL = 3600
REFRESH_TTL = 86400
RESEND_COOLDOWN = 60
MAX_ATTEMPTS = 5


class LoopbackPostgres:
    """Fail closed: H1 cannot connect to Hostinger, Supabase or Render."""

    def __init__(self, dsn: str):
        config = conninfo_to_dict(dsn)
        host = config.get("host")
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("H1 accepts only explicit local PostgreSQL hosts")
        if not config.get("dbname"):
            raise ValueError("H1 database name is required")
        self.dsn = dsn

    @contextmanager
    def connect(self):
        with psycopg.connect(
            self.dsn, connect_timeout=3, row_factory=dict_row
        ) as con:
            yield con


class PgRecovery:
    """Opaque sessions and OTPs stored only as keyed HMAC digests."""

    def __init__(
        self,
        store: LoopbackPostgres,
        pepper: str,
        mailer,
        now: Callable[[], int] | None = None,
    ):
        if len(pepper) < 32:
            raise ValueError("H1 pepper must be 32+ chars")
        self.store = store
        self.key = pepper.encode("utf-8")
        self.mailer = mailer
        self.now = now or (lambda: int(time.time()))

    @staticmethod
    def normalize_email(value: str) -> str:
        value = value.strip().lower()
        if (
            len(value) > 254
            or not value.endswith(".invalid")
            or value.count("@") != 1
            or not value.split("@")[0]
        ):
            raise HTTPException(400, "H1 accetta solo utenti sintetici .invalid")
        return value

    def digest(self, namespace: str, value: str) -> str:
        return hmac.new(
            self.key, (namespace + ":" + value).encode("utf-8"), hashlib.sha256
        ).hexdigest()

    @staticmethod
    def public_user(profile: dict) -> dict:
        return {
            "id": str(profile["user_id"]),
            "email": profile["email"],
            "full_name": profile["full_name"],
            "role": profile["role"],
        }

    def request_code(self, value: str) -> dict:
        email = self.normalize_email(value)
        now = self.now()
        code = f"{secrets.randbelow(1_000_000):06d}"
        digest = self.digest("otp:" + email, code)
        with self.store.connect() as con:
            profile = con.execute(
                "SELECT user_id, active FROM hub_h0.hub_profiles WHERE email=%s",
                (email,),
            ).fetchone()
            if profile is None or not profile["active"]:
                return {"accepted": True}
            issued = con.execute(
                """INSERT INTO hub_h0.h0_challenges
                   (email,code_digest,issued_at,expires_at,attempts)
                   VALUES (%s,%s,%s,%s,0)
                   ON CONFLICT(email) DO UPDATE SET
                    code_digest=excluded.code_digest,
                    issued_at=excluded.issued_at,
                    expires_at=excluded.expires_at,
                    attempts=0
                   WHERE hub_h0.h0_challenges.issued_at <=
                     excluded.issued_at - %s
                   RETURNING email""",
                (email, digest, now, now + OTP_TTL, RESEND_COOLDOWN),
            ).fetchone()
            if not issued:
                raise HTTPException(429, "Riprova tra un minuto")
            # This is injected in tests. No real mail or provider calls from H1.
            # On transport error the DB transaction rolls back.
            try:
                self.mailer.send_code(email, code)
            except Exception:
                raise HTTPException(503, "Invio codice non disponibile") from None
        return {"accepted": True}

    def _create_session(self, con, profile: dict) -> dict:
        now = self.now()
        access = secrets.token_urlsafe(36)
        refresh = secrets.token_urlsafe(48)
        con.execute(
            """INSERT INTO hub_h0.h0_sessions
               (access_digest,refresh_digest,user_id,access_expires_at,refresh_expires_at)
               VALUES (%s,%s,%s,%s,%s)""",
            (
                self.digest("access", access),
                self.digest("refresh", refresh),
                profile["user_id"],
                now + ACCESS_TTL,
                now + REFRESH_TTL,
            ),
        )
        return {
            "access_token": access,
            "refresh_token": refresh,
            "expires_in": ACCESS_TTL,
            "expires_at": now + ACCESS_TTL,
            "user": self.public_user(profile),
        }

    def verify_code(self, value: str, code: str) -> dict:
        email, now = self.normalize_email(value), self.now()
        created = None
        with self.store.connect() as con:
            challenge = con.execute(
                "SELECT * FROM hub_h0.h0_challenges WHERE email=%s FOR UPDATE",
                (email,),
            ).fetchone()
            profile = con.execute(
                """SELECT user_id,email,full_name,role,active
                   FROM hub_h0.hub_profiles WHERE email=%s""",
                (email,),
            ).fetchone()
            if (
                challenge is not None
                and profile is not None
                and profile["active"]
                and challenge["expires_at"] > now
                and challenge["attempts"] < MAX_ATTEMPTS
            ):
                correct = hmac.compare_digest(
                    challenge["code_digest"], self.digest("otp:" + email, code)
                )
                if correct:
                    con.execute(
                        "DELETE FROM hub_h0.h0_challenges WHERE email=%s",
                        (email,),
                    )
                    created = self._create_session(con, profile)
                elif challenge["attempts"] + 1 >= MAX_ATTEMPTS:
                    con.execute(
                        "DELETE FROM hub_h0.h0_challenges WHERE email=%s", (email,)
                    )
                else:
                    con.execute(
                        """UPDATE hub_h0.h0_challenges SET attempts=attempts+1
                           WHERE email=%s""",
                        (email,),
                    )
        if created is None:
            raise HTTPException(401, "Codice non valido oppure scaduto")
        return created

    def require_user(self, authorization: str | None) -> dict:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "Sessione mancante")
        token = authorization[7:].strip()
        if len(token) < 30:
            raise HTTPException(401, "Sessione scaduta o non valida")
        with self.store.connect() as con:
            profile = con.execute(
                """SELECT p.user_id,p.email,p.full_name,p.role,p.active
                   FROM hub_h0.h0_sessions AS s
                   INNER JOIN hub_h0.hub_profiles AS p ON p.user_id=s.user_id
                   WHERE s.access_digest=%s AND s.access_expires_at>%s
                   AND p.active=true""",
                (self.digest("access", token), self.now()),
            ).fetchone()
        if not profile:
            raise HTTPException(401, "Sessione scaduta o non valida")
        return self.public_user(profile)

    def refresh(self, token: str) -> dict:
        now = self.now()
        with self.store.connect() as con:
            row = con.execute(
                """SELECT user_id,refresh_expires_at
                   FROM hub_h0.h0_sessions
                   WHERE refresh_digest=%s FOR UPDATE""",
                (self.digest("refresh", token),),
            ).fetchone()
            if not row or row["refresh_expires_at"] <= now:
                raise HTTPException(401, "Sessione scaduta")
            profile = con.execute(
                """SELECT user_id,email,full_name,role,active
                   FROM hub_h0.hub_profiles WHERE user_id=%s""",
                (row["user_id"],),
            ).fetchone()
            if not profile or not profile["active"]:
                raise HTTPException(403, "Utente non abilitato")
            con.execute(
                "DELETE FROM hub_h0.h0_sessions WHERE refresh_digest=%s",
                (self.digest("refresh", token),),
            )
            return self._create_session(con, profile)

    def logout(self, authorization: str | None) -> dict:
        self.require_user(authorization)
        with self.store.connect() as con:
            con.execute(
                "DELETE FROM hub_h0.h0_sessions WHERE access_digest=%s",
                (self.digest("access", authorization[7:].strip()),),
            )
        return {"revoked": True}

    def require_ceo(self, authorization: str | None) -> dict:
        user = self.require_user(authorization)
        if user["role"] != "ceo":
            raise HTTPException(403, "Operazione riservata al CEO")
        return user

    def require_staff(self, authorization: str | None) -> dict:
        user = self.require_user(authorization)
        if user["role"] == "operator":
            raise HTTPException(403, "Operazione non autorizzata")
        return user
