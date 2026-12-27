from datetime import date, datetime

from src.agents.tweet_generator import TweetGeneratorAgent
from src.models.portfolio import PortfolioSnapshot, Position
from src.models.trade import Trade, TradeAction


def _agent():
    # Bypass __init__ so we don't read the prompt file — we only exercise helpers.
    return TweetGeneratorAgent.__new__(TweetGeneratorAgent)


def test_clean_tweet_removes_repetitive_disclaimer_lines():
    tweet = _agent()._clean_tweet(
        """Trimmed tech and kept cash near 30%.

Simulated portfolio. Not investment advice."""
    )
    assert tweet == "Trimmed tech and kept cash near 30%."


# --- Single-symbol cashtag -------------------------------------------------------

_KNOWN = {"AAPL", "NVDA", "PG", "MA", "BE", "V"}


def test_cashtag_added_when_exactly_one_symbol_mentioned():
    out = _agent()._apply_cashtag("Added AAPL on services strength.", _KNOWN)
    assert out == "Added $AAPL on services strength."


def test_no_cashtag_when_two_symbols_mentioned():
    # Multiple cashtags read as spam, so a multi-name tweet stays plain.
    text = "Trimmed NVDA, added AAPL as the AI trade broadens."
    assert _agent()._apply_cashtag(text, _KNOWN) == text


def test_cashtag_only_the_first_mention_of_the_lone_symbol():
    out = _agent()._apply_cashtag("AAPL into earnings; AAPL guidance is the swing.", _KNOWN)
    assert out == "$AAPL into earnings; AAPL guidance is the swing."


def test_cashtag_is_a_noop_when_already_present():
    text = "Still constructive on $AAPL here."
    assert _agent()._apply_cashtag(text, _KNOWN) == text


def test_cashtag_ignores_a_benchmark_only_reference():
    # SPY/QQQ are excluded from the vocabulary upstream, so "beat SPY" alone earns none.
    known_no_bench = _KNOWN  # already excludes benchmarks
    text = "The book leaned defensive but still beat the tape."
    assert _agent()._apply_cashtag(text, known_no_bench) == text


def test_cashtag_does_not_match_inside_a_longer_word():
    # "V" must not tag the V in "AVGO" or a stray substring.
    text = "AVGO strength carried the week."
    assert _agent()._apply_cashtag(text, {"V"}) == text


def test_known_symbols_excludes_benchmarks_and_includes_context():
    agent = _agent()
    trades = [Trade(datetime(2026, 7, 9), "AAPL", TradeAction.BUY, 10, 312.0)]
    decisions = {"market_calls": [{"symbol": "nvda"}], "trades": [{"symbol": "PG"}]}
    known = agent._known_symbols(_portfolio(), trades, decisions)

    assert {"AAPL", "NVDA", "PG", "MSFT"} <= known  # MSFT is the held position
    assert "SPY" not in known and "QQQ" not in known
    assert "" not in known


def test_generate_cashtags_the_single_traded_symbol(monkeypatch):
    # generate() wires vocabulary + cashtag + truncation together; drive it end-to-end
    # with a stubbed model that returns a plain-ticker tweet (as the prompt instructs).
    agent = _agent()
    agent.system_prompt = "system"
    monkeypatch.setattr(
        "src.agents.tweet_generator.complete_text",
        lambda *a, **k: "Added AAPL as buyback pace and services margin do the work.",
    )
    trades = [Trade(datetime(2026, 7, 9), "AAPL", TradeAction.BUY, 10, 312.0)]
    tweet = agent.generate(_portfolio(), trades, {"trades": [{"symbol": "AAPL"}]}, {})

    assert "$AAPL" in tweet
    assert tweet.endswith("glasshousefund.com/symbols/AAPL.html")  # single name → its hub
    assert len(tweet) <= 280


# --- Read-more link --------------------------------------------------------------


