"""H1 against temporary GitHub Actions PostgreSQL 17 only.

No test credentials, addresses, tokens or passwords from actual ECCOMI.
"""
from __future__ import annotations

import os
import uuid
from datetime import date

import psycopg
import pytest
from fastapi.testclient import TestClient

from backend.h0_lab.h1_api import create_h1_app
from backend.h0_lab.h1_pg import (
    ACCESS_TTL, OTP_TTL, RESEND_COOLDOWN, LoopbackPostgres,
)


class Clock:
    def __init__(self):
        self.value = 2_000_000_000

    def now(self):
        return self.value

    def move(self, n: int):
        self.value += n


class MailSink:
    def __init__(self):
        self.deliveries = []

    def send_code(self, email, code):
        self.deliveries.append((email, code))

    def last(self):
        return self.deliveries[-1][1]


@pytest.fixture(scope="module")
def store():
    dsn = os.getenv("H1_TEST_PG_DSN")
    if not dsn:
        pytest.skip("Only CI ephemeral PostgreSQL integration tests use H1_TEST_PG_DSN")
    candidate = LoopbackPostgres(dsn)
    from pathlib import Path
    sql = (
        Path(__file__).resolve().parents[1]
        / "migrations" / "001_postgres_target.sql"
    ).read_text(encoding="utf-8")
    with psycopg.connect(dsn, autocommit=True) as con:
        con.execute(sql)
    return candidate


@pytest.fixture()
def lab(store, monkeypatch):
    monkeypatch.setenv("H1_LAB_ONLY", "1")
    clock, sink = Clock(), MailSink()
    with store.connect() as con:
        con.execute("TRUNCATE TABLE hub_h0.hub_profiles CASCADE")
        for role in ("ceo", "manager", "operator"):
            con.execute(
                """INSERT INTO hub_h0.hub_profiles
                   (user_id,email,full_name,role)
                   VALUES (%s,%s,%s,%s)""",
                (
                    uuid.uuid4(), role + "@h1.invalid", "Synthetic " + role,
                    role,
                ),
            )
    client = TestClient(create_h1_app(
        store, pepper="h1-only-fixture-key-not-for-production-12345",
        mailer=sink, now=clock.now,
    ))
    return client, store, clock, sink


def code_for(lab, role="ceo"):
    client, _, _, sink = lab
    email = role + "@h1.invalid"
    r = client.post("/v1/auth/request-code", json={"email": email})
    assert r.status_code == 202, r.text
    return sink.last()


def session_for(lab, role="ceo"):
    client, _, _, _ = lab
    code = code_for(lab, role)
    r = client.post("/v1/auth/verify-code", json={
        "email": role + "@h1.invalid", "code": code
    })
    assert r.status_code == 200, r.text
    return r.json()


def auth(token: str) -> dict:
    return {"Authorization": "Bearer " + token}


def test_only_loopback_allowed():
    with pytest.raises(ValueError):
        LoopbackPostgres("host=db.prod.invalid dbname=live user=postgres")
    with pytest.raises(ValueError):
        LoopbackPostgres("dbname=lab user=postgres")


def test_requires_lab_flag(store, monkeypatch):
    monkeypatch.setenv("H1_LAB_ONLY", "0")
    with pytest.raises(RuntimeError):
        create_h1_app(store, "h1-only-fixture-key-not-for-production-12345", MailSink())


def test_no_real_mail_no_profile_enumeration(lab):
    client, _, _, sink = lab
    assert client.post("/v1/auth/request-code", json={
        "email": "ceo@example.com"
    }).status_code == 400
    assert client.post("/v1/auth/request-code", json={
        "email": "unknown@h1.invalid"
    }).json() == {"accepted": True}
    assert sink.deliveries == []


def test_otp_single_use_and_role(lab):
    client, _, _, _ = lab
    code = code_for(lab)
    payload = {"email": "ceo@h1.invalid", "code": code}
    ok = client.post("/v1/auth/verify-code", json=payload)
    assert ok.status_code == 200
    user = client.get("/v1/team/me", headers=auth(ok.json()["access_token"]))
    assert user.status_code == 200
    assert user.json()["role"] == "ceo"
    assert client.post("/v1/auth/verify-code", json=payload).status_code == 401


