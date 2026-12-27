import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).parent.parent

# Load only this checkout's own .env. A bare load_dotenv() searches *upward* from this
# file, so a git worktree under .claude/worktrees/<name>/ with no .env of its own
# inherited the main checkout's — POST_TWEET=true and the live X keys included — and a
# pytest run there made a real request to the X API (docs/incidents.md, 2026-12-21).
# Variables already set in the shell still win: load_dotenv never overrides them.
load_dotenv(PROJECT_ROOT / ".env")

DATA_DIR = PROJECT_ROOT / "data"
REPORTS_DIR = PROJECT_ROOT / "reports"
PROMPTS_DIR = PROJECT_ROOT / "prompts"
CONFIG_DIR = PROJECT_ROOT / "config"

DATA_DIR.mkdir(exist_ok=True)
REPORTS_DIR.mkdir(exist_ok=True)

NEWS_API_KEY = os.getenv("NEWS_API_KEY", "")
# Default to the keyless, real-time Google News RSS feed; NewsAPI (free tier has a
# ~24h delay and a 100/day cap) is used only as a fallback when RSS returns nothing.
# Set true to prefer NewsAPI first (worth it on a paid plan).
PREFER_NEWSAPI = os.getenv("PREFER_NEWSAPI", "false").lower() in {"1", "true", "yes"}
# Per-symbol news is fetched for held positions AND this many of the biggest-moving
# watchlist names we don't hold — so the analysts get catalysts for candidates, not
# just incumbents (otherwise unowned universe names never get a case made for them).
WATCHLIST_NEWS_LIMIT = int(os.getenv("WATCHLIST_NEWS_LIMIT", "6"))
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY", "")
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "fund_memory")
SEC_USER_AGENT = os.getenv(
    "SEC_USER_AGENT",
    "ai-portfolio-manager contact@example.com",
)
POST_TWEET = os.getenv("POST_TWEET", "false").lower() in {"1", "true", "yes"}
# Optional: post the weekly investor letter as an X thread. Off by default.
POST_INVESTOR_LETTER = os.getenv("POST_INVESTOR_LETTER", "false").lower() in {"1", "true", "yes"}
# The daily cycle runs twice on weekdays, serving the 14:40 ("morning") and 17:50
# ("afternoon") UTC slots. Receipts tweets (prediction scorecards) post only on the
# morning run, the spotlight only on the afternoon one, so the fund posts at most one
# of each a day. Which run this is comes from the workflow: RUN_SLOT is derived from
# the cron that fired (daily-run.yml) and is authoritative, so a morning run that
# GitHub's scheduler lands at 19:00 UTC is still the morning run. Only when RUN_SLOT
# is unset (manual dispatch, local `make run`) is the run's UTC start hour compared
# against this cutoff; keep it between the two slot times.
RECEIPTS_MORNING_CUTOFF_HOUR_UTC = int(os.getenv("RECEIPTS_MORNING_CUTOFF_HOUR_UTC", "17"))
RUN_SLOTS = ("morning", "afternoon")
# A workflow_dispatch run is recorded as "manual": it is neither slot, so the
# watchdog never counts it as one and it never stops a scheduled fire from running.
# Only the two real slots decide receipts vs spotlight; manual falls back to the hour.
MANUAL_SLOT = "manual"
_run_slot = os.getenv("RUN_SLOT", "").strip().lower()
RUN_SLOT = _run_slot if _run_slot in RUN_SLOTS + (MANUAL_SLOT,) else None
# The rest of the scheduling context, recorded on the run_history row so the
# scheduler-delay distribution can be read straight from data/ instead of being
# reconstructed from `gh run list`. All optional; empty outside GitHub Actions.
RUN_SLOT_TIME = os.getenv("RUN_SLOT_TIME", "").strip() or None
RUN_CRON = os.getenv("RUN_CRON", "").strip() or None
RUN_FIRED_AT = os.getenv("RUN_FIRED_AT", "").strip() or None
_delay = os.getenv("RUN_SCHEDULER_DELAY_MIN", "").strip()
RUN_SCHEDULER_DELAY_MIN = int(_delay) if _delay.lstrip("-").isdigit() else None
# A symbol tweeted within this many days is "on cooldown" and deprioritized when the
# daily tweet picks which name to lead with, so the feed doesn't repeat the same call
# day after day (variety engine — roadmap W02).
TWEET_SYMBOL_COOLDOWN_DAYS = int(os.getenv("TWEET_SYMBOL_COOLDOWN_DAYS", "3"))
# The afternoon run posts a second "spotlight" tweet featuring a call that *resolved*
# within this many days — what the fund said vs what happened (the scorer lands
# resolutions in batches when runs are missed, so "today only" would often find
# nothing). Older than this, it falls back to a position's P&L-since-entry note.
SPOTLIGHT_SCORED_WINDOW_DAYS = int(os.getenv("SPOTLIGHT_SCORED_WINDOW_DAYS", "7"))
X_API_KEY = os.getenv("X_API_KEY", "")
X_API_SECRET = os.getenv("X_API_SECRET", "")
X_ACCESS_TOKEN = os.getenv("X_ACCESS_TOKEN", "")
X_ACCESS_TOKEN_SECRET = os.getenv("X_ACCESS_TOKEN_SECRET", "")

