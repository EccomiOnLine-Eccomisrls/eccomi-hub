"""H3-G.4-A guards and CI-only synthetic PostgreSQL integration.

No Hostinger network access, production credentials, real recipients or mail.
The CI PostgreSQL service is disposable and localhost-only. For H3's private
hostname test, a test-only psycopg.connect bridge redirects strictly to this
disposable CI database; that redirect is NEVER in application code.
"""
from __future__ import annotations

import os
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg import sql

from backend.h0_lab.h1_pg import LoopbackPostgres
from backend.h0_lab.h3_staging import (
    H3_HOST,
    H3PrivatePostgres,
    H3SyntheticOtpSink,
    _FORBIDDEN_PG_ENV,
    create_h3_synthetic_app,
    require_h3_synthetic_mode,
)

PEPPER = "h3-only-CI-fake-pepper-please-never-deploy-1234567"
PASSWORD = "h3-ci-only-not-for-hostinger-password-123456"
VALID_DSN = make_conninfo(
    host=H3_HOST, port=5432, dbname="hub_staging",
    user="hub_stage_admin", password=PASSWORD,
)


@pytest.fixture()
def gates(monkeypatch):
    for name in _FORBIDDEN_PG_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("H1_LAB_ONLY", "1")
    monkeypatch.setenv("H3_STAGING_ONLY", "1")


def test_h3_requires_two_explicit_flags(monkeypatch):
    monkeypatch.delenv("H1_LAB_ONLY", raising=False)
    monkeypatch.delenv("H3_STAGING_ONLY", raising=False)
    with pytest.raises(RuntimeError, match="H3 requires"):
        H3PrivatePostgres(VALID_DSN)
    monkeypatch.setenv("H1_LAB_ONLY", "1")
    with pytest.raises(RuntimeError, match="H3 requires"):
        H3PrivatePostgres(VALID_DSN)
    monkeypatch.setenv("H3_STAGING_ONLY", "1")
    require_h3_synthetic_mode()


@pytest.mark.parametrize("changes", [
    {"host": "127.0.0.1"},
    {"host": "localhost"},
    {"host": "db.prod.invalid"},
    {"dbname": "postgres"},
    {"dbname": "h1_lab"},
    {"user": "postgres"},
    {"port": "6432"},
    {"password": "short"},
    {"hostaddr": "127.0.0.1"},
    {"service": "some-other-cluster"},
    {"options": "-c search_path=public"},
    {"sslmode": "require"},
])
def test_fail_closed_dsn_rejects_other_targets(gates, changes):
    config = dict(host=H3_HOST, port=5432, dbname="hub_staging",
                  user="hub_stage_admin", password=PASSWORD)
    config.update(changes)
    with pytest.raises(ValueError):
        H3PrivatePostgres(make_conninfo(**config))


def test_h3_does_not_weaken_h1_loopback_guard(gates):
    with pytest.raises(ValueError, match="explicit local PostgreSQL"):
        LoopbackPostgres(VALID_DSN)
    assert H3PrivatePostgres(VALID_DSN).dsn
    with pytest.raises(ValueError):
        H3PrivatePostgres("")


@pytest.mark.parametrize("name", sorted(_FORBIDDEN_PG_ENV))
def test_libpq_overrides_blocked_at_init_and_connect(gates, monkeypatch, name):
    store = H3PrivatePostgres(VALID_DSN)
    monkeypatch.setenv(name, "unsafe")
    with pytest.raises(RuntimeError, match="ambient libpq"):
        H3PrivatePostgres(VALID_DSN)
    with pytest.raises(RuntimeError, match="ambient libpq"):
        with store.connect():
            pass


def test_synthetic_sink_never_sends_real_emails(gates):
    sink = H3SyntheticOtpSink()
    sink.send_code("ceo@h3.invalid", "000001")
    assert sink.deliveries == [("ceo@h3.invalid", "000001")]
    for email in (
        "ceo@example.com", "ceo@h3.invalid.example.com",
        "ceo@h1.invalid", "ceo@eccomionline.com", "ceo@h3.invalid\nBcc: a",
    ):
        with pytest.raises(ValueError):
            sink.send_code(email, "123456")
    with pytest.raises(ValueError):
        sink.send_code("ceo@h3.invalid", "123")


