"""H1 isolated FastAPI prototype with PostgreSQL persistence.

DO NOT IMPORT from the production app. Real verticals, AI, SMTP, DNS and
Hostinger are intentionally disconnected. Lab-only localhost DB required.
"""
from __future__ import annotations

import os
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from backend.h0_lab.h1_pg import LoopbackPostgres, PgRecovery


class EmailRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)


class VerifyRequest(EmailRequest):
    code: str = Field(pattern=r"^[0-9]{6}$")


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=30)


class EntryInput(BaseModel):
    entryType: Literal["ecosistema", "servizio", "progetto", "idea"]
    name: str = Field(min_length=2, max_length=160)
    customerNeed: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    dnaLink: str = Field(min_length=1)
    revenueModel: str = Field(min_length=1)
    expectedCosts: float = Field(ge=0)
    responsible: str = Field(min_length=1)
    timeHorizonDays: int = Field(ge=1, le=3650)
    risks: str = Field(min_length=1)


class EvaluationAction(BaseModel):
    action: Literal["generate", "request_details", "suspend", "approve"]


class PlanInput(BaseModel):
    objective: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    startDate: date
    targetDate: date
    budget: float = Field(ge=0)
    tasks: list[dict] = Field(default_factory=list)
    kpis: list[dict] = Field(default_factory=list)
    conditions: list[dict] = Field(default_factory=list)


class PlanAction(BaseModel):
    action: Literal["save", "advance_test"]
    plan: PlanInput | None = None


