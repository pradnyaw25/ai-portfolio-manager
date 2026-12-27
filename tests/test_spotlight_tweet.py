"""The afternoon spotlight: a scored call (what the fund said vs what happened), or a
position's P&L-since-entry when nothing resolved lately. Never a second forward call.

Prediction fixtures are verbatim rows from data/predictions.jsonl; the market calls
are from the 2026-12-18 row of data/decisions.jsonl (raw_decision.market_calls)."""

from datetime import date

from src.agents.spotlight_tweet import (
    build_spotlight_tweet,
    pick_scored_call,
    recently_scored,
    render_position_note,
    render_scored_call,
)
from src.models.portfolio import Position
from tests.test_track_record import CRWV_MISS, OPEN_ROW, SNDK_HIT, XOM_HIT, _band

# run_20261218T180911Z_13051852, raw_decision.market_calls (subset).
CALLS = [
    {"symbol": "AAPL", "direction": "UNDERPERFORM", "confidence": 0.66,
     "thesis": "AAPL is down 2.9% over five days and 7.7% over 30 days, with concentration and valuation concerns outweighing the broad rebound."},
    {"symbol": "AVGO", "direction": "OUTPERFORM", "confidence": 0.72,
     "thesis": "AVGO has positive momentum over both five days and 30 days, providing one of the clearest relative-strength profiles in the universe."},
    {"symbol": "CORZ", "direction": "UNDERPERFORM", "confidence": 0.78,
     "thesis": "CORZ is down 23.9% over 30 days, and the modest five-day gain does not repair its high-volatility downtrend."},
]

# data/portfolio_state.json (2026-12-18).
POSITIONS = [
    Position("JNJ", 543, 239.57778686186228, 254.52000427246094),
    Position("AAPL", 549, 298.6877331913369, 337.2200927734375),
    Position("MA", 100, 486.51, 657.48),
]

# Enough history that the 70%+ band stands on its own and the sub-60% one doesn't.
HISTORY = _band(0.72, correct=20, total=32) + [CRWV_MISS, SNDK_HIT, XOM_HIT, OPEN_ROW]
TODAY = date(2026, 12, 18)


def test_recently_scored_keeps_rows_resolved_inside_the_window_only():
    stale = {**XOM_HIT, "id": "stale", "result": {**XOM_HIT["result"], "scored_date": "2026-11-16"}}
    recent = recently_scored([CRWV_MISS, stale, OPEN_ROW], today=TODAY, within_days=7)
    assert [p["id"] for p in recent] == ["c85e0b15"]
    assert recently_scored([CRWV_MISS], today=date(2027, 1, 1), within_days=7) == []


def test_pick_prefers_the_most_surprising_call():
    # SNDK: right at 86% with an 82-point margin (surprise 0.14 + 0.82). CRWV: wrong
    # at 78% (0.78 + 0.02). XOM: right at 57% (0.43 + 0.05). SNDK, then CRWV, then XOM.
    assert pick_scored_call([XOM_HIT, CRWV_MISS, SNDK_HIT], exclude=set(), cooldown=set())["symbol"] == "SNDK"
    assert pick_scored_call([XOM_HIT, CRWV_MISS], exclude=set(), cooldown=set())["symbol"] == "CRWV"


def test_pick_skips_the_forward_tweets_name_and_deprioritizes_cooldown():
    assert pick_scored_call([SNDK_HIT, CRWV_MISS], exclude={"SNDK"}, cooldown=set())["symbol"] == "CRWV"
    assert pick_scored_call([SNDK_HIT, CRWV_MISS], exclude=set(), cooldown={"SNDK"})["symbol"] == "CRWV"
    # On cooldown but the only name left still beats posting nothing.
    assert pick_scored_call([SNDK_HIT], exclude=set(), cooldown={"SNDK"})["symbol"] == "SNDK"
    assert pick_scored_call([SNDK_HIT], exclude={"SNDK"}, cooldown=set()) is None


def test_pick_skips_index_and_benchmark_calls():
    # The fund records calls on ^VIX (data/predictions.jsonl id 9c45cf6a) and SPY.
    vix = {**CRWV_MISS, "id": "9c45cf6a", "symbol": "^VIX", "confidence": 0.56}
    spy = {**CRWV_MISS, "id": "spy00001", "symbol": "SPY"}
    assert pick_scored_call([vix, spy, XOM_HIT], exclude=set(), cooldown=set())["symbol"] == "XOM"
    assert pick_scored_call([vix, spy], exclude=set(), cooldown=set()) is None


