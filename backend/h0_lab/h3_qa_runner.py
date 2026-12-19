"""H3-G.4-B FUTURE synthetic-only in-process staging smoke runner.

NOT executed on Hostinger by H3-G.4-A. Requires a separate explicit
approval to apply schema/seed or run any container on the VPS.
Never binds an HTTP listener or talks to SMTP, Supabase or Render.
No OTP, token, connection string or password is printed.
"""
from __future__ import annotations

import os

from fastapi.testclient import TestClient

from backend.h0_lab.h3_staging import (
    H3PrivatePostgres,
    H3SyntheticOtpSink,
    create_h3_synthetic_app,
    require_h3_synthetic_mode,
)

EXPECTED = {
    "ceo@h3.invalid": "ceo",
    "manager@h3.invalid": "manager",
    "operator@h3.invalid": "operator",
}


def run_synthetic_smoke() -> dict:
    require_h3_synthetic_mode()
    store = H3PrivatePostgres(os.environ.get("H3_DATABASE_DSN", ""))
    sink = H3SyntheticOtpSink()
    app = create_h3_synthetic_app(
        store, os.environ.get("H3_OTP_PEPPER", ""), sink
    )

    with store.connect() as con:
        profiles = {row["email"]: row["role"] for row in con.execute(
            "SELECT email,role FROM hub_h0.hub_profiles ORDER BY email"
        ).fetchall()}
        if profiles != EXPECTED:
            raise RuntimeError("STOP: staging profiles differ from synthetic seed")
        names = {row["table_name"] for row in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='hub_h0' AND table_name LIKE 'hub_%'"
        ).fetchall()}
        if names != {
            "hub_profiles", "hub_entries", "hub_evaluations",
            "hub_events", "hub_manager_delegations", "hub_project_plans",
        }:
            raise RuntimeError("STOP: staging six-table layout differs")

    client = TestClient(app)
    assert client.get("/health").json()["production_ready"] is False
    assert client.post("/v1/auth/request-code", json={
        "email": "ceo@example.com"
    }).status_code == 400
    assert client.get("/v1/entries").status_code == 401

    def authenticate(role: str) -> dict:
        email = f"{role}@h3.invalid"
        challenge = client.post("/v1/auth/request-code", json={"email": email})
        if challenge.status_code != 202 or challenge.json() != {"accepted": True}:
            raise RuntimeError("STOP: synthetic OTP request failed")
        if not sink.deliveries or sink.deliveries[-1][0] != email:
            raise RuntimeError("STOP: synthetic sink missing expected code")
        code = sink.deliveries[-1][1]
        verification = client.post("/v1/auth/verify-code", json={
            "email": email, "code": code,
        })
        if verification.status_code != 200:
            raise RuntimeError("STOP: synthetic OTP verification failed")
        if client.post("/v1/auth/verify-code", json={
            "email": email, "code": code,
        }).status_code != 401:
            raise RuntimeError("STOP: synthetic OTP was reusable")
        if verification.json()["user"]["role"] != role:
            raise RuntimeError("STOP: role mismatch")
        return verification.json()

    manager = authenticate("manager")
    mheaders = {"Authorization": "Bearer " + manager["access_token"]}
    if client.get("/v1/entries", headers=mheaders).status_code != 403:
        raise RuntimeError("STOP: manager read CEO-only entries")
    if client.get("/v1/ecosystems/noleggio/summary",
                  headers=mheaders).json().get("source") != "h1-synthetic":
        raise RuntimeError("STOP: connector was not synthetic")

    operator = authenticate("operator")
    oheaders = {"Authorization": "Bearer " + operator["access_token"]}
    if client.get("/v1/ecosystems/noleggio/summary",
                  headers=oheaders).status_code != 403:
        raise RuntimeError("STOP: operator obtained manager access")

    ceo = authenticate("ceo")
    cheaders = {"Authorization": "Bearer " + ceo["access_token"]}
    if len(client.get("/v1/entries", headers=cheaders).json()["entries"]) != 1:
        raise RuntimeError("STOP: CEO sample entry mismatch")
    if client.get("/v1/team/me", headers=cheaders).json()["role"] != "ceo":
        raise RuntimeError("STOP: CEO profile mismatch")

    rotated = client.post("/v1/auth/refresh", json={
        "refresh_token": ceo["refresh_token"],
    })
    if rotated.status_code != 200:
        raise RuntimeError("STOP: refresh token rotation failed")
    if client.get("/v1/auth/me", headers=cheaders).status_code != 401:
        raise RuntimeError("STOP: old access token not revoked")
    newheaders = {
        "Authorization": "Bearer " + rotated.json()["access_token"]
    }
    if client.post("/v1/auth/logout", headers=newheaders).status_code != 200:
        raise RuntimeError("STOP: logout failed")
    if client.get("/v1/auth/me", headers=newheaders).status_code != 401:
        raise RuntimeError("STOP: logout did not revoke session")

    # Return only synthetic counts; never export OTP or session secrets.
    return {"six_tables": 6, "synthetic_profiles": 3,
            "synthetic_entries": 1, "otp_sessions_roles": "PASS",
            "refresh_logout": "PASS", "real_email_sent": False}


if __name__ == "__main__":
    outcome = run_synthetic_smoke()
    for key, value in outcome.items():
        print(f"{key}={value}")