def create_h1_app(store: LoopbackPostgres, pepper: str, mailer, now=None) -> FastAPI:
    if os.getenv("H1_LAB_ONLY") != "1":
        raise RuntimeError("H1 LAB ONLY — refusing an unapproved server start")
    engine = PgRecovery(store, pepper, mailer, now)
    app = FastAPI(
        title="ECCOMI HUB — H1 PostgreSQL Recovery LAB",
        docs_url=None, redoc_url=None, openapi_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    def require_user(authorization: str | None = Header(default=None)):
        return engine.require_user(authorization)

    def require_ceo(authorization: str | None = Header(default=None)):
        return engine.require_ceo(authorization)

    def require_staff(authorization: str | None = Header(default=None)):
        return engine.require_staff(authorization)

    @app.get("/health")
    def health():
        return {
            "status": "lab-only",
            "production_ready": False,
            "backend": "local-postgresql",
        }

    @app.post("/v1/auth/request-code", status_code=202)
    def request_code(body: EmailRequest):
        return engine.request_code(body.email)

    @app.post("/v1/auth/verify-code")
    def verify_code(body: VerifyRequest):
        return engine.verify_code(body.email, body.code)

    @app.post("/v1/auth/refresh")
    def refresh(body: RefreshRequest):
        return engine.refresh(body.refresh_token)

    @app.get("/v1/auth/me")
    def me(user=Depends(require_user)):
        return {"user": user}

    @app.post("/v1/auth/logout")
    def logout(authorization: str | None = Header(default=None)):
        return engine.logout(authorization)

    @app.get("/v1/team/me")
    def team_me(user=Depends(require_user)):
        with store.connect() as con:
            row = con.execute(
                """SELECT user_id,ec_id,email,full_name,role,ecosystem_keys,active
                   FROM hub_h0.hub_profiles WHERE user_id=%s""",
                (UUID(user["id"]),),
            ).fetchone()
        if not row:
            raise HTTPException(403, "Profilo non abilitato")
        return row

    @app.get("/v1/entries")
    def list_entries(_=Depends(require_ceo)):
        with store.connect() as con:
            entries = con.execute(
                "SELECT * FROM hub_h0.hub_entries ORDER BY created_at DESC"
            ).fetchall()
        return {"entries": entries}

    @app.post("/v1/entries", status_code=201)
    def create_entry(body: EntryInput, user=Depends(require_ceo)):
        with store.connect() as con:
            row = con.execute(
                """INSERT INTO hub_h0.hub_entries
                  (entry_type,name,customer_need,objective,dna_link,revenue_model,
                   expected_costs,responsible,time_horizon_days,risks,created_by)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                  RETURNING *""",
                (
                    body.entryType, body.name.strip(), body.customerNeed.strip(),
                    body.objective.strip(), body.dnaLink.strip(),
                    body.revenueModel.strip(), body.expectedCosts,
                    body.responsible.strip(), body.timeHorizonDays,
                    body.risks.strip(), UUID(user["id"]),
                ),
            ).fetchone()
        return {"entry": row}

    @app.post("/v1/entries/{entry_id}/advance")
    def advance_entry(entry_id: UUID, _=Depends(require_ceo)):
        with store.connect() as con:
            row = con.execute(
                """UPDATE hub_h0.hub_entries
                   SET status='Valutazione',updated_at=now()
                   WHERE id=%s AND status='Da valutare' RETURNING *""",
                (entry_id,),
            ).fetchone()
        if not row:
            raise HTTPException(409, "Passaggio di stato non consentito")
        return {"entry": row}

    @app.get("/v1/entries/{entry_id}/evaluation")
    def get_evaluation(entry_id: UUID, _=Depends(require_ceo)):
        with store.connect() as con:
            row = con.execute(
                "SELECT * FROM hub_h0.hub_evaluations WHERE entry_id=%s",
                (entry_id,),
            ).fetchone()
        return {"evaluation": row}

    @app.post("/v1/entries/{entry_id}/evaluation")
    def evaluation(entry_id: UUID, body: EvaluationAction, user=Depends(require_ceo)):
        if body.action == "generate":
            # Never invent a business scoring algorithm or call a paid AI.
            raise HTTPException(
                503, "Motore di valutazione HUB non ancora certificato in H1"
            )
        decision = {
            "request_details": ("Dettagli richiesti", "Valutazione"),
            "suspend": ("Sospeso", "Sospeso"),
            "approve": ("Approvato", "Approvato"),
        }[body.action]
        with store.connect() as con:
            entry = con.execute(
                "SELECT * FROM hub_h0.hub_entries WHERE id=%s FOR UPDATE",
                (entry_id,),
            ).fetchone()
            if not entry or entry["status"] != "Valutazione":
                raise HTTPException(409, "Decisione non consentita nello stato attuale")
            eval_row = con.execute(
                """UPDATE hub_h0.hub_evaluations
                   SET decision_state=%s,decided_by=%s,decided_at=now(),
                       updated_at=now()
                   WHERE entry_id=%s RETURNING *""",
                (decision[0], UUID(user["id"]), entry_id),
            ).fetchone()
            if not eval_row:
                raise HTTPException(409, "Valutazione non trovata")
            entry = con.execute(
                """UPDATE hub_h0.hub_entries SET status=%s,updated_at=now()
                   WHERE id=%s RETURNING *""",
                (decision[1], entry_id),
            ).fetchone()
        return {"entry": entry, "evaluation": eval_row}

    @app.get("/v1/entries/{entry_id}/planning")
    def get_plan(entry_id: UUID, _=Depends(require_ceo)):
        with store.connect() as con:
            row = con.execute(
                "SELECT * FROM hub_h0.hub_project_plans WHERE entry_id=%s",
                (entry_id,),
            ).fetchone()
        return {"plan": row}

    @app.post("/v1/entries/{entry_id}/planning")
    def planning(entry_id: UUID, body: PlanAction, user=Depends(require_ceo)):
        if body.plan and body.plan.targetDate < body.plan.startDate:
            raise HTTPException(422, "La data finale deve seguire quella iniziale")
        with store.connect() as con:
            entry = con.execute(
                "SELECT * FROM hub_h0.hub_entries WHERE id=%s FOR UPDATE",
                (entry_id,),
            ).fetchone()
            if not entry:
                raise HTTPException(404, "Progetto HUB non trovato")
            if body.action == "save":
                if entry["status"] not in ("Approvato", "Progettazione"):
                    raise HTTPException(409, "Progetto non ancora approvato")
                if body.plan is None:
                    raise HTTPException(422, "Piano mancante")
                p = body.plan
                row = con.execute(
                    """INSERT INTO hub_h0.hub_project_plans
                      (entry_id,objective,owner,start_date,target_date,budget,
                       tasks,kpis,conditions,planned_by)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (entry_id) DO UPDATE SET
                        objective=excluded.objective,owner=excluded.owner,
                        start_date=excluded.start_date,
                        target_date=excluded.target_date,
                        budget=excluded.budget,tasks=excluded.tasks,
                        kpis=excluded.kpis,conditions=excluded.conditions,
                        updated_at=now()
                       RETURNING *""",
                    (
                        entry_id, p.objective, p.owner,
                        p.startDate, p.targetDate, p.budget,
                        Jsonb(p.tasks), Jsonb(p.kpis), Jsonb(p.conditions),
                        UUID(user["id"]),
                    ),
                ).fetchone()
                entry = con.execute(
                    """UPDATE hub_h0.hub_entries
                       SET status='Progettazione',updated_at=now()
                       WHERE id=%s RETURNING *""",
                    (entry_id,),
                ).fetchone()
            else:
                if entry["status"] != "Progettazione":
                    raise HTTPException(409, "Progetto non in progettazione")
                row = con.execute(
                    """UPDATE hub_h0.hub_project_plans
                       SET plan_state='In test',updated_at=now()
                       WHERE entry_id=%s RETURNING *""",
                    (entry_id,),
                ).fetchone()
                if not row:
                    raise HTTPException(409, "Piano non trovato")
                entry = con.execute(
                    """UPDATE hub_h0.hub_entries
                       SET status='Test',updated_at=now()
                       WHERE id=%s RETURNING *""",
                    (entry_id,),
                ).fetchone()
        return {"entry": entry, "plan": row}

    @app.get("/v1/ecosystems/posta/summary")
    def posta_summary(_=Depends(require_staff)):
        return {
            "source": "h1-synthetic", "safe_read_only": True,
            "generated_at": "LAB", "sample_limited": True,
            "summary": {
                "total": 0, "open": 0, "completed": 0, "sent": 0,
                "errors": 0, "manual": 0, "created_today": 0,
            },
            "by_service": {}, "recent": [],
        }

    @app.get("/v1/ecosystems/noleggio/summary")
    def noleggio_summary(_=Depends(require_staff)):
        return {
            "source": "h1-synthetic", "safe_read_only": True,
            "generated_at": "LAB",
            "summary": {
                "promotions_total": 0, "pending_approval": 0,
                "approved": 0, "active": 0,
                "expiring": 0, "expired": 0, "leads_total": 0,
                "new_leads": 0, "working_leads": 0, "contracts": 0,
                "commission_cents": 0,
            },
            "pipeline": {}, "alerts": [], "recent": [],
        }

    @app.post("/v1/ecosystems/posta/configure")
    def configure_posta(_=Depends(require_ceo)):
        raise HTTPException(503, "In H1 non è permessa alcuna connessione reale")

    return app