def test_wrong_guesses_and_expiry(lab):
    client, _, clock, _ = lab
    code = code_for(lab)
    wrong = "999999" if code != "999999" else "888888"
    for _ in range(5):
        assert client.post("/v1/auth/verify-code", json={
            "email": "ceo@h1.invalid", "code": wrong
        }).status_code == 401
    assert client.post("/v1/auth/verify-code", json={
        "email": "ceo@h1.invalid", "code": code
    }).status_code == 401
    clock.move(RESEND_COOLDOWN + 1)
    new_code = code_for(lab)
    clock.move(OTP_TTL + 1)
    assert client.post("/v1/auth/verify-code", json={
        "email": "ceo@h1.invalid", "code": new_code
    }).status_code == 401


def test_cooldown(lab):
    client, _, _, _ = lab
    code_for(lab)
    assert client.post("/v1/auth/request-code", json={
        "email": "ceo@h1.invalid"
    }).status_code == 429


def test_refresh_rotates_and_logout(lab):
    client, _, _, _ = lab
    first = session_for(lab)
    new = client.post("/v1/auth/refresh", json={
        "refresh_token": first["refresh_token"]
    })
    assert new.status_code == 200, new.text
    second = new.json()
    assert first["access_token"] != second["access_token"]
    assert client.get("/v1/auth/me", headers=auth(
        first["access_token"]
    )).status_code == 401
    assert client.post("/v1/auth/refresh", json={
        "refresh_token": first["refresh_token"]
    }).status_code == 401
    assert client.post("/v1/auth/logout", headers=auth(
        second["access_token"]
    )).status_code == 200
    assert client.get("/v1/auth/me", headers=auth(
        second["access_token"]
    )).status_code == 401


def test_expired_access_and_disabled_profile(lab):
    client, store, clock, _ = lab
    first = session_for(lab)
    clock.move(ACCESS_TTL + 1)
    assert client.get("/v1/auth/me", headers=auth(
        first["access_token"]
    )).status_code == 401
    refreshed = client.post("/v1/auth/refresh", json={
        "refresh_token": first["refresh_token"]
    }).json()
    with store.connect() as con:
        con.execute("UPDATE hub_h0.hub_profiles SET active=false WHERE email=%s",
                    ("ceo@h1.invalid",))
    assert client.get("/v1/auth/me", headers=auth(
        refreshed["access_token"]
    )).status_code == 401
    assert client.post("/v1/auth/refresh", json={
        "refresh_token": refreshed["refresh_token"]
    }).status_code == 403


def test_ceo_entries_and_role_restrictions(lab):
    client, _, _, _ = lab
    operator = session_for(lab, "operator")
    headers = auth(operator["access_token"])
    assert client.get("/v1/entries", headers=headers).status_code == 403
    assert client.get("/v1/ecosystems/posta/summary", headers=headers).status_code == 403
    manager = session_for(lab, "manager")
    mheaders = auth(manager["access_token"])
    assert client.get("/v1/entries", headers=mheaders).status_code == 403
    assert client.get("/v1/ecosystems/noleggio/summary", headers=mheaders).status_code == 200

    ceo = session_for(lab)
    headers = auth(ceo["access_token"])
    data = {
        "entryType": "progetto", "name": "Progetto sintetico",
        "customerNeed": "Verifica lab", "objective": "Test",
        "dnaLink": "ECCOMI", "revenueModel": "Lab",
        "expectedCosts": 0, "responsible": "CEO",
        "timeHorizonDays": 10, "risks": "Solo dati sintetici",
    }
    created = client.post("/v1/entries", json=data, headers=headers)
    assert created.status_code == 201, created.text
    entry_id = created.json()["entry"]["id"]
    assert len(client.get("/v1/entries", headers=headers).json()["entries"]) == 1
    assert client.post(
        f"/v1/entries/{entry_id}/advance", headers=headers, json={}
    ).json()["entry"]["status"] == "Valutazione"
    assert client.post(
        f"/v1/entries/{entry_id}/evaluation",
        headers=headers, json={"action": "generate"}
    ).status_code == 503
    assert client.post(
        "/v1/ecosystems/posta/configure",
        headers=headers, json={"service_key": "fake"}
    ).status_code == 503
    return_value = client.get("/v1/ecosystems/noleggio/summary", headers=headers)
    assert return_value.json()["source"] == "h1-synthetic"


