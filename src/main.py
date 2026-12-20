"""Daily-cycle step functions.

Each function here is one step of the daily portfolio cycle (load, mark-to-market,
research, decide, risk-review, execute, journal, report, export, ...). The
LangGraph runner in :mod:`src.workflows.daily_graph` imports this module as
``steps`` and wires the functions into graph nodes — that graph is the single
entrypoint for a run (``scripts/daily_run.py``). This module intentionally has no
orchestration or ``__main__`` of its own.
"""

from src import config
from src.config import ENABLE_DEBATE, INITIAL_CAPITAL, LLM_STRONG_MODEL
from src.llm.cost import summarize_run_cost
from src.storage.run_history_store import RunHistoryStore
from src.storage.portfolio_store import PortfolioStore
from src.storage.trade_store import TradeStore
from src.storage.decision_store import DecisionStore
from src.data_sources.market_data import MarketDataClient
from src.data_sources.news import NewsClient
from src.data_sources.benchmarks import BenchmarkClient
from src.research.market_context import MarketContextBuilder
from src.agents.debate import run_debate
from src.agents.portfolio_manager import PortfolioManagerAgent
from src.agents.research_agent import ResearchAnalyst, build_research_registry
from src.agents.tweet_generator import TweetGeneratorAgent
from src.agents.risk_manager import RiskManagerAgent
from src.agents.risk_events import generate_risk_events
from src.agents.rebalance_checker import RebalanceChecker
from src.models.prediction import Outlook, PortfolioDecision
from src.simulator.portfolio_engine import PortfolioEngine
from src.simulator.performance import PerformanceTracker
from src.reporting.markdown_report import MarkdownReportGenerator
from src.reporting.public_exporter import PublicExporter
from src.storage.prediction_store import PredictionStore, shadow_store_path
from src.llm.routing import shadow_routes
from src.scoring.prediction_scorer import PredictionScorer
from src.utils.logger import get_logger
from src.utils.run_id import utc_now_iso
from src.simulator.benchmark_tracker import BenchmarkTracker
from src.memory.retriever import format_grouped_memory_for_prompt, retrieve_grouped_fund_memory
from src.memory.ingestion_service import ingest_run_memory as ingest_run_memory_service
from src.memory.citations import review_memory_citations
from src.scoring.grounding import check_grounding
from src.social.twitter import TweetPublishResult, publish_tweet as publish_tweet_service

logger = get_logger(__name__)

MEMORY_QUERY = (
    "Relevant prior investment theses, trades, cash decisions, "
    "risk concerns, and portfolio lessons for today's decision."
)


def load_portfolio():
    portfolio_store = PortfolioStore()
    trade_store = TradeStore()
    portfolio = portfolio_store.load()

    if portfolio is None:
        logger.info("No saved portfolio found — initializing fresh with $%.2f", INITIAL_CAPITAL)
        engine = PortfolioEngine(initial_capital=INITIAL_CAPITAL)
    else:
        engine = PortfolioEngine.from_portfolio(portfolio)

    logger.info(
        "Loaded portfolio: cash=$%.2f positions=%d total=$%.2f",
        engine.cash,
        len(engine.positions),
        engine.get_snapshot().total_value,
    )
    return portfolio_store, trade_store, engine


def create_clients():
    return MarketDataClient(), NewsClient(), BenchmarkClient()


def mark_to_market_and_score_predictions(engine, market_data):
    engine.mark_to_market(market_data)

    scorer = PredictionScorer()
    scored = scorer.score_due_predictions(market_data)
    if scored:
        logger.info("Scored %d predictions", len(scored))

    logger.info(
        "After mark-to-market: cash=$%.2f total=$%.2f",
        engine.cash,
        engine.get_snapshot().total_value,
    )

    for symbol, position in list(engine.positions.items())[:5]:
        logger.info(
            "Position %s shares=%s avg=$%.2f price=$%.2f value=$%.2f",
            symbol,
            position.shares,
            position.avg_cost,
            position.current_price,
            position.market_value,
        )

    return scored


