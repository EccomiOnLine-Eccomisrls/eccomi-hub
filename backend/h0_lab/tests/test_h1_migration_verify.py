"""Migration integrity tests using synthetic JSONL files only."""
from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest

from backend.h0_lab.h1_migration_verify import (
    IntegrityError,
    TABLES,
    verify_directory,
)


@pytest.fixture()
def dataset(tmp_path):
    ceo, entry = str(uuid4()), str(uuid4())
    rows = {
        "hub_profiles": [{
            "user_id": ceo, "email": "ceo@h1.invalid", "role": "ceo",
        }],
        "hub_entries": [{"id": entry, "created_by": ceo}],
        "hub_evaluations": [{
            "entry_id": entry, "evaluated_by": ceo, "decided_by": None,
        }],
        "hub_events": [{"id": "test-event"}],
        "hub_manager_delegations": [{"user_id": ceo, "updated_by": ceo}],
        "hub_project_plans": [{"entry_id": entry, "planned_by": ceo}],
    }
    for table in TABLES:
        path = tmp_path / (table + ".jsonl")
        path.write_text(
            "".join(json.dumps(item) + "\n" for item in rows[table]),
            encoding="utf-8",
        )
    return tmp_path, rows


def test_synthetic_six_table_manifest(dataset):
    folder, _ = dataset
    manifest = verify_directory(folder)
    assert set(manifest) == set(TABLES)
    assert all(item["rows"] == 1 for item in manifest.values())
    assert all(len(item["sha256"]) == 64 for item in manifest.values())
    assert "ceo@h1.invalid" not in str(manifest)


def test_missing_table_rejected(dataset):
    folder, _ = dataset
    (folder / "hub_events.jsonl").unlink()
    with pytest.raises(IntegrityError, match="Missing"):
        verify_directory(folder)


def test_duplicate_ids_rejected(dataset):
    folder, rows = dataset
    f = folder / "hub_entries.jsonl"
    f.write_text(json.dumps(rows["hub_entries"][0]) + "\n" +
                 json.dumps(rows["hub_entries"][0]) + "\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="Duplicate"):
        verify_directory(folder)


def test_orphan_rejected(dataset):
    folder, rows = dataset
    rows["hub_entries"][0]["created_by"] = str(uuid4())
    (folder / "hub_entries.jsonl").write_text(
        json.dumps(rows["hub_entries"][0]) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(IntegrityError, match="Orphan"):
        verify_directory(folder)


def test_invalid_role_rejected(dataset):
    folder, rows = dataset
    rows["hub_profiles"][0]["role"] = "admin_superuser"
    (folder / "hub_profiles.jsonl").write_text(
        json.dumps(rows["hub_profiles"][0]) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(IntegrityError, match="Invalid HUB role"):
        verify_directory(folder)


def test_non_json_file_rejected(dataset):
    folder, _ = dataset
    (folder / "hub_events.jsonl").write_text("NOT JSON\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="Invalid JSON"):
        verify_directory(folder)


def test_missing_required_link_rejected(dataset):
    folder, rows = dataset
    rows["hub_entries"][0].pop("created_by")
    (folder / "hub_entries.jsonl").write_text(
        json.dumps(rows["hub_entries"][0]) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(IntegrityError, match="Missing mandatory"):
        verify_directory(folder)