def test_existing_evaluation_decision_and_plan(lab):
    client, store, _, _ = lab
    ceo = session_for(lab)
    headers = auth(ceo["access_token"])
    with store.connect() as con:
        ceo_id = con.execute(
            "SELECT user_id FROM hub_h0.hub_profiles WHERE email=%s",
            ("ceo@h1.invalid",),
        ).fetchone()["user_id"]
        entry_id = uuid.uuid4()
        con.execute(
            """INSERT INTO hub_h0.hub_entries
               (id,entry_type,name,customer_need,objective,dna_link,revenue_model,
                expected_costs,responsible,time_horizon_days,risks,created_by,status)
               VALUES (%s,'idea','Lab valutation','Need','Goal','ECCOMI','Fake',
                       0,'CEO',30,'None',%s,'Valutazione')""",
            (entry_id, ceo_id),
        )
        con.execute(
            """INSERT INTO hub_h0.hub_evaluations
               (entry_id,need_score,dna_score,revenue_score,feasibility_score,
                risk_control_score,total_score,traffic_light,evaluated_by)
               VALUES (%s,3,3,3,3,3,60,'Giallo',%s)""",
            (entry_id, ceo_id),
        )
    decision = client.post(
        f"/v1/entries/{entry_id}/evaluation",
        headers=headers, json={"action": "approve"},
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["entry"]["status"] == "Approvato"
    plan = {
        "action": "save",
        "plan": {
            "objective": "H1 lab", "owner": "CEO",
            "startDate": "2027-01-01", "targetDate": "2027-01-31",
            "budget": 0, "tasks": [], "kpis": [], "conditions": [],
        },
    }
    saved = client.post(
        f"/v1/entries/{entry_id}/planning", headers=headers, json=plan
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["entry"]["status"] == "Progettazione"
    retrieved = client.get(
        f"/v1/entries/{entry_id}/planning", headers=headers
    )
    assert retrieved.json()["plan"]["objective"] == "H1 lab"
    advanced = client.post(
        f"/v1/entries/{entry_id}/planning",
        headers=headers, json={"action": "advance_test"}
    )
    assert advanced.status_code == 200, advanced.text
    assert advanced.json()["entry"]["status"] == "Test"
    assert advanced.json()["plan"]["plan_state"] == "In test"


def test_transport_failure_rolls_back_code(lab):
    client, store, _, _ = lab
    from backend.h0_lab.h1_api import create_h1_app

    class BrokenSender:
        def send_code(self, *_):
            raise OSError("synthetic transport issue")

    broken = TestClient(create_h1_app(
        store, "h1-only-fixture-key-not-for-production-12345",
        BrokenSender(),
    ))
    assert broken.post("/v1/auth/request-code", json={
        "email": "ceo@h1.invalid"
    }).status_code == 503
    with store.connect() as con:
        count = con.execute(
            "SELECT count(*) AS n FROM hub_h0.h0_challenges WHERE email=%s",
            ("ceo@h1.invalid",),
        ).fetchone()["n"]
    assert count == 0


def test_six_tables_present(store):
    with store.connect() as con:
        names = {
            row["table_name"]
            for row in con.execute(
                """SELECT table_name FROM information_schema.tables
                   WHERE table_schema='hub_h0' AND table_name LIKE 'hub_%'"""
            ).fetchall()
        }
    assert names == {
        "hub_profiles", "hub_entries", "hub_evaluations", "hub_events",
        "hub_manager_delegations", "hub_project_plans",
    }