def test_app_accepts_only_strict_staging_store_and_sink(gates):
    store = H3PrivatePostgres(VALID_DSN)
    with pytest.raises(TypeError):
        create_h3_synthetic_app(
            LoopbackPostgres("host=127.0.0.1 dbname=h1_lab user=postgres"),
            PEPPER, H3SyntheticOtpSink(),
        )
    with pytest.raises(TypeError):
        create_h3_synthetic_app(store, PEPPER, object())
    with pytest.raises(ValueError, match="pepper"):
        create_h3_synthetic_app(store, "too-short", H3SyntheticOtpSink())


@pytest.fixture(scope="module")
def ci_postgres():
    """Only Actions' disposable localhost PostgreSQL service, NEVER Hostinger."""
    dsn = os.environ.get("H1_TEST_PG_DSN")
    if not dsn:
        pytest.skip("H3 live SQL test runs only on ephemeral CI PostgreSQL")
    params = conninfo_to_dict(dsn)
    if params.get("host") not in ("127.0.0.1", "localhost") or (
        params.get("dbname") != "h1_lab" or params.get("user") != "postgres"
    ):
        pytest.fail("Unsafe CI PostgreSQL target; refusing database creation")

    with psycopg.connect(dsn, autocommit=True) as con:
        con.execute(sql.SQL("CREATE ROLE hub_stage_admin LOGIN PASSWORD {}")
                    .format(sql.Literal(PASSWORD)))
        con.execute("CREATE DATABASE hub_staging OWNER hub_stage_admin")

    stage_dsn = make_conninfo(
        host="127.0.0.1", port=params.get("port", "5432"),
        dbname="hub_staging", user="hub_stage_admin", password=PASSWORD,
    )
    migration = (Path(__file__).resolve().parents[1]
                 / "migrations" / "001_postgres_target.sql").read_text()
    seed = (Path(__file__).resolve().parents[1]
            / "migrations" / "002_h3_synthetic_seed.sql").read_text()
    with psycopg.connect(stage_dsn, autocommit=True) as con:
        con.execute(migration)
        con.execute(seed)
    return stage_dsn, seed, dsn


def test_six_table_synthetic_seed_and_guard(ci_postgres):
    stage_dsn, seed, admin_dsn = ci_postgres
    with psycopg.connect(stage_dsn) as con:
        names = {row[0] for row in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='hub_h0' AND table_name LIKE 'hub_%'"
        ).fetchall()}
        assert names == {
            "hub_profiles", "hub_entries", "hub_evaluations",
            "hub_events", "hub_manager_delegations", "hub_project_plans",
        }
        emails = {row[0] for row in con.execute(
            "SELECT email FROM hub_h0.hub_profiles"
        ).fetchall()}
        assert emails == {
            "ceo@h3.invalid", "manager@h3.invalid", "operator@h3.invalid",
        }
        for table in sorted(names):
            n = con.execute(
                f"SELECT count(*) FROM hub_h0.{table}"
            ).fetchone()[0]
            assert n == (3 if table == "hub_profiles" else 1)

    with psycopg.connect(stage_dsn) as con:
        with pytest.raises(psycopg.Error, match="refuses to seed"):
            con.execute(seed)
        con.rollback()
        assert con.execute(
            "SELECT count(*) FROM hub_h0.hub_profiles"
        ).fetchone()[0] == 3

    # Wrong DB fails on the very first write-sensitive guard and rolls back.
    with psycopg.connect(admin_dsn) as con:
        with pytest.raises(psycopg.Error, match="not the private HUB"):
            con.execute(seed)
        con.rollback()