INITIAL_CAPITAL = float(os.getenv("INITIAL_CAPITAL", "1000000"))
MAX_POSITION_SIZE = float(os.getenv("MAX_POSITION_SIZE", "0.10"))

MIN_TRADE_CONFIDENCE = float(os.getenv("MIN_TRADE_CONFIDENCE", "0.60"))
MAX_DAILY_TURNOVER = float(os.getenv("MAX_DAILY_TURNOVER", "0.20"))
REBALANCE_TURNOVER = float(os.getenv("REBALANCE_TURNOVER", "0.75"))
TARGET_CASH_PCT = float(os.getenv("TARGET_CASH_PCT", "0.25"))
REBALANCE_MIN_DEPLOY_PCT = float(os.getenv("REBALANCE_MIN_DEPLOY_PCT", "0.05"))

# Risk Engine V2. Cap exposure to any single GICS sector (config/sectors.yaml),
# and auto-exit positions that breach a stop-loss or take-profit threshold
# (fraction of cost basis).
MAX_SECTOR_CONCENTRATION = float(os.getenv("MAX_SECTOR_CONCENTRATION", "0.40"))
STOP_LOSS_PCT = float(os.getenv("STOP_LOSS_PCT", "0.15"))
TAKE_PROFIT_PCT = float(os.getenv("TAKE_PROFIT_PCT", "0.40"))

BENCHMARK_SYMBOLS = [
    s.strip()
    for s in os.getenv("BENCHMARK_SYMBOLS", "SPY,QQQ").split(",")
    if s.strip()
]