def build_research_context(engine, market_data, news_client):
    context_builder = MarketContextBuilder()
    market_context = context_builder.build(
        snapshot=engine.get_snapshot(),
        market_data=market_data,
        news_client=news_client,
    )
    research = market_context.to_dict()
    return research, extract_prices(research)


def extract_prices(research: dict) -> dict[str, float]:
    prices = {}
    for sym in research.get("symbols", []):
        symbol = sym.get("symbol", "")
        price = sym.get("price")
        if price is not None and price > 0:
            prices[symbol] = price
    return prices


def retrieve_memory_context(research: dict | None = None):
    memory_result = retrieve_grouped_fund_memory(
        query=MEMORY_QUERY,
        symbols=extract_memory_symbols(research or {}),
        k_per_group=4,
    )
    memory_context = memory_result.chunks
    memory_groups = format_grouped_memory_for_prompt(memory_result.grouped)

    logger.info("Memory status=%s chunks=%d", memory_result.status, len(memory_context))
    if memory_result.error:
        logger.warning("Memory error: %s", memory_result.error)
    for item in memory_context:
        logger.info("Memory source: %s", item["metadata"])

    return memory_result, memory_context, memory_groups


def extract_memory_symbols(research: dict) -> list[str]:
    symbols = []
    for holding in research.get("holdings", []):
        symbol = holding.get("symbol")
        if symbol:
            symbols.append(str(symbol).upper())
    for symbol_context in research.get("symbols", [])[:12]:
        symbol = symbol_context.get("symbol")
        if symbol:
            symbols.append(str(symbol).upper())
    return sorted(set(symbols))


def run_research_followup(engine, market_data, news_client, research, memory_context):
    """Tool-calling research agent — targeted follow-up that augments the base
    context with a brief (merged into ``research``) and its tool-call trace."""
    snapshot = engine.get_snapshot()
    registry = build_research_registry(market_data, news_client, snapshot)
    brief = ResearchAnalyst().investigate(research, registry)
    research["research_brief"] = brief.get("brief", "")
    return brief


def decide_trades(engine, research, benchmark_client, memory_context):
    portfolio = engine.get_snapshot()
    benchmark = benchmark_client.get_sp500_performance()
    if ENABLE_DEBATE:
        return run_debate(
            portfolio=portfolio, research=research, benchmark=benchmark, memory=memory_context
        )
    # Ablation path: the PM decides directly, no committee.
    return PortfolioManagerAgent().decide(
        portfolio=portfolio, research=research, benchmark=benchmark, memory=memory_context
    )


def review_risk(decisions, engine, prices):
    snapshot = engine.get_snapshot()

    # Deterministic risk-engine exits (stop-loss / take-profit) are generated from
    # the marked-to-market book and take precedence over any LLM trade for the same
    # symbol, then flow through the same guardrails as everything else.
    risk_events = generate_risk_events(snapshot)
    exited_symbols = {event["symbol"] for event in risk_events}
    llm_trades = [
        trade
        for trade in decisions.get("trades", [])
        if str(trade.get("symbol", "")).upper() not in exited_symbols
    ]

    review = RiskManagerAgent().review(
        raw_trades=risk_events + llm_trades,
        portfolio=snapshot,
        prices=prices,
    )
    review.risk_events = risk_events
    return review


def check_rebalance(engine, risk_review, prices, research):
    rebalance = RebalanceChecker()
    rebalance_result = rebalance.check(
        portfolio=engine.get_snapshot(),
        approved_trades=risk_review.approved,
        prices=prices,
        research=research,
    )
    return rebalance_result, risk_review.approved + rebalance_result.extra_trades


def execute_trades(engine, approved_trades, market_data, trade_store, run_id):
    trades = engine.execute_trades(approved_trades, market_data)
    for trade in trades:
        trade.run_id = run_id
    # Batch upsert keyed by run_id so re-running the same run is idempotent.
    trade_store.save_run(run_id, trades)
    return trades


