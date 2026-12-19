from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from anne.memory.fractal_memory import FractalMemoryEngine, sanitize_l3_input


def evidence(group: str, index: int, confidence: float = 0.9) -> dict[str, object]:
    return {
        "source_id": f"source-{group}-{index}",
        "source_type": "PRIMARY_OFFICIAL" if group == "official" else "PEER_REVIEWED_OR_SPEC",
        "independence_group": group,
        "evidence_kind": "OBSERVATION",
        "confidence": confidence,
        "provenance": f"{group}:section-{index}",
    }


def test_l3_redacts_secret_and_pii(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    record_id = engine.ingest_l3(
        "technical_engineering",
        "redaction",
        {"text": "email a@example.com token=ghp_abcdefghijklmnopqrstuvwxyz phone 05551234567"},
    )
    text = engine._row(record_id)["payload"]["text"]
    assert "a@example.com" not in text
    assert "ghp_abcdefghijklmnopqrstuvwxyz" not in text
    assert "REDACTED" in text


def test_three_evidence_from_two_independent_groups_promotes_to_l2(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    record_id = engine.ingest_l3(
        "regulatory_tax",
        "support",
        {"amount": 10},
        [evidence("official", 1), evidence("official", 2), evidence("peer", 1)],
    )
    assert engine.evaluate_promotion_l2(record_id)
    assert engine._row(record_id)["memory_tier"] == "L2"


def test_three_copies_from_one_group_do_not_promote(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    record_id = engine.ingest_l3(
        "regulatory_tax",
        "support",
        {"amount": 10},
        [evidence("same", 1), evidence("same", 2), evidence("same", 3)],
    )
    assert not engine.evaluate_promotion_l2(record_id)


def test_truth_threshold_blocks_seal_candidate(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    record_id = engine.ingest_l3(
        "technical_engineering",
        "weak",
        {"value": 1},
        [evidence("official", 1, 0.7), evidence("peer", 1, 0.7), evidence("peer", 2, 0.7)],
    )
    assert engine.evaluate_promotion_l2(record_id)
    assert not engine.propose_seal_candidate(record_id)


def test_seal_requires_human_role_and_versions_l1(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    first = engine.ingest_l3(
        "technical_engineering",
        "rule",
        {"value": 1},
        [evidence("official", 1), evidence("peer", 1), evidence("peer", 2)],
    )
    assert engine.evaluate_promotion_l2(first)
    assert engine.propose_seal_candidate(first)
    with pytest.raises(PermissionError):
        engine.approve_seal(first, "agent", "LLM_AGENT")
    rejected = engine.conn.execute(
        "SELECT event_type FROM memory_events WHERE record_id=? ORDER BY created_at DESC LIMIT 1",
        (first,),
    ).fetchone()
    assert rejected[0] == "SEAL_REJECTED"
    engine.approve_seal(first, "mustafa", "ARCHITECT")
    second = engine.ingest_l3(
        "technical_engineering",
        "rule",
        {"value": 2},
        [evidence("official", 3), evidence("peer", 3), evidence("peer", 4)],
    )
    assert engine.evaluate_promotion_l2(second)
    assert engine.propose_seal_candidate(second)
    engine.approve_seal(second, "mustafa", "HUMAN_ADMIN")
    assert engine._row(first)["status"] == "SUPERSEDED"
    assert engine._row(second)["status"] == "SEALED"


def test_archive_boundary_and_restore(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    fresh = engine.ingest_l3("operations_project", "fresh", {"v": 1})
    old = engine.ingest_l3("operations_project", "old", {"v": 1})
    boundary = (datetime.now(UTC) - timedelta(days=30)).isoformat().replace("+00:00", "Z")
    older = (datetime.now(UTC) - timedelta(days=30, seconds=1)).isoformat().replace("+00:00", "Z")
    engine.conn.execute(
        "UPDATE memory_records SET created_at=?, updated_at=? WHERE record_id=?",
        (boundary, boundary, fresh),
    )
    engine.conn.execute(
        "UPDATE memory_records SET created_at=?, updated_at=? WHERE record_id=?",
        (older, older, old),
    )
    engine.conn.commit()
    archived = engine.archive_stale_l3(30)
    assert fresh in archived
    assert old in archived
    assert engine.restore_archived(old)
    assert engine._row(old)["status"] == "CANDIDATE"


def test_conflict_is_visible_in_query(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    first = engine.ingest_l3("market_pricing", "price", {"value": 10})
    second = engine.ingest_l3("market_pricing", "price", {"value": 11})
    result = engine.query_fractal("market_pricing", "price")
    assert first != second
    assert result.conflicts
    assert result.conflicts[0]["conflict_type"] == "PAYLOAD_MISMATCH"


def test_same_canonical_payload_is_idempotent(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    first = engine.ingest_l3("technical_engineering", "same", {"b": 2, "a": 1})
    second = engine.ingest_l3("technical_engineering", "same", {"a": 1, "b": 2})
    assert first == second
    assert engine._row(first)["content_hash"] == engine._row(second)["content_hash"]


def test_ingest_rolls_back_on_invalid_evidence(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    with pytest.raises(ValueError):
        engine.ingest_l3(
            "technical_engineering",
            "rollback",
            {"value": 1},
            [evidence("official", 1), {"source_id": "incomplete"}],
        )
    assert (
        engine.conn.execute(
            "SELECT COUNT(*) FROM memory_records WHERE domain=? AND record_key=?",
            ("technical_engineering", "rollback"),
        ).fetchone()[0]
        == 0
    )


def test_sanitize_helper_is_deterministic():
    value = {"email": "a@example.com", "iban": "TR000000000000000000000000"}
    assert sanitize_l3_input(value) == sanitize_l3_input(value)



def test_query_freshness_uses_evidence_retrieval_time_after_sealing(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    record_id = engine.ingest_l3(
        "market_pricing",
        "spot_price",
        {"price": 10},
        [
            evidence("official", 1),
            evidence("peer", 1),
            evidence("peer", 2),
        ],
    )
    assert engine.evaluate_promotion_l2(record_id)
    assert engine.propose_seal_candidate(record_id)
    engine.approve_seal(record_id, "architect-1", "ARCHITECT")

    stale_retrieval = (
        datetime.now(UTC) - timedelta(days=8)
    ).isoformat().replace("+00:00", "Z")
    engine.conn.execute(
        "UPDATE memory_evidence SET retrieved_at=? WHERE record_id=?",
        (stale_retrieval, record_id),
    )
    engine.conn.commit()

    record = engine._row(record_id)
    assert record["updated_at"] > stale_retrieval
    result = engine.query_fractal("market_pricing", "spot_price")

    assert result.selected_tier == "L1"
    assert result.freshness is False


def test_same_payload_accumulates_independent_evidence_across_calls(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    first = engine.ingest_l3(
        "regulatory_tax", "incremental", {"amount": 10}, [evidence("official", 1)]
    )
    second = engine.ingest_l3(
        "regulatory_tax", "incremental", {"amount": 10}, [evidence("peer", 1)]
    )
    third = engine.ingest_l3(
        "regulatory_tax", "incremental", {"amount": 10}, [evidence("peer", 2)]
    )

    assert first == second == third
    assert engine.conn.execute(
        "SELECT COUNT(*) FROM memory_evidence WHERE record_id=?", (first,)
    ).fetchone()[0] == 3
    assert engine.evaluate_promotion_l2(first)


def test_duplicate_source_refreshes_retrieval_time_without_duplicate_evidence(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    old_time = (datetime.now(UTC) - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    new_time = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    source = evidence("official", 1)

    record_id = engine.ingest_l3(
        "market_pricing", "refresh", {"price": 10}, [source], retrieved_at=old_time
    )
    same_id = engine.ingest_l3(
        "market_pricing", "refresh", {"price": 10}, [source], retrieved_at=new_time
    )

    assert same_id == record_id
    rows = engine.conn.execute(
        "SELECT retrieved_at FROM memory_evidence WHERE record_id=?", (record_id,)
    ).fetchall()
    assert len(rows) == 1
    assert rows[0][0] == new_time


def test_l2_verified_record_can_accumulate_new_evidence(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    record_id = engine.ingest_l3(
        "regulatory_tax",
        "l2_incremental",
        {"amount": 10},
        [evidence("official", 1), evidence("peer", 1), evidence("peer", 2)],
    )
    assert engine.evaluate_promotion_l2(record_id)
    assert engine._row(record_id)["memory_tier"] == "L2"

    same_id = engine.ingest_l3(
        "regulatory_tax", "l2_incremental", {"amount": 10}, [evidence("official", 2)]
    )

    assert same_id == record_id
    assert engine.conn.execute(
        "SELECT COUNT(*) FROM memory_evidence WHERE record_id=?", (record_id,)
    ).fetchone()[0] == 4
    assert engine._row(record_id)["status"] == "VERIFIED"


def test_sealed_l1_is_immutable_and_new_evidence_starts_a_candidate(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    original_evidence = [
        evidence("official", 1),
        evidence("peer", 1),
        evidence("peer", 2),
    ]
    sealed_id = engine.ingest_l3(
        "technical_engineering", "sealed_incremental", {"value": 7}, original_evidence
    )
    assert engine.evaluate_promotion_l2(sealed_id)
    assert engine.propose_seal_candidate(sealed_id)
    engine.approve_seal(sealed_id, "architect-1", "ARCHITECT")

    before = engine._row(sealed_id)
    before_evidence = engine.conn.execute(
        "SELECT source_id,retrieved_at FROM memory_evidence WHERE record_id=? ORDER BY source_id",
        (sealed_id,),
    ).fetchall()

    candidate_id = engine.ingest_l3(
        "technical_engineering",
        "sealed_incremental",
        {"value": 7},
        [evidence("peer", 3)],
    )

    assert candidate_id != sealed_id
    candidate = engine._row(candidate_id)
    assert candidate["memory_tier"] == "L3"
    assert candidate["status"] == "CANDIDATE"
    assert engine._row(sealed_id)["status"] == "SEALED"
    assert engine._row(sealed_id)["updated_at"] == before["updated_at"]
    assert engine.conn.execute(
        "SELECT source_id,retrieved_at FROM memory_evidence WHERE record_id=? ORDER BY source_id",
        (sealed_id,),
    ).fetchall() == before_evidence
    assert engine.conn.execute(
        "SELECT COUNT(*) FROM memory_evidence WHERE record_id=?", (candidate_id,)
    ).fetchone()[0] == 1


def test_reingesting_only_existing_sealed_evidence_does_not_create_candidate(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    sources = [
        evidence("official", 1),
        evidence("peer", 1),
        evidence("peer", 2),
    ]
    sealed_id = engine.ingest_l3(
        "technical_engineering", "sealed_idempotent", {"value": 8}, sources
    )
    assert engine.evaluate_promotion_l2(sealed_id)
    assert engine.propose_seal_candidate(sealed_id)
    engine.approve_seal(sealed_id, "architect-1", "ARCHITECT")

    repeated_id = engine.ingest_l3(
        "technical_engineering", "sealed_idempotent", {"value": 8}, sources
    )

    assert repeated_id == sealed_id
    assert engine.conn.execute(
        "SELECT COUNT(*) FROM memory_records WHERE domain=? AND record_key=?",
        ("technical_engineering", "sealed_idempotent"),
    ).fetchone()[0] == 1


def test_invalid_incremental_evidence_rolls_back_without_partial_append(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    record_id = engine.ingest_l3(
        "technical_engineering",
        "incremental_rollback",
        {"value": 9},
        [evidence("official", 1)],
    )

    with pytest.raises(ValueError):
        engine.ingest_l3(
            "technical_engineering",
            "incremental_rollback",
            {"value": 9},
            [evidence("peer", 1), {"source_id": "incomplete"}],
        )

    assert engine.conn.execute(
        "SELECT COUNT(*) FROM memory_evidence WHERE record_id=?", (record_id,)
    ).fetchone()[0] == 1
    assert engine._row(record_id)["status"] == "CANDIDATE"


def test_incremental_stale_evidence_updates_freshness_filter(tmp_path):
    engine = FractalMemoryEngine(tmp_path / "memory.db")
    record_id = engine.ingest_l3(
        "technical_engineering",
        "stale_incremental",
        {"value": 10},
        [evidence("official", 1)],
    )
    stale_time = (
        datetime.now(UTC) - timedelta(days=181)
    ).isoformat().replace("+00:00", "Z")

    engine.ingest_l3(
        "technical_engineering",
        "stale_incremental",
        {"value": 10},
        [{**evidence("peer", 1), "retrieved_at": stale_time}],
    )

    record = engine._row(record_id)
    result = engine.query_fractal("technical_engineering", "stale_incremental")
    assert record["anne_ai_filter"]["freshness_valid"] is False
    assert result.freshness is False