def test_link_points_to_symbol_hub_for_a_single_name():
    agent = _agent()
    text = "Added AAPL on services strength."
    linked = agent._append_link(text, agent._mentioned_symbols(text, _KNOWN))
    assert linked.endswith("\nglasshousefund.com/symbols/AAPL.html")


def test_link_falls_back_to_dashboard_for_multiple_or_no_names():
    agent = _agent()
    two = "Trimmed NVDA, added AAPL."
    none = "Quiet tape, nothing stands out."
    assert agent._append_link(two, agent._mentioned_symbols(two, _KNOWN)).endswith(
        "glasshousefund.com/dashboard.html"
    )
    assert agent._append_link(none, agent._mentioned_symbols(none, _KNOWN)).endswith(
        "glasshousefund.com/dashboard.html"
    )


def test_link_survives_truncation_of_a_long_tweet():
    agent = _agent()
    long = "word " * 80 + "AAPL"
    linked = agent._append_link(long, agent._mentioned_symbols(long, _KNOWN))
    assert len(linked) <= 280
    assert linked.endswith("glasshousefund.com/symbols/AAPL.html")  # URL never trimmed


def _portfolio():
    return PortfolioSnapshot(
        date=date.today(), cash=270_000, positions=[Position("MSFT", 1750, 400, 400)]
    )


def test_context_includes_trade_reasoning_not_cash_or_position_count():
    trades = [Trade(datetime(2026, 7, 9), "AAPL", TradeAction.BUY, 10, 312.0)]
    decisions = {
        "outlook": "NEUTRAL",
        "trades": [{"symbol": "AAPL", "action": "BUY", "reason": "buyback pace and services margin"}],
        "market_calls": [],
    }
    ctx = _agent()._build_context(_portfolio(), trades, decisions, {})

    assert "BUY AAPL" in ctx
    assert "buyback pace and services margin" in ctx  # the WHY is fed to the model
    # The boring facts are deliberately absent.
    assert "positions" not in ctx.lower()
    assert "27.0%" not in ctx and "cash" not in ctx.lower()


def test_context_ties_a_trade_to_its_news_catalyst():
    trades = [Trade(datetime(2026, 7, 9), "AAPL", TradeAction.BUY, 10, 312.0)]
    decisions = {"trades": [{"symbol": "AAPL", "action": "BUY", "reason": "services strength"}]}
    research = {
        "symbol_news": {
            "AAPL": [
                {"title": "Apple guides higher on services strength", "source": "Reuters"},
                {"title": "Analysts lift Apple targets", "source": "CNBC"},
            ],
            "NVDA": [{"title": "Chip demand cools", "source": "WSJ"}],  # untraded — must not appear
        },
        "market_news": [{"title": "Markets extend rally on earnings", "source": "CNBC"}],
    }
    ctx = _agent()._build_context(_portfolio(), trades, decisions, research)

    assert "Apple guides higher on services strength" in ctx  # catalyst behind the trade
    assert "Chip demand cools" not in ctx  # NVDA wasn't traded, so its news isn't attached
    assert "Markets extend rally on earnings" in ctx  # top market headline available


def test_context_surfaces_sharpest_calls_with_direction():
    decisions = {
        "market_calls": [
            {"symbol": "NVDA", "direction": "UNDERPERFORM", "confidence": 0.7, "thesis": "stretched multiple"},
            {"symbol": "AAPL", "direction": "OUTPERFORM", "confidence": 0.65, "thesis": "momentum"},
            {"symbol": "PG", "direction": "OUTPERFORM", "confidence": 0.5, "thesis": "defensive"},
        ],
    }
    ctx = _agent()._build_context(_portfolio(), [], decisions, {})

    # Highest-conviction call first, with a plain-English direction and the thesis.
    assert "NVDA: lag the S&P 500" in ctx
    assert "70% conviction" in ctx
    assert "stretched multiple" in ctx
    assert "AAPL: beat the S&P 500" in ctx
    # No trades today reads as a hold, not a status dump.
    assert "the fund held" in ctx