def track_buy_predictions(trades, approved_trades, market_data):
    prediction_store = PredictionStore()
    try:
        spy_price = market_data.get_price("SPY")
    except Exception:
        spy_price = 0

    confidence_map = {t.symbol: t.confidence for t in approved_trades}
    for trade in trades:
        if trade.action.value == "BUY" and spy_price > 0:
            prediction_store.create_from_trade(
                trade=trade,
                confidence=confidence_map.get(trade.symbol, 0.5),
                spy_price=spy_price,
                model=LLM_STRONG_MODEL,
            )


def record_market_calls(decisions, trades, approved_trades, research, market_data, run_id):
    """Record one standalone, benchmark-relative prediction per researched name at
    each configured horizon — decoupled from whether the fund traded it.

    Predictions are the calibration artifact, so they must sample the LLM's full
    confidence distribution, not just the high-conviction names that cleared every
    risk guardrail and became BUYs. Runs on HOLD days too. ``became_trade`` preserves
    the traded-vs-all slice. Falls back to the legacy BUY-only path when the model
    emits no ``market_calls`` (older prompt), so nothing regresses.
    """
    store = PredictionStore()
    try:
        spy_price = market_data.get_price("SPY")
    except Exception:
        spy_price = 0
    if spy_price <= 0:
        logger.warning("No SPY price — skipping market-call predictions")
        return

    calls = (decisions or {}).get("market_calls") or []
    if not calls:
        track_buy_predictions(trades or [], approved_trades or [], market_data)
        return

    executed_buys = {t.symbol for t in (trades or []) if t.action.value == "BUY"}
    recorded = _record_calls(
        store,
        calls,
        research=research,
        market_data=market_data,
        spy_price=spy_price,
        run_id=run_id,
        # Market calls are a strong-tier product: they come out of the portfolio
        # manager's decision. Records the configured route rather than the served
        # one, so a fallback (unset today) would not show.
        model=LLM_STRONG_MODEL,
        executed_buys=executed_buys,
    )
    logger.info(
        "Recorded %d market-call prediction(s) across %d horizon(s) from %d call(s)",
        recorded, len(PredictionStore.HORIZONS), len(calls),
    )


def _record_calls(
    store,
    calls,
    *,
    research,
    market_data,
    spy_price,
    run_id,
    model,
    executed_buys=frozenset(),
    provider=None,
    role=None,
):
    """Write one prediction per (call, horizon) into ``store``; returns how many opened."""
    prices = extract_prices(research or {})
    recorded = 0
    for call in calls:
        symbol = str(call.get("symbol", "")).upper()
        if not symbol:
            continue
        price = prices.get(symbol)
        if not price:
            try:
                price = market_data.get_price(symbol)
            except Exception:
                price = 0
        if not price or price <= 0:
            continue
        for horizon in PredictionStore.HORIZONS:
            created = store.create_call(
                run_id=run_id,
                symbol=symbol,
                direction=call.get("direction", "OUTPERFORM"),
                confidence=float(call.get("confidence", 0.5) or 0.5),
                thesis=call.get("thesis", "") or "",
                start_price=price,
                spy_price=spy_price,
                horizon=horizon,
                became_trade=symbol in executed_buys,
                model=model,
                provider=provider,
                role=role,
            )
            if created is not None:
                recorded += 1
    return recorded