# LLM gateway configuration. Calls are routed by tier: a "strong" tier (final
# decisions, PM synthesis, judges) and a "cheap" tier (analysts, summaries,
# tweets). Each tier resolves to a (provider, model) route; an optional fallback
# route is tried if the primary provider fails after retries.
#
# Both tiers moved to the gpt-5.6 family on 2026-08-08, measured via
# `make eval-compare` on the 8 golden scenarios with the judge held at gpt-4o
# (two runs; docs/model-selection.md has the table and the caveats):
#
#   gpt-4.1-mini (old strong)  3.79 / 3.71 quality   $0.00173/scenario
#   gpt-5.6-luna               4.04 / 4.17           $0.00162
#   gpt-5.6-terra              4.08 / 4.21           $0.01421
#
# terra takes the strong tier: it scored highest in both runs, and the tier exists
# precisely so the decisions that matter (PM synthesis, judges, rebalance, letters)
# can run a better model than the chatter. luna takes the cheap tier, where it beats
# the outgoing gpt-4o-mini on quality for ~2x the output price — still fractions of
# a cent a day at this volume.
#
# The split is deliberate. Pointing both tiers at one model, as an earlier draft of
# this change did, makes the routing vestigial — the exact state this file's
# docs/model-selection.md was written to end.
#
# NOTE the gpt-5.6 family rejects temperature=0 (400, "only the default (1)"), so
# every eval that pins temperature is running these models at 1. The provider drops
# the parameter automatically; see src/llm/providers/openai_provider.py, which also
# absorbs the family's other two quirks (max_tokens renamed to max_completion_tokens,
# and function tools requiring reasoning_effort="none"). Both were found by failed
# production runs on 2026-08-10. **Run `make probe-models` before changing a model
# here** — it exercises every call shape the pipeline uses and names any new quirk.
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai")  # legacy default provider
LLM_STRONG_MODEL = os.getenv("LLM_STRONG_MODEL", "gpt-5.6-terra")
LLM_CHEAP_MODEL = os.getenv("LLM_CHEAP_MODEL", "gpt-5.6-luna")
LLM_STRONG_PROVIDER = os.getenv("LLM_STRONG_PROVIDER", LLM_PROVIDER)
LLM_CHEAP_PROVIDER = os.getenv("LLM_CHEAP_PROVIDER", LLM_PROVIDER)

# The judge tier: the grounding gate and the decision-quality rubric. Deliberately
# NOT the strong tier, and deliberately slow to change.
#
# A judge that follows the model under test measures nothing — upgrade the model and
# you silently upgrade the grader too. `scripts/compare_strong_model.py` has always
# held its judge fixed for exactly this reason; the *live* grounding gate did not,
# until 2026-08-10. When both tiers moved to gpt-5.6 on 08-08, the first two runs on
# the new model both failed grounding, against 1 flagged run in the previous 42 — and
# because the swap moved the writer and the referee together, that number could not
# distinguish "worse rationale" from "stricter grader". Pinning the judge makes the
# next such comparison answerable.
#
# gpt-4.1-mini is the incumbent referee: 41 of 42 runs judged grounded, no known
# false-block since the 2026-07-06 rounding-error incident. Change it on purpose,
# with a measurement, and expect it to reset the grounding base rate.
LLM_JUDGE_MODEL = os.getenv("LLM_JUDGE_MODEL", "gpt-4.1-mini")
LLM_JUDGE_PROVIDER = os.getenv("LLM_JUDGE_PROVIDER", LLM_PROVIDER)
LLM_FALLBACK_PROVIDER = os.getenv("LLM_FALLBACK_PROVIDER", "")  # empty = no fallback
LLM_FALLBACK_MODEL = os.getenv("LLM_FALLBACK_MODEL", "")
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "1.0"))
LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "2"))
# Per-request timeout (seconds). The OpenAI SDK defaults to 600s, so a stalled
# connection can hang a whole run; cap it low enough that the gateway's backoff
# retry kicks in instead. Normal PM/debate calls finish in 10–15s.
LLM_REQUEST_TIMEOUT = float(os.getenv("LLM_REQUEST_TIMEOUT", "60"))
LLM_CALL_LOG = DATA_DIR / "llm_calls.jsonl"

# OpenAI-compatible providers beyond OpenAI itself, as "name=base_url" pairs. Each
# is served by OpenAIProvider pointed at that base_url and authenticated with the
# env var <NAME>_API_KEY (GROQ_API_KEY for groq). A provider whose key is missing is
# simply not registered, so an unconfigured comparison model can never break the
# fund's own calls. Groq ships by default because that is where the Llama
# comparison runs; Anthropic's OpenAI-compatible endpoint can be added the same way
# (run `make probe-models` first — the gateway's structured-output path assumes
# json_object mode, and compatibility layers differ on it).
def _parse_compat_providers(raw: str) -> dict[str, str]:
    providers: dict[str, str] = {}
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        name, sep, base_url = item.partition("=")
        name, base_url = name.strip().lower(), base_url.strip()
        if not sep or not name or not base_url:
            raise ConfigError(
                f"LLM_COMPAT_PROVIDERS entry {item!r} must look like name=https://host/v1"
            )
        providers[name] = base_url
    return providers