def test_h3_actual_api_contract_against_disposable_ci_database(
    ci_postgres, gates, monkeypatch
):
    """Backend/roles/OTP/session contract, with an explicit CI-only redirect."""
    stage_dsn, _, _ = ci_postgres
    actual_connect = psycopg.connect

    def ci_only_bridge(dsn, *args, **kwargs):
        config = conninfo_to_dict(dsn)
        if config.get("host") != H3_HOST:
            raise AssertionError("Unexpected network target in H3 CI bridge")
        return actual_connect(stage_dsn, *args, **kwargs)

    monkeypatch.setattr(psycopg, "connect", ci_only_bridge)
    store = H3PrivatePostgres(VALID_DSN)
    sink = H3SyntheticOtpSink()
    app = create_h3_synthetic_app(store, PEPPER, sink)
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["production_ready"] is False
    assert "code" not in str(client.post("/v1/auth/request-code", json={
        "email": "nobody@h3.invalid"
    }).json())
    assert sink.deliveries == []

    def session(role):
        email = f"{role}@h3.invalid"
        challenge = client.post("/v1/auth/request-code", json={"email": email})
        assert challenge.status_code == 202
        assert challenge.json() == {"accepted": True}
        assert sink.deliveries[-1][0] == email
        code = sink.deliveries[-1][1]
        response = client.post("/v1/auth/verify-code", json={
            "email": email, "code": code,
        })
        assert response.status_code == 200, response.text
        assert response.json()["user"]["role"] == role
        assert "code" not in response.json()
        assert client.post("/v1/auth/verify-code", json={
            "email": email, "code": code,
        }).status_code == 401
        return response.json()

    assert client.post("/v1/auth/request-code", json={
        "email": "ceo@example.com"
    }).status_code == 400
    assert client.get("/v1/entries").status_code == 401

    manager = session("manager")
    mheaders = {"Authorization": "Bearer " + manager["access_token"]}
    assert client.get("/v1/entries", headers=mheaders).status_code == 403
    assert client.get("/v1/ecosystems/noleggio/summary",
                      headers=mheaders).status_code == 200

    operator = session("operator")
    oheaders = {"Authorization": "Bearer " + operator["access_token"]}
    assert client.get("/v1/ecosystems/noleggio/summary",
                      headers=oheaders).status_code == 403

    ceo = session("ceo")
    cheaders = {"Authorization": "Bearer " + ceo["access_token"]}
    entries = client.get("/v1/entries", headers=cheaders)
    assert entries.status_code == 200
    assert len(entries.json()["entries"]) == 1
    assert client.get("/v1/team/me", headers=cheaders).json()["role"] == "ceo"

    refreshed = client.post("/v1/auth/refresh", json={
        "refresh_token": ceo["refresh_token"],
    })
    assert refreshed.status_code == 200
    assert client.get("/v1/auth/me", headers=cheaders).status_code == 401
    newheaders = {
        "Authorization": "Bearer " + refreshed.json()["access_token"]
    }
    assert client.get("/v1/auth/me", headers=newheaders).status_code == 200
    assert client.post("/v1/auth/logout", headers=newheaders).status_code == 200
    assert client.get("/v1/auth/me", headers=newheaders).status_code == 401

    # All codes remain only in the injected test sink, never emails or API.
    assert len(sink.deliveries) == 3


def test_h3_offline_qa_runner_against_synthetic_ci_database(
    ci_postgres, gates, monkeypatch
):
    """Exercise the EXACT future H3-G.4-B in-process runner on CI only."""
    from backend.h0_lab.h3_qa_runner import run_synthetic_smoke

    stage_dsn, _, _ = ci_postgres
    actual_connect = psycopg.connect

    def ci_only_bridge(dsn, *args, **kwargs):
        config = conninfo_to_dict(dsn)
        if config.get("host") != H3_HOST:
            raise AssertionError("Unexpected H3 QA connection target")
        return actual_connect(stage_dsn, *args, **kwargs)

    monkeypatch.setattr(psycopg, "connect", ci_only_bridge)
    monkeypatch.setenv("H3_DATABASE_DSN", VALID_DSN)
    monkeypatch.setenv("H3_OTP_PEPPER", PEPPER)
    outcome = run_synthetic_smoke()
    assert outcome == {
        "six_tables": 6,
        "synthetic_profiles": 3,
        "synthetic_entries": 1,
        "otp_sessions_roles": "PASS",
        "refresh_logout": "PASS",
        "real_email_sent": False,
    }