def shadow_market_calls(decisions, research, engine, benchmark_client, memory_groups, market_data, run_id):
    """Multi-model live calibration: send the portfolio manager's *exact* prompt —
    same snapshot, same market context, same debate transcript — to every configured
    comparison route and record only their ``market_calls`` as shadow predictions,
    one file per model. Nothing here trades, tweets, or touches the fund's own file.

    Returns a per-route summary for run_status. A route that fails is reported and
    skipped; the others still run. Disabled (empty summary) when no routes are set.
    """
    routes = shadow_routes()
    if not routes:
        return {}
    if not (decisions or {}).get("market_calls"):
        # The fund's own prompt produced no calls (older prompt); a comparison
        # against nothing is not a comparison.
        return {"status": "skipped: the fund recorded no market calls this run"}

    try:
        spy_price = market_data.get_price("SPY")
    except Exception:
        spy_price = 0
    if spy_price <= 0:
        return {"status": "skipped: no SPY price"}

    portfolio = engine.get_snapshot()
    benchmark = benchmark_client.get_sp500_performance()
    # The live PM decides *after* the debate and sees its transcript; the shadows
    # must see the same transcript or the prompts differ and the comparison is void.
    analysts = (decisions or {}).get("debate") or None
    manager = PortfolioManagerAgent()

    summary = {}
    for route in routes:
        key = f"{route.provider}:{route.model}"
        try:
            decision = manager.decide(
                portfolio, research, benchmark, memory=memory_groups, analysts=analysts, route=route
            )
            calls = decision.get("market_calls") or []
            recorded = _record_calls(
                PredictionStore(shadow_store_path(route.provider, route.model)),
                calls,
                research=research,
                market_data=market_data,
                spy_price=spy_price,
                run_id=run_id,
                model=route.model,
                provider=route.provider,
                role="shadow",
            )
            summary[key] = {"calls": len(calls), "recorded": recorded}
            logger.info("Shadow %s: %d call(s), %d prediction(s) opened", key, len(calls), recorded)
        except Exception as exc:  # one provider's outage must not cost the others
            summary[key] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
            logger.warning("Shadow %s failed: %s", key, exc)
    return summary


def run_grounding_check(decisions, research, memory_context, snapshot):
    """Verify the decision's claims are grounded in the context it had."""
    return check_grounding(
        decisions,
        research=research,
        memory=memory_context,
        portfolio=snapshot,
    ).to_dict()


def journal_run(
    *,
    engine,
    decisions,
    risk_review,
    rebalance_result,
    trades,
    memory_context,
    memory_result,
    grounding=None,
    research_brief=None,
    research=None,
    run_id,
):
    citation_review = review_memory_citations(
        raw_decision=decisions,
        memory_used=memory_context,
    )
    DecisionStore().save(
        portfolio=engine.get_snapshot(),
        raw_decision=decisions,
        approved=risk_review.approved,
        rejected=risk_review.rejected,
        executed=trades,
        cash_thesis=rebalance_result.cash_thesis or decisions.get("cash_thesis"),
        rebalance_trades=rebalance_result.extra_trades,
        risk_events=getattr(risk_review, "risk_events", []),
        memory_used=memory_context,
        memory_status=memory_result.status,
        memory_error=memory_result.error,
        memory_citations=citation_review.to_dict()["citations"],
        memory_citation_warnings=citation_review.warnings,
        grounding=grounding,
        research_brief=research_brief,
        news_sources=collect_news_sources(research or {}),
        run_id=run_id,
    )


# Cap per run: enough to cite a day's reasoning without bloating decisions.jsonl,
# which the site serves in full and which is already the largest file in data/.
MAX_JOURNALLED_SOURCES = 24


def collect_news_sources(research: dict) -> list[dict]:
    """The articles that actually fed this run, flattened for the decision journal.

    The researcher fetches news normalized to ``{title, link, published, source}``
    (``src/data_sources/news.py``) and puts it in the prompt, but nothing persisted it
    — so every decision page cited zero sources while the reasoning behind it was
    demonstrably news-driven. Journalling them here makes the pages auditable.

    Market-wide news first, then per-symbol, deduped by link.
    """
    out: list[dict] = []
    seen: set[str] = set()

    def add(item, symbol=None):
        if not isinstance(item, dict):
            return
        link = str(item.get("link") or "").strip()
        title = str(item.get("title") or "").strip()
        # A source with no link can't be cited, and one with no title can't be read.
        if not link or not title or link in seen or len(out) >= MAX_JOURNALLED_SOURCES:
            return
        seen.add(link)
        out.append(
            {
                "symbol": symbol,
                "title": title,
                "link": link,
                "source": str(item.get("source") or "").strip() or None,
                "published": str(item.get("published") or "").strip() or None,
            }
        )

    for item in research.get("market_news") or []:
        add(item)
    for symbol, items in (research.get("symbol_news") or {}).items():
        for item in items or []:
            add(item, symbol=str(symbol).upper())
    return out