LLM_COMPAT_PROVIDERS: dict[str, str] = _parse_compat_providers(
    os.getenv("LLM_COMPAT_PROVIDERS", "groq=https://api.groq.com/openai/v1")
)

SUPPORTED_LLM_PROVIDERS = {"openai"} | set(LLM_COMPAT_PROVIDERS)

# Multi-model live calibration. Every cycle, the portfolio manager's prompt — the
# exact prompt, same debate transcript, same market context — is also sent to each
# of these "provider:model" routes, and only their `market_calls` are kept, as
# shadow predictions in data/predictions_shadow/<provider>__<model>.jsonl. They
# never trade, tweet, or reach the fund's own calibration page; they exist so the
# question "whose stated confidence is honest?" gets answered on the same questions
# on the same day, instead of across a model swap in different market regimes
# (gpt-4.1-mini vs gpt-5.6-terra, Jul vs Aug–Sep 2026, was exactly that confound).
# Empty by default: nothing runs and nothing costs until a route is configured —
# in production via the CALIBRATION_SHADOW_ROUTES repository variable.
def _parse_routes(raw: str) -> list[tuple[str, str]]:
    routes: list[tuple[str, str]] = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        provider, sep, model = item.partition(":")
        provider, model = provider.strip().lower(), model.strip()
        if not sep or not provider or not model:
            raise ConfigError(
                f"CALIBRATION_SHADOW_ROUTES entry {item!r} must look like provider:model"
            )
        if (provider, model) not in routes:
            routes.append((provider, model))
    return routes


CALIBRATION_SHADOW_ROUTES: list[tuple[str, str]] = _parse_routes(
    os.getenv("CALIBRATION_SHADOW_ROUTES", "")
)

# Observability. Langfuse tracing is optional: enabled only when both keys are
# set, otherwise all tracing is a no-op. Run history is a durable record of every
# run's final status (not just the latest).
# Market/news data resilience. Both sources used to swallow every error and return
# an empty result, so a 429 looked exactly like a delisted ticker and the fund
# decided on whatever partial data arrived. Raised errors are retried with backoff;
# a batch that loses more than MAX_MISSING_PCT of its symbols raises instead, because
# a decision built on a fraction of the universe should fail loudly rather than
# publish.
MARKET_DATA_MAX_RETRIES = int(os.getenv("MARKET_DATA_MAX_RETRIES", "3"))
MARKET_DATA_MAX_MISSING_PCT = float(os.getenv("MARKET_DATA_MAX_MISSING_PCT", "0.25"))
NEWS_MAX_RETRIES = int(os.getenv("NEWS_MAX_RETRIES", "2"))

LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY", "")
LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY", "")
# Accept LANGFUSE_BASE_URL as well as LANGFUSE_HOST. The Python SDK calls it HOST,
# but Langfuse's own setup UI and JS SDK call it BASE_URL, so that is the name people
# actually paste into their env — and getting it wrong fails *silently*: the client
# constructs happily against the default host, logs "tracing enabled", and then the
# traces never arrive because US keys were pointed at the EU endpoint.
LANGFUSE_HOST = (
    os.getenv("LANGFUSE_HOST")
    or os.getenv("LANGFUSE_BASE_URL")
    or "https://cloud.langfuse.com"
)
RUN_HISTORY_LOG = DATA_DIR / "run_history.jsonl"

# Human-in-the-loop approval. When AUTO_APPROVE is true (the default), the daily
# cycle runs unattended and the approval node is a pass-through — scheduled/CI
# runs are unaffected. Set AUTO_APPROVE=false to pause the run after risk review
# and prompt the operator in-process to approve/reject/edit trades before
# execution.
AUTO_APPROVE = os.getenv("AUTO_APPROVE", "true").lower() in {"1", "true", "yes"}

