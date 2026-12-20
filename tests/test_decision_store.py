import json
from datetime import date

from src.models.portfolio import PortfolioSnapshot
from src.storage import decision_store
from src.storage.decision_store import DecisionStore


def test_decision_store_records_memory_status_and_error(tmp_path, monkeypatch):
    decisions_file = tmp_path / "decisions.jsonl"
    monkeypatch.setattr(decision_store, "DECISIONS_FILE", decisions_file)

    DecisionStore().save(
        portfolio=PortfolioSnapshot(date=date.today(), cash=100000, positions=[]),
        raw_decision={"summary": "hold"},
        approved=[],
        rejected=[],
        executed=[],
        memory_used=[],
        memory_status="unavailable",
        memory_error="qdrant offline",
        memory_citations=[
            {
                "memory_id": "thesis:run_1",
                "citation_type": "trade",
            }
        ],
        memory_citation_warnings=["Trade NVDA cited unknown memory id: risk_lesson:missing"],
        run_id="run_123",
    )

    row = json.loads(decisions_file.read_text().strip())

    assert row["run_id"] == "run_123"
    assert row["memory_status"] == "unavailable"
    assert row["memory_error"] == "qdrant offline"
    assert row["memory_used"] == []
    assert row["memory_citations"] == [
        {
            "memory_id": "thesis:run_1",
            "citation_type": "trade",
        }
    ]
    assert row["memory_citation_warnings"] == [
        "Trade NVDA cited unknown memory id: risk_lesson:missing"
    ]


def _strict(line: str) -> dict:
    """json.loads that rejects NaN/Infinity, the way a browser's JSON.parse does."""

    def reject(constant):
        raise ValueError(f"non-standard JSON constant {constant}")

    return json.loads(line, parse_constant=reject)


def test_decision_store_never_writes_nan_or_infinity(tmp_path, monkeypatch):
    """The journal is fetched and JSON.parsed by public/decisions.html. Python's encoder
    happily writes ``NaN``; browsers refuse it, and two such rows blanked the live trade
    log from 2026-08-18 to 2026-12-04. Non-finite floats must land as null."""
    decisions_file = tmp_path / "decisions.jsonl"
    monkeypatch.setattr(decision_store, "DECISIONS_FILE", decisions_file)

    DecisionStore().save(
        portfolio=PortfolioSnapshot(date=date.today(), cash=100000, positions=[]),
        raw_decision={"summary": "hold", "score": float("inf")},
        approved=[],
        rejected=[],
        executed=[],
        research_brief={
            "tool_calls": [
                {"tool": "get_history", "outcome": {"result": {"end_price": float("nan"), "return_pct": float("-inf")}}}
            ]
        },
        run_id="run_nan",
    )

    line = decisions_file.read_text().strip()
    assert "NaN" not in line and "Infinity" not in line
    row = _strict(line)
    assert row["raw_decision"]["score"] is None
    assert row["research_brief"]["tool_calls"][0]["outcome"]["result"] == {"end_price": None, "return_pct": None}