def save_portfolio_and_performance(portfolio_store, snapshot, market_data):
    portfolio_store.save(snapshot)
    PerformanceTracker().record(snapshot)
    BenchmarkTracker().record(market_data)


def generate_report_and_tweet(snapshot, trades, research, decisions, approved_trades, run_id):
    portfolio_decision = PortfolioDecision(
        reasoning=decisions.get("summary", ""),
        trades=approved_trades,
        outlook=Outlook(decisions["outlook"]) if "outlook" in decisions else Outlook.NEUTRAL,
        risk_assessment=decisions.get("risk_assessment", ""),
    )

    report_markdown = MarkdownReportGenerator().generate(
        snapshot,
        trades,
        research,
        portfolio_decision,
        run_id=run_id,
    )
    tweet = TweetGeneratorAgent().generate(snapshot, trades, decisions, research)
    logger.info("Generated tweet: %s", tweet)
    return report_markdown, tweet


def schedule_fields() -> dict:
    """Which slot this run serves and how it was scheduled, for the run_history row.

    ``slot`` is read back by the run-health watchdog and by the already-served check
    that lets backup fires stand down, so it must be the slot the WORKFLOW derived
    from the cron, never inferred from the clock here. None on a manual dispatch or a
    local run; readers then fall back to the start-hour heuristic.
    """
    schedule = {
        "slot_time": config.RUN_SLOT_TIME,
        "cron": config.RUN_CRON,
        "fired_at": config.RUN_FIRED_AT,
        "scheduler_delay_min": config.RUN_SCHEDULER_DELAY_MIN,
    }
    return {
        "slot": config.RUN_SLOT,
        "schedule": schedule if any(v is not None for v in schedule.values()) else None,
    }


def build_run_status(run_id, started_at, memory_result, memory_context, trades, snapshot):
    warnings = []
    if memory_result.error:
        warnings.append(f"Memory unavailable: {memory_result.error}")

    return {
        "run_id": run_id,
        "status": "success",
        "started_at": started_at,
        "completed_at": utc_now_iso(),
        **schedule_fields(),
        "memory_status": memory_result.status,
        "memory_error": memory_result.error,
        "memory_chunks": len(memory_context),
        "trades_executed": len(trades),
        "warnings": warnings,
        "errors": [],
        "memory_ingestion": None,
        "tweet_publish": None,
        "llm": summarize_run_cost(run_id),
        "portfolio_value": snapshot.total_value,
        "cash_pct": snapshot.cash_pct,
    }


def record_run_history(run_status):
    """Persist the run's final status durably and refresh the public export."""
    if not run_status:
        return
    try:
        RunHistoryStore().record(run_status)
        PublicExporter().write_run_history()
    except Exception as exc:  # run history is best-effort, never fatal
        logger.warning("Failed to record run history: %s", exc)


def build_failure_run_status(
    run_id,
    started_at,
    *,
    failed_step: str | None,
    errors: list[str],
    warnings: list[str] | None = None,
    snapshot=None,
):
    return {
        "run_id": run_id,
        "status": "failed",
        "started_at": started_at,
        "completed_at": utc_now_iso(),
        **schedule_fields(),
        "failed_step": failed_step,
        "memory_status": None,
        "memory_error": None,
        "memory_chunks": 0,
        "trades_executed": 0,
        "warnings": warnings or [],
        "errors": errors,
        "memory_ingestion": None,
        "tweet_publish": None,
        "llm": summarize_run_cost(run_id),
        "portfolio_value": snapshot.total_value if snapshot is not None else None,
        "cash_pct": snapshot.cash_pct if snapshot is not None else None,
    }


