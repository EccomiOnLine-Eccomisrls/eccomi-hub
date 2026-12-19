"""Synthetic-only contract and security tests; never connect to a real service."""
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.h0_lab.service import (
    Database, DisabledMailer, create_app, ACCESS_TTL, OTP_TTL,
    RESEND_COOLDOWN,
)


class Clock:
    def __init__(self):
        self.value = 2_000_000_000

    def now(self):
        return self.value

    def move(self, seconds):
        self.value += seconds


class MailSink:
    def __init__(self):
        self.codes = []

    def send_code(self, email, code):
        self.codes.append((email, code))

    def last(self):
        return self.codes[-1][1]


class H0Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Database(str(Path(self.tmp.name) / "lab.sqlite3"))
        self.clock = Clock()
        self.mail = MailSink()
        self.db.seed_synthetic("ceo@h0.invalid", "ceo")
        self.db.seed_synthetic("operator@h0.invalid", "operator")
        self.db.seed_synthetic("manager@h0.invalid", "manager")
        self.env = patch.dict(os.environ, {"H0_LAB_ONLY": "1"}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(create_app(
            self.db, pepper="h0-fixture-only-isolated-pepper-longer-than-32",
            mailer=self.mail, now=self.clock.now,
        ))

    def issue(self, email="ceo@h0.invalid"):
        r = self.client.post("/v1/auth/request-code", json={"email": email})
        self.assertEqual(r.status_code, 202)
        self.assertTrue(r.json()["accepted"])
        return self.mail.last()

    def login(self, email="ceo@h0.invalid"):
        code = self.issue(email)
        r = self.client.post("/v1/auth/verify-code",
                             json={"email": email, "code": code})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_isolation_requires_explicit_flag(self):
        with patch.dict(os.environ, {"H0_LAB_ONLY": "0"}):
            with self.assertRaises(RuntimeError):
                create_app(self.db, "h0-fixture-only-isolated-pepper-longer-than-32",
                           self.mail, self.clock.now)

    def test_rejects_real_addresses_before_any_email(self):
        r = self.client.post("/v1/auth/request-code",
                             json={"email": "someone@example.com"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.mail.codes, [])

    def test_unknown_synthetic_email_not_enumerated(self):
        r = self.client.post("/v1/auth/request-code",
                             json={"email": "unknown@h0.invalid"})
        self.assertEqual(r.status_code, 202)
        self.assertEqual(self.mail.codes, [])

    def test_ceo_otp_one_time_and_role(self):
        code = self.issue()
        body = {"email": "ceo@h0.invalid", "code": code}
        s = self.client.post("/v1/auth/verify-code", json=body)
        self.assertEqual(s.status_code, 200)
        token = s.json()["access_token"]
        r = self.client.get("/v1/auth/me", headers={"Authorization": "Bearer " + token})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["user"]["role"], "ceo")
        second = self.client.post("/v1/auth/verify-code", json=body)
        self.assertEqual(second.status_code, 401)

    def test_five_wrong_attempts_lock_code(self):
        code = self.issue()
        for i in range(5):
            wrong = "999999" if code != "999999" else "888888"
            self.assertEqual(self.client.post(
                "/v1/auth/verify-code", json={"email": "ceo@h0.invalid", "code": wrong}
            ).status_code, 401)
        self.assertEqual(self.client.post(
            "/v1/auth/verify-code", json={"email": "ceo@h0.invalid", "code": code}
        ).status_code, 401)

    def test_expired_code_and_resend_rate_limit(self):
        code = self.issue()
        self.assertEqual(self.client.post(
            "/v1/auth/request-code", json={"email": "ceo@h0.invalid"}
        ).status_code, 429)
        self.clock.move(OTP_TTL + 1)
        self.assertEqual(self.client.post(
            "/v1/auth/verify-code",
            json={"email": "ceo@h0.invalid", "code": code}
        ).status_code, 401)
        new_code = self.issue()
        self.assertEqual(len(new_code), 6)

    def test_refresh_rotates_and_logout_revokes(self):
        first = self.login()
        refreshed = self.client.post("/v1/auth/refresh",
                                     json={"refresh_token": first["refresh_token"]})
        self.assertEqual(refreshed.status_code, 200)
        second = refreshed.json()
        self.assertNotEqual(first["access_token"], second["access_token"])
        self.assertEqual(self.client.post(
            "/v1/auth/refresh", json={"refresh_token": first["refresh_token"]}
        ).status_code, 401)
        self.assertEqual(self.client.get("/v1/auth/me", headers={
            "Authorization": "Bearer " + first["access_token"]
        }).status_code, 401)
        headers = {"Authorization": "Bearer " + second["access_token"]}
        self.assertEqual(self.client.post("/v1/auth/logout", headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/v1/auth/me", headers=headers).status_code, 401)

    def test_expired_access_and_active_profile_revocation(self):
        first = self.login()
        h = {"Authorization": "Bearer " + first["access_token"]}
        self.clock.move(ACCESS_TTL + 1)
        self.assertEqual(self.client.get("/v1/auth/me", headers=h).status_code, 401)
        second = self.client.post(
            "/v1/auth/refresh", json={"refresh_token": first["refresh_token"]}
        ).json()
        with self.db.connect(write=True) as db:
            db.execute("UPDATE hub_profiles SET active=0 WHERE email=?",
                       ("ceo@h0.invalid",))
        self.assertEqual(self.client.get("/v1/auth/me", headers={
            "Authorization": "Bearer " + second["access_token"]
        }).status_code, 401)
        self.assertEqual(self.client.post(
            "/v1/auth/refresh", json={"refresh_token": second["refresh_token"]}
        ).status_code, 403)

    def test_role_gates_and_mock_connectors(self):
        s = self.login("operator@h0.invalid")
        h = {"Authorization": "Bearer " + s["access_token"]}
        self.assertEqual(self.client.get("/v1/entries", headers=h).status_code, 403)
        self.assertEqual(self.client.get(
            "/v1/ecosystems/posta/summary", headers=h
        ).status_code, 403)
        self.clock.move(RESEND_COOLDOWN + 1)
        ceo = self.login()
        h = {"Authorization": "Bearer " + ceo["access_token"]}
        self.assertEqual(self.client.get("/v1/entries", headers=h).json(), {"entries": []})
        for path in ("/v1/ecosystems/posta/summary", "/v1/ecosystems/noleggio/summary"):
            r = self.client.get(path, headers=h)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["source"], "h0-synthetic-fixture")
            self.assertTrue(r.json()["safe_read_only"])

    def test_mailer_exception_cannot_leave_live_code(self):
        bad_app = TestClient(create_app(
            self.db, "h0-fixture-only-isolated-pepper-longer-than-32",
            DisabledMailer(), self.clock.now,
        ))
        with self.assertRaises(RuntimeError):
            bad_app.post("/v1/auth/request-code", json={"email": "ceo@h0.invalid"})
        with self.db.connect() as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM h0_challenges WHERE email=?", ("ceo@h0.invalid",)
            ).fetchone()[0], 0)

    def test_six_lab_data_tables_are_separate(self):
        with self.db.connect() as db:
            rows = db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'hub_%'"
            ).fetchall()
        self.assertEqual(set(row[0] for row in rows), {
            "hub_profiles", "hub_entries", "hub_evaluations",
            "hub_events", "hub_manager_delegations", "hub_project_plans",
        })


if __name__ == "__main__":
    unittest.main()
