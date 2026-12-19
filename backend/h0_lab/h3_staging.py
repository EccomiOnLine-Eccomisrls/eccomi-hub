"""H3-G.4-A: synthetic-only HUB staging adapter for one private Docker target.

Only the isolated PR uses this module. The live Render app never imports it.
The existing H1 LoopbackPostgres guard is intentionally NOT relaxed.

Hostinger staging hostname/network identity must be verified separately before
the H3-G.4-B test. Flags are safety interlocks, not proof of Docker isolation.
Never supply production secrets, customer data, or actual email addresses.
"""
from __future__ import annotations

import os
import re
from contextlib import contextmanager

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

from backend.h0_lab.h1_api import create_h1_app
from backend.h0_lab.h1_pg import LoopbackPostgres


H3_HOST = "eccomi-hub-staging-pg17"
H3_DATABASE = "hub_staging"
H3_USER = "hub_stage_admin"
H3_PORT = "5432"

# Whitelist *all* incoming connection parameters. A libpq hostaddr,
# service, options, URI redirect, or local socket must not bypass the guard.
_ALLOWED_DSN_KEYS = frozenset({"host", "port", "dbname", "user", "password"})
_FORBIDDEN_PG_ENV = frozenset({
    "PGHOST", "PGHOSTADDR", "PGPORT", "PGDATABASE", "PGUSER",
    "PGPASSWORD", "PGSERVICE", "PGSERVICEFILE", "PGPASSFILE",
    "PGOPTIONS", "PGSSLMODE", "PGTARGETSESSIONATTRS",
})


def require_h3_synthetic_mode() -> None:
    if os.environ.get("H1_LAB_ONLY") != "1" or os.environ.get("H3_STAGING_ONLY") != "1":
        raise RuntimeError("H3 requires both H1_LAB_ONLY=1 and H3_STAGING_ONLY=1")
    if _FORBIDDEN_PG_ENV.intersection(os.environ):
        raise RuntimeError("H3 refuses ambient libpq connection overrides")


class H3PrivatePostgres(LoopbackPostgres):
    """Single-target private staging connection; H1 remains loopback-only.

    This adapter must run *inside* the separately approved HUB-only network.
    Merely knowing the Docker hostname does not establish network isolation.
    """

    def __init__(self, dsn: str):
        require_h3_synthetic_mode()
        if not isinstance(dsn, str) or not dsn.strip():
            raise ValueError("H3 requires explicit private PostgreSQL settings")
        params = conninfo_to_dict(dsn)
        if set(params) != _ALLOWED_DSN_KEYS:
            raise ValueError("H3 rejects missing/extra PostgreSQL connection parameters")
        if (
            params["host"] != H3_HOST
            or params["port"] != H3_PORT
            or params["dbname"] != H3_DATABASE
            or params["user"] != H3_USER
        ):
            raise ValueError("H3 permits only the named HUB staging PostgreSQL target")
        if len(params["password"]) < 32 or re.search(r"\s", params["password"]):
            raise ValueError("H3 requires a strong non-whitespace staging secret")

        # Do not call H1's loopback initializer: H3 has an independent,
        # stricter, exact-name validator instead.
        self.dsn = make_conninfo(
            host=H3_HOST,
            port=H3_PORT,
            dbname=H3_DATABASE,
            user=H3_USER,
            password=params["password"],
            sslmode="disable",  # private on-host Docker network, NO public port
            connect_timeout=3,
            application_name="eccomi_hub_h3_synthetic",
        )

    @contextmanager
    def connect(self):
        require_h3_synthetic_mode()
        with psycopg.connect(
            self.dsn, connect_timeout=3, row_factory=dict_row
        ) as connection:
            # First command is read-only. Prevent writes if routing/role differ.
            identity = connection.execute(
                "SELECT current_database() AS db, current_user AS role"
            ).fetchone()
            if (
                identity is None
                or identity["db"] != H3_DATABASE
                or identity["role"] != H3_USER
            ):
                raise RuntimeError("STOP: H3 connected to an unexpected database or role")
            yield connection


class H3SyntheticOtpSink:
    """In-process synthetic OTP sink. No SMTP, Resend, log or HTTP disclosure."""

    def __init__(self):
        self.deliveries: list[tuple[str, str]] = []

    def send_code(self, email: str, code: str) -> None:
        if (
            not re.fullmatch(r"[a-z0-9._+-]+@h3\.invalid", email)
            or not re.fullmatch(r"[0-9]{6}", code)
        ):
            raise ValueError("H3 refuses all non-synthetic OTP recipients")
        self.deliveries.append((email, code))


def create_h3_synthetic_app(
    store: H3PrivatePostgres, pepper: str, sink: H3SyntheticOtpSink, now=None
):
    """A private TestClient-compatible app. Never bind to a public port."""
    require_h3_synthetic_mode()
    if not isinstance(store, H3PrivatePostgres):
        raise TypeError("H3 requires the dedicated HUB staging adapter")
    if not isinstance(sink, H3SyntheticOtpSink):
        raise TypeError("H3 requires in-process synthetic mail only")
    app = create_h1_app(store, pepper=pepper, mailer=sink, now=now)
    # No public HTTP endpoint returns an OTP, even in the lab.
    return app


def create_h3_from_environment(sink: H3SyntheticOtpSink):
    """Future H3-G.4-B runner entrypoint; no deployment in this step."""
    require_h3_synthetic_mode()
    dsn = os.environ.get("H3_DATABASE_DSN", "")
    pepper = os.environ.get("H3_OTP_PEPPER", "")
    return create_h3_synthetic_app(H3PrivatePostgres(dsn), pepper, sink)