def test_scored_miss_reads_said_vs_happened_with_the_band_record():
    tweet = render_scored_call(CRWV_MISS, HISTORY)
    lines = tweet.split("\n")
    assert lines[0] == "Scored: 30d ago the fund said $CRWV would lag the S&P 500 (78% confidence)."
    assert lines[1] == "Result: CRWV -5.4% vs SPY -7.6% — ✗ Missed."
    # The thesis is optional and trimmed to the room the required lines leave.
    assert lines[2].startswith('It said: "The 46.9% 30-day decline signals elevated AI-infrastructure risk')
    assert lines[2].endswith("…")
    # 32 band rows (20 right) + CRWV wrong + SNDK right = 21/34.
    assert lines[3] == "(our 70%+ calls have hit 62% so far, 21/34)"
    assert lines[4] == "glasshousefund.com/symbols/CRWV.html"
    assert len(tweet) <= 280
    assert tweet.count("$") == 1  # one cashtag, on the first mention only


def test_scored_hit_reads_as_right_and_keeps_the_link_when_the_thesis_is_trimmed():
    tweet = render_scored_call(SNDK_HIT, HISTORY)
    assert "$SNDK would lag the S&P 500 (86% confidence)" in tweet
    assert "Result: SNDK -89.8% vs SPY -7.6% — ✓ Right." in tweet
    assert tweet.endswith("\n(our 70%+ calls have hit 62% so far, 21/34)\nglasshousefund.com/symbols/SNDK.html")
    assert "It said: \"A 51.0% 30-day loss" in tweet and "…" in tweet  # trimmed, not dropped
    assert len(tweet) <= 280


def test_thin_band_falls_back_to_the_overall_record_never_a_small_n_brag():
    tweet = render_scored_call(XOM_HIT, HISTORY)  # 57% → sub-60% band has 1 row
    assert "(our calls have hit 63% so far, 22/35)" in tweet
    assert "sub-60%" not in tweet


def test_no_history_means_no_record_line_but_still_a_tweet():
    tweet = render_scored_call(CRWV_MISS, [])
    assert "so far" not in tweet
    assert tweet.endswith("glasshousefund.com/symbols/CRWV.html")


def test_thesis_percentages_are_rounded_to_one_decimal():
    two_dec = {**CRWV_MISS, "thesis": "CRWV is up 8.79% over 30 days and 4.48% over five days."}
    tweet = render_scored_call(two_dec, HISTORY)
    assert "up 8.8% over 30 days and 4.5% over five days" in tweet
    assert "8.79" not in tweet


def test_build_prefers_a_scored_call_over_the_position_fallback():
    tweet = build_spotlight_tweet([CRWV_MISS], history=HISTORY, positions=POSITIONS, calls=CALLS)
    assert tweet.startswith("Scored: ")


def test_build_falls_back_to_the_biggest_position_move_with_the_funds_read():
    tweet = build_spotlight_tweet([], history=HISTORY, positions=POSITIONS, calls=CALLS, exclude={"MA"})
    lines = tweet.split("\n")
    # AAPL +12.9% beats JNJ +6.2%; MA (+35.1%) is excluded as the forward tweet's name.
    assert lines[0] == "Position check: $AAPL is +12.9% since the fund entered at an average $298.69 (now $337.22)."
    assert lines[1].startswith('Current read: lag the S&P 500 over the next month. "AAPL is down 2.9% over five days')
    assert lines[-1] == "glasshousefund.com/symbols/AAPL.html"
    assert "%" not in lines[1].split("month.")[0]  # the stance carries no confidence number
    assert len(tweet) <= 280


def test_position_note_without_a_current_call_is_just_the_pnl_line():
    tweet = render_position_note(POSITIONS[0], calls=[])
    assert tweet == (
        "Position check: $JNJ is +6.2% since the fund entered at an average $239.58 (now $254.52).\n"
        "glasshousefund.com/symbols/JNJ.html"
    )


def test_build_returns_none_with_nothing_to_feature():
    assert build_spotlight_tweet([], history=HISTORY, positions=[], calls=CALLS) is None
    assert build_spotlight_tweet([], history=HISTORY, positions=POSITIONS, calls=CALLS,
                                 exclude={"JNJ", "AAPL", "MA"}) is None


def test_spotlight_is_never_a_forward_call():
    # The old genre: "the fund's 78% call to lag the S&P 500 over the next month".
    for tweet in (
        build_spotlight_tweet([CRWV_MISS], history=HISTORY, positions=POSITIONS, calls=CALLS),
        build_spotlight_tweet([], history=HISTORY, positions=POSITIONS, calls=CALLS),
    ):
        assert "call to lag" not in tweet and "call to beat" not in tweet
        assert "Spotlight:" not in tweet
