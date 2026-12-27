"""Scored-call spotlight — the afternoon run's second tweet.

Until 2026-12-20 this featured a second forward call ("Spotlight: $X — the fund's
NN% call to lag the S&P 500 over the next month"). The daily LLM tweet's usual lead
is the same thing in different words ("Boldest call today: $X lags the S&P 500 over
the next month (NN%)"), so on 29 of the 48 trading days since October the two
afternoon tweets shared one shape, 73 of them said "lag", and none cited the fund's
scored record while quoting confidences that averaged 74% against a ~55% hit rate.

The spotlight is now a different genre: the most instructive call the fund has
*scored* recently — what it said, at what confidence, and what happened — with the
hit rate of calls at that confidence attached, so a reader sees the forward call
(daily tweet) and the settled receipt (spotlight) side by side instead of two
forecasts. Rather than suppress the spotlight on call-led days, it keeps the second
post and changes what it is: the receipts tweet posts only on the morning run and
has posted seven times ever, so resolved calls — the account's differentiated
content — were barely reaching the feed.

Which scored call: ranked by surprise, ``|confidence − outcome| + |alpha|``, so a
confident miss and a confident hit with a large margin both outrank a coin-flip call
that squeaked through. Fresh names (not tweeted in the cooldown window) rank first,
and the forward tweet's symbol is excluded. Calls scored more than
``SPOTLIGHT_SCORED_WINDOW_DAYS`` ago are not considered; on a day with nothing recent
the spotlight falls back to a position's P&L-since-entry note, which quotes no
confidence and so needs no record. If neither exists, no spotlight posts.

Deterministic template: the call, its confidence, the thesis and the result are the
fund's own recorded outputs and the scorer's numbers, so there's nothing for a model
to invent. Thesis text is rounded to one decimal (the PM writes "up 8.79% over 30
days", which is false precision on a monthly return).
"""

import re
from datetime import date, timedelta

from src.agents.receipts_tweet import _direction, _horizon_days, _pct
from src.config import BENCHMARK_SYMBOLS, SPOTLIGHT_SCORED_WINDOW_DAYS
from src.scoring.calibration import was_correct
from src.social.track_record import calibration_note, round_percents

_SITE = "glasshousefund.com"
_TWEET_LIMIT = 280
_TICKER_RE = re.compile(r"^[A-Z]{1,5}$")
_BENCHMARKS = {s.upper() for s in BENCHMARK_SYMBOLS}
# Below this many characters of room, a truncated thesis reads as noise; drop it.
_MIN_THESIS_ROOM = 40


def _confidence(row: dict) -> float:
    try:
        return float(row.get("confidence") or 0)
    except (TypeError, ValueError):
        return 0.0


def _symbol(row) -> str:
    return str(getattr(row, "symbol", None) or (row.get("symbol") if isinstance(row, dict) else "") or "").upper()


def _link(symbol: str) -> str:
    return f"{_SITE}/symbols/{symbol}.html" if _TICKER_RE.match(symbol) else f"{_SITE}/dashboard.html"


def _tag(symbol: str) -> str:
    return f"${symbol}" if _TICKER_RE.match(symbol) else symbol


def _scored_date(row: dict) -> date | None:
    raw = (row.get("result") or {}).get("scored_date")
    try:
        return date.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None


def recently_scored(
    predictions: list[dict], *, today: date, within_days: int = SPOTLIGHT_SCORED_WINDOW_DAYS
) -> list[dict]:
    """Scored rows whose resolution landed within the window (inclusive of today)."""
    cutoff = today - timedelta(days=within_days)
    out = []
    for p in predictions:
        if p.get("status") != "scored" or was_correct(p) is None:
            continue
        scored_on = _scored_date(p)
        if scored_on is not None and cutoff <= scored_on <= today:
            out.append(p)
    return out


def _surprise(row: dict) -> float:
    outcome = 1.0 if was_correct(row) else 0.0
    alpha = (row.get("result") or {}).get("alpha")
    try:
        alpha = abs(float(alpha))
    except (TypeError, ValueError):
        alpha = 0.0
    return abs(_confidence(row) - outcome) + alpha


def pick_scored_call(scored: list[dict], *, exclude: set[str], cooldown: set[str]) -> dict | None:
    """The scored call to feature. Plain equity tickers only: the fund also records
    calls on ^VIX and the benchmarks, which have no symbol hub and no cashtag."""
    eligible = [
        p for p in scored
        if _TICKER_RE.match(_symbol(p)) and _symbol(p) not in _BENCHMARKS and _symbol(p) not in exclude
    ]
    if not eligible:
        return None
    eligible.sort(key=lambda p: (_symbol(p) in cooldown, -_surprise(p), _symbol(p)))
    return eligible[0]