# Run the bull/bear/risk debate before the portfolio manager decides. Set false to
# ablate the debate (the PM decides directly) — the toggle that lets a fund variant
# measure debate vs no-debate (roadmap V1-1).
ENABLE_DEBATE = os.getenv("ENABLE_DEBATE", "true").lower() in {"1", "true", "yes"}

# Trades only execute during regular US market hours (9:30–16:00 America/New_York).
# The rest of the cycle (research, decision, journal) still runs outside hours; only
# execution is skipped. Set true to override for testing/backfill.
EXECUTE_OUTSIDE_MARKET_HOURS = os.getenv(
    "EXECUTE_OUTSIDE_MARKET_HOURS", "false"
).lower() in {"1", "true", "yes"}

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

WATCHLIST_PATH = CONFIG_DIR / "watchlist.yaml"
SECTORS_PATH = CONFIG_DIR / "sectors.yaml"

# Sector assigned to symbols absent from config/sectors.yaml (ETFs, ^VIX, or any
# ticker not yet classified).
DEFAULT_SECTOR = "Unknown"


class ConfigError(Exception):
    """Raised when configuration is missing or invalid."""


def _load_watchlist() -> list[str]:
    """Load and normalize the watchlist from ``config/watchlist.yaml``."""
    if not WATCHLIST_PATH.exists():
        raise ConfigError(f"Watchlist file not found: {WATCHLIST_PATH}")
    try:
        data = yaml.safe_load(WATCHLIST_PATH.read_text()) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"Watchlist file is not valid YAML ({WATCHLIST_PATH}): {exc}") from exc

    symbols = data.get("symbols") if isinstance(data, dict) else None
    if not isinstance(symbols, list) or not symbols:
        raise ConfigError(
            f"Watchlist file must define a non-empty 'symbols' list ({WATCHLIST_PATH})"
        )
    # De-dupe while preserving order, uppercase, drop blanks.
    seen: set[str] = set()
    normalized: list[str] = []
    for raw in symbols:
        symbol = str(raw).strip().upper()
        if symbol and symbol not in seen:
            seen.add(symbol)
            normalized.append(symbol)
    return normalized


WATCHLIST = _load_watchlist()


def _load_sectors() -> dict[str, str]:
    """Load the symbol→sector map from ``config/sectors.yaml``.

    Optional file: a missing or empty map simply means every symbol resolves to
    ``DEFAULT_SECTOR``. Malformed YAML is a hard error so it fails loudly.
    """
    if not SECTORS_PATH.exists():
        return {}
    try:
        data = yaml.safe_load(SECTORS_PATH.read_text()) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"Sectors file is not valid YAML ({SECTORS_PATH}): {exc}") from exc

    mapping = data.get("sectors") if isinstance(data, dict) else None
    if mapping is None:
        return {}
    if not isinstance(mapping, dict):
        raise ConfigError(f"Sectors file must define a 'sectors' mapping ({SECTORS_PATH})")
    return {str(symbol).strip().upper(): str(sector).strip() for symbol, sector in mapping.items()}


SECTORS = _load_sectors()


def sector_for(symbol: str) -> str:
    """Return the configured sector for ``symbol``, or ``DEFAULT_SECTOR``."""
    return SECTORS.get(str(symbol).strip().upper(), DEFAULT_SECTOR)


