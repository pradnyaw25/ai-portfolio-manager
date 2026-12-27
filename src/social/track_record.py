"""The fund's scored track record, in the shape its tweets quote it.

Every tweet that states a confidence ("the fund's 72% call to beat the S&P") must
carry what calls at that confidence have actually done, because the stated numbers
average ~74% while the scored record is ~55% right. The receipts tweet already
computed the overall tally; this module is that computation, shared, plus the
per-confidence-band split the forward tweets need so the record quoted next to a
"78%" is the record of the fund's 70%+ calls, not of every call it ever made.

Bands are coarse on purpose: 50s, 60s, and 70%+ (the 0.8+ bucket has too few calls
to stand on its own). A band with fewer than ``MIN_BAND_SAMPLE`` scored calls falls
back to the overall record so a tweet never quotes "100% so far (n=3)".

Pure functions over prediction rows, plus one loader. Deterministic by design: the
numbers come straight from the scorer, so there is nothing for a model to get wrong.
"""

import re

from src.scoring.calibration import was_correct

# A band quoted on its own needs this many scored calls behind it.
MIN_BAND_SAMPLE = 30

# (lower inclusive, upper exclusive, label). The top band is open-ended.
_BANDS = (
    (0.0, 0.6, "sub-60%"),
    (0.6, 0.7, "60-69%"),
    (0.7, 1.01, "70%+"),
)

# Percentages carrying two or more decimals, as the PM's theses write them
# ("up 8.79% over 30 days"). Two decimals on a 30-day return is false precision.
_OVERPRECISE_PCT_RE = re.compile(r"(?<![\w.])(-?\d+)\.(\d{2,})(?=%)")


def scored_rows(predictions: list[dict]) -> list[dict]:
    return [p for p in predictions if p.get("status") == "scored" and was_correct(p) is not None]


def compute_record(predictions: list[dict]) -> dict:
    """``{"total": int, "correct": int}`` over the scored rows of ``predictions``."""
    rows = scored_rows(predictions)
    return {"total": len(rows), "correct": sum(1 for p in rows if was_correct(p))}


def band_label(confidence) -> str:
    try:
        c = float(confidence)
    except (TypeError, ValueError):
        c = 0.0
    for lower, upper, label in _BANDS:
        if lower <= c < upper:
            return label
    return _BANDS[-1][2]


def compute_band_record(predictions: list[dict], confidence) -> dict:
    """The record of scored calls in the same confidence band as ``confidence``.
    Carries ``label`` ("70%+") so the caller can name the band."""
    label = band_label(confidence)
    rows = [p for p in scored_rows(predictions) if band_label(p.get("confidence")) == label]
    return {
        "label": label,
        "total": len(rows),
        "correct": sum(1 for p in rows if was_correct(p)),
    }


def hit_rate_pct(record: dict) -> int | None:
    total = record.get("total") or 0
    if not total:
        return None
    return round((record.get("correct") or 0) / total * 100)


def record_line(record: dict) -> str:
    """The receipts tweet's closing line: 'Track record: 510/925 calls right (55%).'"""
    pct = hit_rate_pct(record)
    if pct is None:
        return ""
    return f"Track record: {record['correct']}/{record['total']} calls right ({pct}%)."


def calibration_note(predictions: list[dict], confidence) -> str:
    """The parenthetical that must follow any stated confidence:
    '(our 70%+ calls have hit 63% so far, 120/192)'. Falls back to the overall
    record when the band is thin, and to '' when nothing has been scored yet."""
    band = compute_band_record(predictions, confidence)
    if band["total"] >= MIN_BAND_SAMPLE:
        pct = hit_rate_pct(band)
        return f"(our {band['label']} calls have hit {pct}% so far, {band['correct']}/{band['total']})"
    overall = compute_record(predictions)
    pct = hit_rate_pct(overall)
    if pct is None:
        return ""
    return f"(our calls have hit {pct}% so far, {overall['correct']}/{overall['total']})"


def calibration_summary(predictions: list[dict]) -> list[str]:
    """One line per band with enough sample, then the overall record — the block the
    tweet writer sees so it can quote the right record next to any confidence."""
    lines = []
    for _, _, label in _BANDS:
        band = compute_band_record(predictions, _band_probe(label))
        if band["total"] >= MIN_BAND_SAMPLE:
            lines.append(
                f"{label} calls: {band['correct']}/{band['total']} right ({hit_rate_pct(band)}%)"
            )
    overall = compute_record(predictions)
    if overall["total"]:
        lines.append(
            f"all calls: {overall['correct']}/{overall['total']} right ({hit_rate_pct(overall)}%)"
        )
    return lines


def _band_probe(label: str) -> float:
    for lower, _, candidate in _BANDS:
        if candidate == label:
            return lower
    return 0.0


def round_percents(text: str) -> str:
    """'up 8.79% over 30 days' -> 'up 8.8% over 30 days'. One decimal is all a
    return deserves in a tweet; two reads as false precision."""

    def _one_decimal(match: re.Match) -> str:
        whole, frac = match.group(1), match.group(2)
        value = float(f"{whole}.{frac}")
        rounded = f"{value:.1f}"
        # Keep a leading minus that f-string formatting would drop for -0.04 -> -0.0.
        return rounded if not (rounded == "-0.0") else "0.0"

    return _OVERPRECISE_PCT_RE.sub(_one_decimal, str(text or ""))


def load_predictions() -> list[dict]:
    """Every row of the fund's own prediction store (never the shadow models')."""
    from src.storage.prediction_store import PredictionStore

    return PredictionStore().load_all()