def test_context_handles_no_decisions_gracefully():
    ctx = _agent()._build_context(_portfolio(), [], {}, {})
    assert "the fund held" in ctx
    assert "positions" not in ctx.lower()


# --- Cooldown / variety ----------------------------------------------------------


def _calls_lead(ctx):
    import re
    block = ctx.split("sharpest directional calls")[1]
    return re.search(r"- (\w+):", block).group(1)


def test_quiet_day_leads_with_a_fresh_name_when_top_call_is_on_cooldown():
    decisions = {
        "market_calls": [
            {"symbol": "AAPL", "confidence": 0.85, "direction": "OUTPERFORM", "thesis": "momentum"},
            {"symbol": "MU", "confidence": 0.70, "direction": "OUTPERFORM", "thesis": "memory cycle"},
        ]
    }
    ctx = _agent()._build_context(_portfolio(), [], decisions, {}, cooldown_symbols={"AAPL"})
    # AAPL has higher conviction but was tweeted recently, so the fresh name leads.
    assert _calls_lead(ctx) == "MU"


def test_highest_conviction_leads_when_nothing_is_on_cooldown():
    decisions = {
        "market_calls": [
            {"symbol": "AAPL", "confidence": 0.85, "direction": "OUTPERFORM", "thesis": "momentum"},
            {"symbol": "MU", "confidence": 0.70, "direction": "OUTPERFORM", "thesis": "memory cycle"},
        ]
    }
    ctx = _agent()._build_context(_portfolio(), [], decisions, {}, cooldown_symbols=set())
    assert _calls_lead(ctx) == "AAPL"


def test_all_on_cooldown_falls_back_to_conviction_order():
    decisions = {
        "market_calls": [
            {"symbol": "AAPL", "confidence": 0.85, "direction": "OUTPERFORM", "thesis": "momentum"},
            {"symbol": "MU", "confidence": 0.70, "direction": "OUTPERFORM", "thesis": "cycle"},
        ]
    }
    ctx = _agent()._build_context(_portfolio(), [], decisions, {}, cooldown_symbols={"AAPL", "MU"})
    # Better a repeat than nothing — highest conviction still leads.
    assert _calls_lead(ctx) == "AAPL"


# --- Calibration-honest calls (2026-12-20) ------------------------------------------
# Market calls verbatim from data/decisions.jsonl run_20261218T180911Z_13051852
# (raw_decision.market_calls); prediction rows from data/predictions.jsonl.

from pathlib import Path  # noqa: E402

from tests.test_track_record import CRWV_MISS, SNDK_HIT_ROWS, XOM_HIT, _band  # noqa: E402

REAL_CALLS = {
    "market_calls": [
        {"symbol": "AAPL", "direction": "UNDERPERFORM", "confidence": 0.66,
         "thesis": "AAPL is down 2.9% over five days and 7.7% over 30 days, with concentration and valuation concerns outweighing the broad rebound."},
        {"symbol": "AVGO", "direction": "OUTPERFORM", "confidence": 0.72,
         "thesis": "AVGO has positive momentum over both five days and 30 days, providing one of the clearest relative-strength profiles in the universe."},
        {"symbol": "CORZ", "direction": "UNDERPERFORM", "confidence": 0.78,
         "thesis": "CORZ is down 23.9% over 30 days, and the modest five-day gain does not repair its high-volatility downtrend."},
    ]
}
REAL_HISTORY = _band(0.72, correct=20, total=32) + _band(0.65, correct=16, total=30) + [CRWV_MISS, XOM_HIT] + SNDK_HIT_ROWS


