"""The shared track-record helper that every tweet quotes a confidence through.

Fixtures are verbatim rows from data/predictions.jsonl (ids kept) so the shapes are
the ones production writes — not a hand-rolled approximation."""

from src.social.track_record import (
    MIN_BAND_SAMPLE,
    band_label,
    calibration_note,
    calibration_summary,
    compute_band_record,
    compute_record,
    record_line,
    round_percents,
)

# data/predictions.jsonl, id c85e0b15 — a confident miss.
CRWV_MISS = {
    "id": "c85e0b15", "run_id": "run_20261109T204118Z_958126f7", "date": "2026-11-09",
    "symbol": "CRWV", "prediction": "CRWV will underperform SPY over 30 days",
    "direction": "UNDERPERFORM",
    "thesis": "The 46.9% 30-day decline signals elevated AI-infrastructure risk without confirmation of a bottom.",
    "horizon_days": 30, "model": "gpt-5.6-terra", "confidence": 0.78, "became_trade": False,
    "start_price": 48.67499923706055, "spy_start_price": 754.2999877929688,
    "due_date": "2026-12-09", "status": "scored",
    "result": {"end_price": 46.029998779296875, "spy_end_price": 696.6099853515625,
               "symbol_return": -0.0543, "spy_return": -0.0765, "alpha": 0.0221,
               "outperformed": True, "correct": False, "scored_date": "2026-12-16"},
}
# id 10d8d861 — a low-confidence hit.
XOM_HIT = {
    "id": "10d8d861", "run_id": "run_20261203T144037Z_e12757f5", "date": "2026-12-03",
    "symbol": "XOM", "prediction": "XOM will underperform SPY over 5 days",
    "direction": "UNDERPERFORM",
    "thesis": "XOM's small five-day gain does not offset its 10.5% 30-day decline, leaving weaker medium-term relative momentum.",
    "horizon_days": 5, "model": "gpt-5.6-terra", "confidence": 0.57, "became_trade": False,
    "start_price": 162.61000061035156, "spy_start_price": 734.9420166015625,
    "due_date": "2026-12-08", "status": "scored",
    "result": {"end_price": 146.5749969482422, "spy_end_price": 696.6099853515625,
               "symbol_return": -0.0986, "spy_return": -0.0522, "alpha": -0.0465,
               "outperformed": False, "correct": True, "scored_date": "2026-12-16"},
}
OPEN_ROW = {**XOM_HIT, "id": "open0001", "status": "open", "result": None}
# id e72a7b37 — the fund's most lopsided hit (used by the spotlight and generator tests).
SNDK_HIT = {
    "id": "e72a7b37", "run_id": "run_20261109T204118Z_958126f7", "date": "2026-11-09",
    "symbol": "SNDK", "prediction": "SNDK will underperform SPY over 30 days",
    "direction": "UNDERPERFORM",
    "thesis": "A 51.0% 30-day loss and 22.3% five-day decline show severe unresolved momentum impairment.",
    "horizon_days": 30, "model": "gpt-5.6-terra", "confidence": 0.86, "became_trade": False,
    "start_price": 891.9000244140625, "spy_start_price": 754.2999877929688,
    "due_date": "2026-12-09", "status": "scored",
    "result": {"end_price": 91.16000366210938, "spy_end_price": 696.6099853515625,
               "symbol_return": -0.8978, "spy_return": -0.0765, "alpha": -0.8213,
               "outperformed": False, "correct": True, "scored_date": "2026-12-16"},
}
SNDK_HIT_ROWS = [SNDK_HIT]


def _band(confidence: float, correct: int, total: int) -> list[dict]:
    """``total`` scored rows at ``confidence``, ``correct`` of them right."""
    rows = []
    for i in range(total):
        rows.append({**XOM_HIT, "id": f"b{confidence}{i}", "confidence": confidence,
                     "result": {**XOM_HIT["result"], "correct": i < correct}})
    return rows


def test_compute_record_counts_only_scored_rows_via_was_correct():
    assert compute_record([CRWV_MISS, XOM_HIT, OPEN_ROW]) == {"total": 2, "correct": 1}
    assert compute_record([]) == {"total": 0, "correct": 0}


def test_record_line_matches_the_receipts_format():
    assert record_line({"total": 925, "correct": 510}) == "Track record: 510/925 calls right (55%)."
    assert record_line({"total": 0, "correct": 0}) == ""


def test_band_labels_are_coarse_and_boundary_safe():
    assert band_label(0.57) == "sub-60%"
    assert band_label(0.6) == "60-69%"  # 0.6 sits IN the 60s, not below them
    assert band_label(0.69) == "60-69%"
    assert band_label(0.7) == "70%+"
    assert band_label(0.86) == "70%+"
    assert band_label(None) == "sub-60%"


def test_band_record_counts_the_right_rows():
    rows = _band(0.72, correct=20, total=30) + _band(0.62, correct=5, total=10) + [OPEN_ROW]
    assert compute_band_record(rows, 0.78) == {"label": "70%+", "total": 30, "correct": 20}
    assert compute_band_record(rows, 0.65) == {"label": "60-69%", "total": 10, "correct": 5}


def test_calibration_note_quotes_the_band_when_its_sample_is_big_enough():
    rows = _band(0.75, correct=19, total=MIN_BAND_SAMPLE)
    assert calibration_note(rows, 0.78) == "(our 70%+ calls have hit 63% so far, 19/30)"


def test_calibration_note_falls_back_to_the_overall_record_on_a_thin_band():
    # Three 80% calls all right would read "100% so far" — exactly the overclaim the
    # note exists to prevent, so a thin band yields the overall record instead.
    rows = _band(0.8, correct=3, total=3) + _band(0.55, correct=14, total=30)
    assert calibration_note(rows, 0.8) == "(our calls have hit 52% so far, 17/33)"


def test_calibration_note_is_empty_with_no_history():
    assert calibration_note([], 0.7) == ""
    assert calibration_note([OPEN_ROW], 0.7) == ""


def test_calibration_summary_lists_bands_with_sample_then_overall():
    rows = _band(0.75, correct=19, total=30) + _band(0.65, correct=4, total=5)
    assert calibration_summary(rows) == [
        "70%+ calls: 19/30 right (63%)",
        "all calls: 23/35 right (66%)",
    ]
    assert calibration_summary([]) == []


def test_round_percents_trims_two_decimals_to_one_and_leaves_the_rest():
    # Verbatim from a posted spotlight (2026-12-17) and a real PM thesis (2026-08-11).
    assert round_percents("META is up 8.79% over 30 days and 4.48% over five days") == (
        "META is up 8.8% over 30 days and 4.5% over five days"
    )
    assert round_percents("AMZN's 13.05% 30-day gain") == "AMZN's 13.1% 30-day gain"
    assert round_percents("down 13.1% over 30 days, 72%") == "down 13.1% over 30 days, 72%"
    assert round_percents("-0.04% drift") == "0.0% drift"
    assert round_percents("$486.51 (now $657.48)") == "$486.51 (now $657.48)"  # prices untouched
