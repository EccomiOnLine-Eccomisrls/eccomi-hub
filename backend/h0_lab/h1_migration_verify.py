"""H1 read-only integrity checker for a FUTURE approved six-table JSONL export.

Does not connect to any database, emit PII, or write data. Only verifies files
already exported in a separately authorized operation. No export happens here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from uuid import UUID

TABLES = (
    "hub_profiles",
    "hub_entries",
    "hub_evaluations",
    "hub_events",
    "hub_manager_delegations",
    "hub_project_plans",
)

PKS = {
    "hub_profiles": "user_id",
    "hub_entries": "id",
    "hub_evaluations": "entry_id",
    "hub_events": "id",
    "hub_manager_delegations": "user_id",
    "hub_project_plans": "entry_id",
}


class IntegrityError(Exception):
    pass


def _uuid(value, field):
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as error:
        raise IntegrityError(f"Invalid UUID in {field}") from error


def verify_directory(directory: Path) -> dict:
    if not directory.is_dir():
        raise IntegrityError("Export directory missing")
    data = {}
    manifest = {}
    for table in TABLES:
        path = directory / (table + ".jsonl")
        if not path.is_file() or path.is_symlink():
            raise IntegrityError(f"Missing/nonregular file for {table}")
        raw = path.read_bytes()
        if len(raw) > 50_000_000:
            raise IntegrityError(f"File too large for preflight: {table}")
        digest = hashlib.sha256(raw).hexdigest()
        rows = []
        seen = set()
        for line in raw.splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                raise IntegrityError(f"Invalid JSON in {table}") from error
            if not isinstance(row, dict):
                raise IntegrityError(f"Non-object record in {table}")
            pk = row.get(PKS[table])
            if not isinstance(pk, str) or not pk:
                raise IntegrityError(f"Missing primary key in {table}")
            if table not in ("hub_events",):
                pk = _uuid(pk, f"{table}.{PKS[table]}")
            if pk in seen:
                raise IntegrityError(f"Duplicate primary key in {table}")
            seen.add(pk)
            rows.append(row)
        data[table] = rows
        manifest[table] = {"rows": len(rows), "sha256": digest}

    profile_ids = {
        _uuid(row["user_id"], "hub_profiles.user_id")
        for row in data["hub_profiles"]
    }
    emails = set()
    for profile in data["hub_profiles"]:
        email = str(profile.get("email", "")).strip().lower()
        if not email or email in emails:
            raise IntegrityError("Empty or duplicate profile email")
        emails.add(email)
        if profile.get("role") not in ("ceo", "manager", "operator"):
            raise IntegrityError("Invalid HUB role")
    entry_ids = {_uuid(x["id"], "hub_entries.id") for x in data["hub_entries"]}

    def check_ref(value, candidates, name, optional=False):
        if value is None:
            if optional:
                return
            raise IntegrityError(f"Missing mandatory reference: {name}")
        if _uuid(value, name) not in candidates:
            raise IntegrityError(f"Orphan reference: {name}")

    for entry in data["hub_entries"]:
        check_ref(entry.get("created_by"), profile_ids, "hub_entries.created_by")
    for item in data["hub_evaluations"]:
        check_ref(item.get("entry_id"), entry_ids, "hub_evaluations.entry_id")
        check_ref(item.get("evaluated_by"), profile_ids, "hub_evaluations.evaluated_by")
        check_ref(item.get("decided_by"), profile_ids, "hub_evaluations.decided_by", optional=True)
    for item in data["hub_manager_delegations"]:
        check_ref(item.get("user_id"), profile_ids, "hub_manager_delegations.user_id")
        check_ref(item.get("updated_by"), profile_ids, "hub_manager_delegations.updated_by", optional=True)
    for item in data["hub_project_plans"]:
        check_ref(item.get("entry_id"), entry_ids, "hub_project_plans.entry_id")
        check_ref(item.get("planned_by"), profile_ids, "hub_project_plans.planned_by")

    # The checksums and row counts, NOT original data, may be printed in reports.
    return manifest


def main():
    parser = argparse.ArgumentParser(
        description="Read-only verification of separately authorized HUB JSONL export"
    )
    parser.add_argument("--input-directory", required=True, type=Path)
    args = parser.parse_args()
    try:
        manifest = verify_directory(args.input_directory)
    except IntegrityError as error:
        parser.exit(2, f"STOP — {error}\n")
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