def test_every_confidence_in_the_context_carries_its_band_record():
    ctx = _agent()._build_context(_portfolio(), [], REAL_CALLS, {}, predictions=REAL_HISTORY)
    block = ctx.split("sharpest directional calls")[1]
    # 70%+ band: 32 fixture rows (20 right) + CRWV wrong + SNDK right = 21/34.
    assert "CORZ: lag the S&P 500 over ~1 month, 78% conviction (our 70%+ calls have hit 62% so far, 21/34)" in block
    assert "AVGO: beat the S&P 500 over ~1 month, 72% conviction (our 70%+ calls have hit 62% so far, 21/34)" in block
    assert "AAPL: lag the S&P 500 over ~1 month, 66% conviction (our 60-69% calls have hit 53% so far, 16/30)" in block
    # The summary block the prompt's rule points at.
    assert "a stated confidence must never appear without the matching record" in block
    assert "- 70%+ calls: 21/34 right (62%)" in block
    assert "- all calls: 38/65 right (58%)" in block  # 32 + 30 band rows + CRWV (wrong), XOM, SNDK


def test_beat_call_leads_over_a_higher_conviction_lag_call():
    # CORZ (lag, 78%) outranks AVGO (beat, 72%) on conviction alone; the beat call
    # leads because the feed already says "lag" four times in five.
    ctx = _agent()._build_context(_portfolio(), [], REAL_CALLS, {}, predictions=REAL_HISTORY)
    assert _calls_lead(ctx) == "AVGO"


def test_cooldown_still_outranks_direction():
    ctx = _agent()._build_context(
        _portfolio(), [], REAL_CALLS, {}, cooldown_symbols={"AVGO"}, predictions=REAL_HISTORY
    )
    assert _calls_lead(ctx) == "CORZ"  # the only fresh names are lag calls; conviction decides


def test_no_history_tells_the_writer_to_quote_no_confidence():
    ctx = _agent()._build_context(_portfolio(), [], REAL_CALLS, {}, predictions=[])
    assert "do NOT quote any confidence percentage" in ctx
    assert "so far" not in ctx


def test_context_rounds_thesis_figures_to_one_decimal():
    calls = {"market_calls": [{"symbol": "AMZN", "direction": "OUTPERFORM", "confidence": 0.68,
                               # run_20260811T183939Z_e758d8df, verbatim.
                               "thesis": "AMZN's 13.05% 30-day gain and positive 5-day return show strong relative momentum, though its large existing portfolio weight argues against adding."}]}
    ctx = _agent()._build_context(_portfolio(), [], calls, {}, predictions=REAL_HISTORY)
    assert "13.1% 30-day gain" in ctx and "13.05" not in ctx


def test_clean_tweet_rounds_the_models_figures_too():
    cleaned = _agent()._clean_tweet("META is up 8.79% over 30 days, 69% (our 60-69% calls have hit 55% so far, 219/400)")
    assert cleaned.startswith("META is up 8.8% over 30 days, 69%")
    assert "219/400" in cleaned


def test_generate_passes_the_prediction_history_into_the_context(monkeypatch):
    import src.agents.tweet_generator as mod

    seen = {}

    def fake_complete(messages, **kwargs):
        seen["context"] = messages[1]["content"]
        return "Call of the day: AVGO beats the S&P over the next month, 72% (our 70%+ calls have hit 62% so far, 21/34)."

    monkeypatch.setattr(mod, "complete_text", fake_complete)
    agent = _agent()
    agent.system_prompt = "test"
    monkeypatch.setattr(agent, "_cooldown_symbols", lambda: set())
    monkeypatch.setattr(agent, "_prediction_history", lambda: REAL_HISTORY)

    tweet = agent.generate(_portfolio(), [], REAL_CALLS, {})

    assert "(our 70%+ calls have hit 62% so far, 21/34)" in seen["context"]
    assert tweet.startswith("Call of the day: $AVGO beats")
    assert tweet.endswith("glasshousefund.com/symbols/AVGO.html")
    assert len(tweet) <= 280


def test_prompt_states_the_calibration_and_no_circular_why_rules():
    prompt = (Path(__file__).resolve().parents[1] / "prompts" / "tweet_writer.txt").read_text()
    assert "NEVER appears without the fund's scored record" in prompt
    assert "BEATS the S&P 500" in prompt and prompt.index("BEATS") < prompt.index("LAGS")
    assert "not the price move" in prompt
    assert "Round every figure to one decimal" in prompt