def publish_tweet(tweet, run_id, run_status, grounding=None):
    if grounding and grounding.get("status") == "flagged":
        logger.warning("Tweet blocked — decision failed grounding check: %s", grounding.get("issues"))
        result = TweetPublishResult(
            status="blocked_grounding",
            posted=False,
            dry_run=False,
            text=tweet,
            error="decision failed grounding check",
            run_id=run_id,
        )
        run_status["tweet_publish"] = result.to_dict()
        run_status.setdefault("warnings", []).append(
            "Tweet blocked: decision failed grounding check"
        )
        return result

    result = publish_tweet_service(tweet, run_id=run_id)
    run_status["tweet_publish"] = result.to_dict()
    if result.status not in {"posted", "dry_run", "skipped"}:
        run_status.setdefault("warnings", []).append(
            f"Tweet publish status={result.status}: {result.error}"
        )
    return result


def publish_receipts_tweet(scored_predictions, run_id, run_status):
    """Post a scorecard tweet for the predictions that resolved this run — the fund
    grading its own past calls. No-op when nothing resolved. The receipts are factual
    (straight from the scorer), so unlike the daily tweet they carry no grounding gate."""
    if not scored_predictions:
        return None

    from src.agents.receipts_tweet import build_receipts_tweet
    from src.social.track_record import compute_record, load_predictions

    record = compute_record(load_predictions())

    text = build_receipts_tweet(scored_predictions, record)
    if not text:
        return None

    result = publish_tweet_service(text, run_id=run_id)
    run_status["receipts_publish"] = result.to_dict()
    if result.status not in {"posted", "dry_run", "skipped"}:
        run_status.setdefault("warnings", []).append(
            f"Receipts tweet status={result.status}: {result.error}"
        )
    logger.info("Receipts tweet (%d resolved): %s", len(scored_predictions), text)
    return result


def publish_spotlight_tweet(decisions, snapshot, forward_tweet, run_id, run_status):
    """Post the afternoon run's second tweet: the most instructive recently *scored*
    call (what the fund said vs what happened, with the record for that confidence
    band), or a position's P&L-since-entry note when nothing has resolved lately.
    Avoids the name the forward tweet already led with and prefers a fresh name via
    the cooldown. Factual (scorer output + the fund's own recorded words), so no
    grounding gate."""
    from datetime import UTC, datetime

    from src.agents.spotlight_tweet import build_spotlight_tweet, recently_scored
    from src.social.cooldown import load_recent_posts, recent_tweet_symbols, symbols_in_text
    from src.social.track_record import load_predictions

    now = datetime.now(UTC)
    history = load_predictions()
    cooldown = recent_tweet_symbols(load_recent_posts(), now=now)
    exclude = symbols_in_text(forward_tweet or "")  # don't repeat the forward tweet's name

    text = build_spotlight_tweet(
        recently_scored(history, today=now.date()),
        history=history,
        positions=list(getattr(snapshot, "positions", None) or []),
        calls=(decisions or {}).get("market_calls") or [],
        exclude=exclude,
        cooldown=cooldown,
    )
    if not text:
        return None

    result = publish_tweet_service(text, run_id=run_id)
    run_status["spotlight_publish"] = result.to_dict()
    if result.status not in {"posted", "dry_run", "skipped"}:
        run_status.setdefault("warnings", []).append(
            f"Spotlight tweet status={result.status}: {result.error}"
        )
    logger.info("Spotlight tweet: %s", text)
    return result


def update_tweet_publish_status(tweet_publish_result, run_status):
    # Refresh the public run status (headline portfolio value). Tweet publish
    # details are no longer exported to the public site — see public_exporter.
    PublicExporter().write_run_status(run_status)


def ingest_run_memory(run_id, report_markdown):
    return ingest_run_memory_service(
        run_id=run_id,
        report_markdown=report_markdown,
    )


def export_run_status(run_status):
    PublicExporter().write_run_status(run_status)


def export_public_artifacts(snapshot, trades, tweet, report_markdown, run_id, run_status):
    PublicExporter().export(
        snapshot,
        trades,
        tweet,
        report_markdown,
        run_id=run_id,
        run_status=run_status,
    )


def export_baseline_comparison(market_data):
    """Refresh the dashboard's fund-vs-baselines panel (roadmap V1-1)."""
    PublicExporter().write_baseline_comparison(market_data)