def validate_config() -> None:
    """Validate configuration at startup, raising ConfigError listing all problems.

    Call this from process entrypoints so a misconfigured run fails loudly and
    immediately instead of deep inside the daily cycle.
    """
    errors: list[str] = []

    def check_fraction(name: str, value: float) -> None:
        if not 0.0 <= value <= 1.0:
            errors.append(f"{name} must be between 0 and 1, got {value}")

    check_fraction("MAX_POSITION_SIZE", MAX_POSITION_SIZE)
    check_fraction("MIN_TRADE_CONFIDENCE", MIN_TRADE_CONFIDENCE)
    check_fraction("MAX_DAILY_TURNOVER", MAX_DAILY_TURNOVER)
    check_fraction("REBALANCE_TURNOVER", REBALANCE_TURNOVER)
    check_fraction("TARGET_CASH_PCT", TARGET_CASH_PCT)
    check_fraction("REBALANCE_MIN_DEPLOY_PCT", REBALANCE_MIN_DEPLOY_PCT)
    check_fraction("MAX_SECTOR_CONCENTRATION", MAX_SECTOR_CONCENTRATION)

    if STOP_LOSS_PCT <= 0:
        errors.append(f"STOP_LOSS_PCT must be positive, got {STOP_LOSS_PCT}")
    if TAKE_PROFIT_PCT <= 0:
        errors.append(f"TAKE_PROFIT_PCT must be positive, got {TAKE_PROFIT_PCT}")

    if INITIAL_CAPITAL <= 0:
        errors.append(f"INITIAL_CAPITAL must be positive, got {INITIAL_CAPITAL}")

    for name, provider in [
        ("LLM_STRONG_PROVIDER", LLM_STRONG_PROVIDER),
        ("LLM_CHEAP_PROVIDER", LLM_CHEAP_PROVIDER),
    ]:
        if provider not in SUPPORTED_LLM_PROVIDERS:
            errors.append(
                f"{name} '{provider}' is not supported "
                f"(supported: {sorted(SUPPORTED_LLM_PROVIDERS)})"
            )
    # Fallback is optional, but if a provider or model is set, both must be set and valid.
    if LLM_FALLBACK_PROVIDER or LLM_FALLBACK_MODEL:
        if not (LLM_FALLBACK_PROVIDER and LLM_FALLBACK_MODEL):
            errors.append("LLM_FALLBACK_PROVIDER and LLM_FALLBACK_MODEL must be set together")
        elif LLM_FALLBACK_PROVIDER not in SUPPORTED_LLM_PROVIDERS:
            errors.append(
                f"LLM_FALLBACK_PROVIDER '{LLM_FALLBACK_PROVIDER}' is not supported "
                f"(supported: {sorted(SUPPORTED_LLM_PROVIDERS)})"
            )
    for provider, model in CALIBRATION_SHADOW_ROUTES:
        if provider not in SUPPORTED_LLM_PROVIDERS:
            errors.append(
                f"CALIBRATION_SHADOW_ROUTES provider '{provider}' is not supported "
                f"(supported: {sorted(SUPPORTED_LLM_PROVIDERS)}; add it to LLM_COMPAT_PROVIDERS)"
            )
        if (provider, model) == (LLM_STRONG_PROVIDER, LLM_STRONG_MODEL):
            errors.append(
                f"CALIBRATION_SHADOW_ROUTES includes the strong tier itself ({provider}:{model}); "
                "the fund's own calls are already recorded"
            )
    for name, base_url in LLM_COMPAT_PROVIDERS.items():
        if not base_url.startswith(("http://", "https://")):
            errors.append(f"LLM_COMPAT_PROVIDERS base_url for '{name}' must be an http(s) URL")
    if not LLM_STRONG_MODEL.strip():
        errors.append("LLM_STRONG_MODEL must not be empty")
    if not LLM_CHEAP_MODEL.strip():
        errors.append("LLM_CHEAP_MODEL must not be empty")
    if not 0.0 <= LLM_TEMPERATURE <= 2.0:
        errors.append(f"LLM_TEMPERATURE must be between 0 and 2, got {LLM_TEMPERATURE}")
    if LLM_MAX_RETRIES < 0:
        errors.append(f"LLM_MAX_RETRIES must be >= 0, got {LLM_MAX_RETRIES}")

    if not QDRANT_COLLECTION.strip():
        errors.append("QDRANT_COLLECTION must not be empty")

    if not BENCHMARK_SYMBOLS:
        errors.append("BENCHMARK_SYMBOLS must not be empty")

    if not WATCHLIST:
        errors.append("Watchlist must not be empty")

    if errors:
        raise ConfigError(
            "Invalid configuration:\n  - " + "\n  - ".join(errors)
        )