def _assemble(lead: list[str], optional: str, tail: list[str], link: str) -> str:
    """``lead`` + ``optional`` + ``tail`` + link, within the tweet limit. The optional
    line goes in only while it fits (truncated with an ellipsis if at least
    _MIN_THESIS_ROOM chars of it fit); the required lines and the link stay intact."""
    room = _TWEET_LIMIT - len(link) - 1
    required = lead + tail
    base_len = sum(len(line) + 1 for line in required) - 1
    middle: list[str] = []
    if optional:
        spare = room - base_len - 1
        if len(optional) <= spare:
            middle = [optional]
        elif spare >= _MIN_THESIS_ROOM:
            middle = [optional[: spare - 1].rstrip() + "…"]
    body = "\n".join(lead + middle + tail)
    return f"{body[:room].rstrip()}\n{link}"


def render_scored_call(prediction: dict, history: list[dict]) -> str:
    """'Scored: 30d ago the fund said $CRWV would lag the S&P 500 (78% confidence).
    Result: CRWV −5.4% vs SPY −7.7% — ✗ Missed. ...'"""
    symbol = _symbol(prediction)
    result = prediction.get("result") or {}
    verb = "lag" if _direction(prediction) == "UNDERPERFORM" else "beat"
    days = _horizon_days(prediction)
    when = f"{days}d ago" if days else "Earlier"
    conf = _confidence(prediction)
    outcome = "✓ Right." if was_correct(prediction) else "✗ Missed."

    header = (
        f"Scored: {when} the fund said {_tag(symbol)} would {verb} the S&P 500 "
        f"({conf * 100:.0f}% confidence)."
    )
    outcome_line = (
        f"Result: {symbol} {_pct(result.get('symbol_return'))} vs SPY "
        f"{_pct(result.get('spy_return'))} — {outcome}"
    )
    note = calibration_note(history, conf)
    thesis = round_percents(str(prediction.get("thesis") or "").strip())
    said = f'It said: "{thesis}"' if thesis else ""

    return _assemble([header, outcome_line], said, [note] if note else [], _link(symbol))


def pick_position(positions: list, *, exclude: set[str], cooldown: set[str]):
    """The holding with the largest move since entry, fresh names first."""
    eligible = [p for p in positions if _symbol(p) and _symbol(p) not in exclude and p.avg_cost]
    if not eligible:
        return None
    eligible.sort(key=lambda p: (_symbol(p) in cooldown, -abs(p.return_pct), _symbol(p)))
    return eligible[0]


def render_position_note(position, calls: list[dict]) -> str:
    """'Position check: $JNJ is +6.2% since the fund entered at an average $239.58
    (now $254.52). Current read: lag the S&P 500 over the next month — "…"'. The
    fund's stance is given as a direction only — no confidence, so no record owed."""
    symbol = _symbol(position)
    header = (
        f"Position check: {_tag(symbol)} is {position.return_pct * 100:+.1f}% since the fund "
        f"entered at an average ${position.avg_cost:,.2f} (now ${position.current_price:,.2f})."
    )
    stance = ""
    for call in calls or []:
        if _symbol(call) == symbol:
            verb = "lag" if str(call.get("direction") or "").upper() == "UNDERPERFORM" else "beat"
            thesis = round_percents(str(call.get("thesis") or "").strip())
            stance = f"Current read: {verb} the S&P 500 over the next month."
            if thesis:
                stance += f' "{thesis}"'
            break
    return _assemble([header], stance, [], _link(symbol))


def build_spotlight_tweet(
    scored: list[dict],
    *,
    history: list[dict],
    positions: list | None = None,
    calls: list[dict] | None = None,
    exclude: set[str] | None = None,
    cooldown: set[str] | None = None,
) -> str | None:
    """The spotlight tweet, or None when there is nothing to feature.

    ``scored`` is the recently-resolved predictions (see ``recently_scored``);
    ``history`` is every prediction row, for the per-band record; ``positions`` and
    ``calls`` (today's market calls) feed the P&L fallback."""
    exclude = {s.upper() for s in (exclude or set())}
    cooldown = {s.upper() for s in (cooldown or set())}

    call = pick_scored_call(scored or [], exclude=exclude, cooldown=cooldown)
    if call is not None:
        return render_scored_call(call, history)

    position = pick_position(list(positions or []), exclude=exclude, cooldown=cooldown)
    if position is not None:
        return render_position_note(position, calls or [])
    return None
