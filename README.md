<p align="center">
  <img src="public/og-cover.png" alt="Glasshouse Fund — the AI fund that shows its work" width="680">
</p>

<h1 align="center">Glasshouse&nbsp;Fund</h1>

<p align="center"><b>The AI fund that shows its work.</b></p>

<p align="center">
An autonomous AI manages a simulated <b>$1M</b> book — and publishes every decision, the
bull/bear/risk debate behind it, the evidence it cited, and how its predictions actually turn out.
</p>

<p align="center">
  <a href="https://glasshousefund.com"><b>Live site</b></a> ·
  <a href="https://glasshousefund.com/dashboard.html">Dashboard</a> ·
  <a href="https://glasshousefund.com/decisions.html">Decision journal</a> ·
  <a href="https://x.com/GlassHouseFund">@GlassHouseFund</a>
</p>

<p align="center"><sub>Paper trading — simulated capital, not investment advice.</sub></p>

---

An LLM-agent portfolio system with a hardened gateway, a deterministic risk engine, evals gating CI, crash-safe orchestration, chunked RAG over SEC filings, and a read-only MCP server you can point Claude at.

The interesting part is not the trading. It is what is built around an unreliable component — a language model — to make it produce an auditable record: a gateway that validates and retries, guardrails the model cannot argue past, a grounding check that blocks unsupported claims, and a scoreboard that grades its own predictions in public whether they were right or not.

**As of 2026-12-24, after six months:** 959 scored predictions, a **54.3%** hit rate against **54.2%** for the constant call ("always say underperform" for the whole window), and a **Brier score of 0.2542**, where a coin flip scores 0.25. Every confidence bucket is overconfident; the 70–80% bucket hit 59.0% on 173 calls. The aggregate hides a story the [prediction accuracy](https://glasshousefund.com/predictions.html) page publishes per model: the fund swapped models on 2026-08-08, and at N=483 the newer model looked clearly worse (46.4%, Brier 0.2815 on 239 calls). At N=959 it does not (gpt-5.6-terra 53.8%, Brier 0.2536 on 715; gpt-4.1-mini 55.7%, 0.2550 on 237): its first six weeks were its worst, and the same model with the same prompt went from a 39.8% hit in the 60–70% bucket to 60.5% in the next 195 calls. Over its own window the newer model sits a point above the constant call and the older one three points below it; only one month has shown a gap larger than noise. Those reversals are the subject of the first [write-up](https://glasshousefund.com/articles/i-scored-959-llm-stock-predictions.html). The result is published whether or not it flatters the model; that is the point of the project.

## Features

### The decision loop

- **Analyst Debate**: Bull, bear, and risk analyst agents each argue a structured thesis, with the bear getting a rebuttal turn against the bull. The portfolio manager synthesizes them and must explicitly respond to the bear case. The full transcript is journaled and published.
- **Tool-Calling Research**: A research agent uses five typed tools (price, history, news, memory, portfolio) to investigate targeted follow-up questions before the decision. Invalid arguments return a structured error the model corrects rather than crashing the run; the ordered tool-call trace is journaled.
- **Deterministic risk engine**: Position sizing, daily turnover, sector concentration, a confidence floor, and stop-loss/take-profit exits are enforced in code, outside the model. Rebalance trades re-enter the same checks — there is no bypass.
- **Simulated trading**: A paper engine with full position tracking, marked against real prices. No broker, no real money, by design.

### Checking its own work

- **Prediction calibration**: Every run records a directional "beat/lag SPY" call for *every* researched name — holdings and watchlist alike, whether or not the fund trades it — at 5- and 30-day horizons, so the sample covers the model's full confidence distribution rather than only high-conviction names that became trades. Non-overlapping windows per (symbol, horizon) keep samples independent. Scored automatically into a Brier score and a calibration curve.
- **Multi-model live calibration**: Every cycle, the portfolio manager's *exact* prompt (same snapshot, same market context, same debate transcript) is also sent to each comparison model in `CALIBRATION_SHADOW_ROUTES`, and only its market calls are kept, as shadow predictions in `data/predictions_shadow/<provider>__<model>.jsonl`. They are scored by the same scorer against the same prices, never trade or tweet, and never enter the fund's own calibration page. This replaces the sequential comparison (gpt-4.1-mini in July vs gpt-5.6-terra in August–September), which was confounded by the market regime changing between the two windows: the question "whose stated confidence is honest?" is answered on the same questions on the same day. Groq is wired as an OpenAI-compatible provider; any other such host is one `LLM_COMPAT_PROVIDERS` entry away.
- **Grounding check**: Daily decisions and weekly letters are both checked against the facts they were given before anything publishes. Its limits are documented too — it verifies a number *came from* the fact base, not that the fact was *labelled* correctly.
- **Evals in CI**: A golden decision set, an ablation harness scoring the full system against no-memory and no-debate variants, plus chunking and grounding evals. Temperature 0, no network, run on every pull request.
- **Baselines**: Compared against buy-and-hold SPY, 100% QQQ, and the mean of 500 random equal-weight portfolios drawn from its own watchlist.
- **Run health watchdog**: An independent scheduled check that the fund actually ran, in both daily slots, and succeeded on each trading day. A run cancelled before its first step writes no row anywhere, so only an outside observer can notice the gap.

### What it publishes

- **Prerendered decision pages**: Every trading day gets a static, indexable page at `/decisions/YYYY-MM-DD.html` — trades, the full debate, cash thesis and market calls as real HTML rather than a client-side fetch. Plus per-ticker hub pages and a generated `sitemap.xml`.
- **Weekly investor letters**: An AI-written weekly letter (performance vs benchmark, winners and losers, portfolio changes, outlook) built from deterministically computed facts, gated by the grounding check, published at a dated permalink under `/letters/`.
- **Public dashboard**: Portfolio, run status, prediction accuracy and decision journal, with last-updated metadata.
- **Tweets**: Three kinds of daily post, all calibration-honest — no stated confidence ever appears without the fund's scored hit rate for that confidence band (see [Daily X posts](#daily-x-posts)).
- **MCP server**: A read-only [MCP](https://modelcontextprotocol.io) server (`mcp_server/`) exposes the fund to Claude Desktop/Code — holdings, performance history, trades, decision journal, debate transcripts and memory search — so you can ask "why did the fund sell NVDA in June?" against real data.

### Memory

- **Weekly reflection**: A weekly graph reads the week's resolved predictions and trades and synthesizes `risk_lesson` / `mistake` memories, each grounded in the prediction and trade ids it came from, so lessons resurface in the next daily run.
- **Chunked RAG over SEC filings**: Metadata-filtered vector search in Qdrant, retrieved per run in four typed groups (symbol theses, risk lessons, recent trades, macro context).

## Setup

1. Clone the repository
2. Install the package and its dependencies (this is what CI does, and it puts
   `src/` on the path so the scripts resolve):
   ```bash
   pip install -e .
   ```
3. Copy `.env.example` to `.env` and fill in your API keys:
   ```bash
   cp .env.example .env
   ```
4. Run the daily portfolio update:
   ```bash
   python scripts/daily_run.py
   ```

The run exits non-zero if the cycle records an error, so it can be scheduled without
a failure silently reporting success.

## Local Commands

Common local workflows are available through `make`:

```bash
make test
make eval
make baselines
make eval-ablate
make run
make dashboard PORT=8001
make ingest-memory
make status
```

The daily cycle runs as a LangGraph workflow (`src/workflows/daily_graph.py`); `make run` and the scheduled GitHub Action both invoke it via `scripts/daily_run.py`.

### Decision Evals

`make eval` runs the portfolio manager against golden scenarios in `evals/` (bull
market, crash, high cash, overconcentration, missing data, stale memory) and scores
each decision with deterministic scorers (schema validity, risk compliance, citation
validity) plus an optional LLM-as-judge grounding check. Results are persisted to
`data/eval_results.jsonl` with the model and prompt version. A GitHub Action
(`.github/workflows/evals.yml`) runs the evals at temperature 0 on pull requests that
touch prompts, schemas, or the agent — so a change that breaks the prompt fails CI.
Running live needs `OPENAI_API_KEY`; the scorers and runner are fully unit-tested
without one.

### Does the machinery actually help? (baselines + ablations)

The obvious question about any AI fund is "does the AI part do anything?" Two
harnesses answer it, both surfaced on the dashboard:

- **`make baselines`** — scores the live fund against buy-and-hold **SPY**,
  buy-and-hold **QQQ**, and a **random-from-watchlist** portfolio (the mean of 500
  random equal-weight draws — the "beat a monkey?" test). Pure price math, no LLM;
  runs on every daily cycle and writes `public/baseline_comparison.json`
  (`src/experiments/baselines.py`, `comparison.py`).
- **`make eval-ablate`** — the deeper question: does the *machinery* improve the
  decision? It runs the same scenarios through the same decision code three ways —
  **full** (memory + debate), **no-memory**, and **no-debate** — holding the model,
  prompt, and temperature constant, then grades every decision with a single fixed
  judge so the score reflects the ablated component, not the grader. Reports a
  quality-vs-full delta table and writes `public/ablation_comparison.json`
  (`scripts/compare_ablations.py`, `src/experiments/ablations.py`,
  `evals/ablation_scenarios.py`). A negative delta means removing that piece lowered
  decision quality — i.e. it earns its keep.

  Honest scope: this measures *reasoning quality on an eval set*, not live P&L, and
  the *tools* ablation isn't measurable this way (the eval scenarios carry research
  as a fixed input) — that needs the live pipeline / a replay harness. Needs
  `OPENAI_API_KEY`; the wiring and aggregation are unit-tested without one.

## Project Structure

```
src/
  workflows/       - The LangGraph daily cycle and the weekly reflection graph
  agents/          - Portfolio manager, analysts, risk manager, rebalancer,
                     research agent, investor letter, tweet writer
  llm/             - The gateway: tiered routing, structured-output validation,
                     repair retry, backoff, tool-calling loop, cost logging
  research/        - Deterministic market-context assembly (prices, returns, news)
  memory/          - Qdrant vector store, extractors, grouped retrieval
  scoring/         - Grounding check and prediction scorer
  simulator/       - Portfolio engine and performance tracking
  storage/         - Append-only stores: decisions/predictions/letters (JSONL),
                     trades and history (CSV), portfolio state (JSON),
                     run progress (SQLite)
  reporting/       - Markdown reports, public JSON exports, prerendered decision,
                     symbol and letter pages, sitemap
  data_sources/    - Market data, news and benchmark fetchers
  experiments/     - Ablations and baseline comparisons
  observability/   - Tracing and run status
  social/          - X publishing
  models/          - Dataclasses (portfolio, trade, prediction, run state)
  utils/           - Logging, market hours, date helpers
mcp_server/        - Read-only MCP server exposing the fund
evals/             - Golden decision set and ablation scenarios
prompts/           - Versioned prompt templates
config/            - Watchlist and sector maps
scripts/           - CLI entry points (daily run, health check, backfill, evals)
tests/             - Unit tests
docs/              - Roadmaps, incident log, article notes
public/            - The published site: dashboard, decisions, letters, symbols,
                     predictions and static exports
```

## Configuration

All configuration is managed via environment variables. See `.env.example` for required keys.

**Comparison models.** `CALIBRATION_SHADOW_ROUTES=groq:llama-3.3-70b-versatile,openai:gpt-5.6-luna` turns on the multi-model calibration shadows (off when empty). Each `provider:model` route needs a registered provider: `openai`, or any OpenAI-compatible host listed in `LLM_COMPAT_PROVIDERS` as `name=base_url` (default: `groq=https://api.groq.com/openai/v1`) with its key in `<NAME>_API_KEY`. A provider whose key is missing is simply not registered, and a route that fails is reported as a run warning without touching the others. In production both are repository settings — the `CALIBRATION_SHADOW_ROUTES` variable and the `GROQ_API_KEY` secret — so no commit is needed to switch models. Probe a new route for API quirks first: `python scripts/probe_model_compat.py --models groq:llama-3.3-70b-versatile`.

## Automation

GitHub Actions runs the portfolio cycle twice each weekday (`.github/workflows/daily-run.yml`), serving two slots: the **morning** run at 14:40 UTC (which posts the receipts tweet) and the **afternoon** run at 17:50 UTC (the scored-call spotlight). A market-hours guard (`scripts/market_hours_guard.py`) aborts any run that lands outside the NYSE session: weekends, full-day closures, and anything past the bell (4:00pm America/New_York; 1:00pm on early-close days). The calendar for 2026–2027 lives in `src/utils/market_hours.py` (stdlib-only, since the guard runs before `pip install`) and must be extended each January; the guard prints why it skipped. The same check gates execution inside the cycle unless `EXECUTE_OUTSIDE_MARKET_HOURS` is set, so a manual dispatch (which skips the guard) still cannot fill on a closed market. Until 2026-11-27 it knew no holidays, and on Thanksgiving 2026 a late run sold on the previous day's close (`docs/incidents.md`). GitHub's scheduler fires this repo's crons late — 59–101 minutes through July 2026, a median of ~105 minutes from late August, and a median of **~8.5 hours** (max ~12) in November 2026.

So each slot's cron fires **every two hours from ~10 hours before the slot** (`40 4,6,8,10,12 * * 1-5` for 14:40; `50 7,9,11,13,15 * * 1-5` for 17:50), and every fire sleeps until the slot (`scripts/wait_for_slot.py`, stdlib only, wait capped at 5 h). A fire more than 5 h early starts at once, lands before the open and is skipped; a fire inside the window waits; a fire after the slot runs at once if the slot is still open. With fires 2 h apart and a 5 h window, **any delay from 0 to 10 hours still serves the slot at its slot time**, and a delay beyond that serves it late but in-hours up to the close. Each slot is a single multi-hour cron *expression*, so all of its fires share one concurrency group (keyed on the expression) and GitHub serializes them: the first fire to reach the slot runs the cycle, and after the wait each later fire fast-forwards its checkout and checks whether the slot is already served (`scripts/slot_already_served.py`) — a `data/run_history.jsonl` row for the slot's market date and slot, or a *claim*. The serving run pushes a claim file (`data/slot_claims/<date>-<slot>.json`, `scripts/claim_slot.py`) **before** its cycle starts, because the run_history row is pushed last: without the claim, a failed final push would leave the slot looking unserved after the trades and the tweet were already out, and the next fire would decide the day again. If the claim itself cannot be pushed the job fails before anything irreversible. A few cancelled backup fires per slot per day are normal. Manual workflow dispatches never wait, never check, claim nothing, and always run.

The run is also *told* which slot it serves: `RUN_SLOT` (derived from the cron that fired; `manual` on a workflow dispatch) reaches the cycle, is written to the `run_history` row as `slot` alongside the fire time and scheduler delay, and decides receipts vs spotlight — so a morning run the scheduler lands at 19:00 UTC is still the morning run, and a manual run is neither slot. The start-hour heuristic (`RECEIPTS_MORNING_CUTOFF_HOUR_UTC`) is only the fallback for rows older than the field and for manual runs. When the guard skips a scheduled run it says so in the Actions summary with the slot, fire time and delay: a `::notice::` for an early backup fire (those land before the open by design), a `::warning::` when it was the cron's last fire of the day and the slot is lost.

The two slots have separate concurrency groups. They previously shared one, and on 2026-08-06 a late morning run was still queued when the afternoon run arrived and evicted it — the fund lost a whole trading day.

The final `Deploy to GitHub Pages` step is attempted twice: the Actions artifacts API sometimes has not yet listed the just-uploaded `github-pages` artifact when `actions/deploy-pages` asks for it (three runs in November–December 2026 went red that way with the cycle already committed and pushed), so a failed first attempt pauses 30 seconds and deploys again, and only a second failure fails the job.

**Run health check** (`.github/workflows/run-health.yml`) — a separate watchdog at 22:15 UTC on weekdays that verifies the fund actually ran, in **both** slots, and succeeded that trading day, and fails (emailing the owner) if not. It is deliberately independent of the daily run: a run cancelled before its first step writes no `run_history` row, so the pipeline cannot detect its own absence — and in September 2026 the afternoon slot was lost on 21 of 23 days while a check that only asked "did it run?" passed every one. It stays quiet on weekends, on the market holidays listed in `scripts/check_run_health.py` (a dependency-free copy of the list in `src/utils/market_hours.py`, kept in step by a test), and when a failed run was recovered by the day's second slot. It also pages when any of the day's tweets (daily, receipts, spotlight) *errored* at the X API — from 2026-11-16 to 2026-12-04 every tweet failed with `402 Payment Required` for thirteen runs while every job stayed green, because the check only asked whether the fund ran; a tweet that was skipped, dry-run or blocked by the grounding gate is a decision, not a failure, and stays quiet. It reads each row's `slot` field to tell the two apart (`manual` runs count as neither), falling back to the start hour for older rows, and its message points at `data/slot_claims/` when a slot was claimed but its row never landed. Run it by hand for any date:


```bash
python scripts/check_run_health.py --date 2026-08-06
```

### Qdrant Memory Store

The memory layer uses Qdrant for vector search over prior reports. By default, local development uses:

```bash
QDRANT_URL=http://localhost:6333
```

To run Qdrant locally:

```bash
docker run -p 6333:6333 qdrant/qdrant
```

Then ingest existing reports:

```bash
python -m src.memory.ingest
```

For Qdrant Cloud, set both values in `.env`:

```bash
QDRANT_URL=https://your-cluster-url
QDRANT_API_KEY=your-qdrant-cloud-api-key
```

If Qdrant or embeddings are unavailable, the daily cycle logs the failure, records
`memory_status="unavailable"` and `memory_error` in the decision journal, and
continues without memory context.

#### SEC filing ingestion (chunked)

The weekly SEC ingestion (`scripts/ingest_sec_filings.py`) pulls three source types
from EDGAR into the same memory schema:

- **10-K** — Items 1, 1A, 7, 7A (`10k:…` ids).
- **10-Q** — Part I MD&A and market-risk items (`10q:…` ids).
- **8-K earnings** — the EX-99 earnings-release exhibit of the latest Item 2.02 8-K
  (`earnings_event:…` ids).

`--forms 10-K,10-Q,8-K` selects which to ingest. Each source splits into overlapping
~1k-char chunks (`src/memory/chunking.py`) rather than storing one oversized vector —
so retrieval surfaces the specific passage that answers a query. Each chunk is its
own record with a deterministic id and rich payload metadata (ticker, form, item,
filing date, and **sector** from `config/sectors.yaml`). All source ids are citable,
so the decision journal can attribute a view to a specific filing or earnings release.
Retrieval pushes symbol/type/sector constraints into Qdrant as payload filters
(`build_qdrant_filter`) instead of over-fetching and filtering in Python.

`make chunking-eval` quantifies the payoff offline (in-memory Qdrant + a
deterministic hashing embedder, no API key): over 20 scenarios where the answer is a
passage buried in a section of boilerplate, chunking lifts hit@1 from 0.15 → 1.00 and
MRR from 0.26 → 1.00 versus storing whole sections. The before/after is committed at
`tests/fixtures/memory_evals/chunking_baseline.json`.

### Run Observability

Each daily cycle generates a `run_id` and records it in the decision journal,
executed trades, prediction records created from trades, generated reports, and
public exports. The latest run status is exported to:

```bash
public/run_status.json
```

The public dashboard displays the latest run status, completion time, memory
retrieval status, number of trades executed, warning count, and per-run LLM
cost. Every run's final status is also appended to a durable history
(`data/run_history.jsonl`, exported to `public/run_history.json`) so run history
survives across runs rather than only showing the latest.

Per-run LLM cost/latency is aggregated from the gateway's call log (each call is
tagged with its `run_id`) and included in `run_status.json` under `llm`.

The graph also **routes conditionally**: an empty decision or an all-rejected risk
review skips the execution nodes and goes straight to journaling, and each branch
(empty decision, no approved trades, memory unavailable, execution failure) is
recorded under `run_status.diagnostics`.

### Crash Recovery (Resume)

The daily graph's live state (engine, market/news clients, stores) isn't
serializable, so instead of LangGraph's native checkpointer the run's *progress* is
persisted to a SQLite store (`src/storage/run_progress_store.py`) — which phases have
completed, per `run_id`. If a process dies mid-run, `python scripts/daily_run.py
--resume` re-enters the most recent unfinished run **reusing its `run_id`**. The P0-3
idempotent stores (trades/decisions/predictions keyed by `run_id`) make re-execution
duplicate-free, and the one non-idempotent external side effect — publishing a tweet
— is skipped on resume if it already went out.

### LLM Tracing (optional)

Set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` to trace each run to
[Langfuse](https://langfuse.com): one trace per run, with a span per graph node
and a generation (model, tokens, cost) per LLM call. Without the keys, tracing is
a silent no-op and never affects a run.

### Analyst Debate

The decision step runs a mini investment committee with **information asymmetry** —
each analyst argues from a *different slice* of the context so their views can
genuinely diverge instead of clustering: `BullAnalyst` sees momentum + news,
`BearAnalyst` sees downside signals + cautionary memory, `RiskAnalyst` sees computed
exposures (position + sector concentration, cash). The bear then gets a **rebuttal
turn** against the bull (a real second turn, not three parallel monologues), and a
**conviction-spread** metric (max−min across analysts) records how much they actually
disagreed. The portfolio manager (strong tier) synthesizes it all and must fill a
`bear_case_response` addressing each major bear point. The transcript, rebuttal, and
spread are journaled and rendered on the decisions dashboard. Set `ENABLE_DEBATE=false`
to ablate the committee (the PM decides directly). See `src/agents/analysts.py` and
`src/agents/debate.py`.

### Tool-Calling Research

After the deterministic `MarketContextBuilder` assembles the base context, a
tool-calling research agent (`src/agents/research_agent.py`) does targeted
follow-up. It has five typed tools (`get_price`, `get_history`, `search_news`,
`retrieve_memory`, `get_portfolio`) exposed through a registry (`src/llm/tools.py`)
that validates the model's arguments — invalid args return a structured error the
model corrects rather than crashing the run. The gateway's `complete_with_tools`
loop executes the tools and feeds results back until the agent writes a brief
(capped at `max_rounds`). The brief is merged into the decision context; the brief
and its ordered tool-call trace are stored on the decision journal and rendered on
the decisions dashboard. Runs on the cheap tier.

### Model Routing & Fallback

Every LLM call is routed by **tier** through a provider abstraction
(`src/llm/providers/`, `src/llm/routing.py`): the **strong** tier serves final
decisions and PM synthesis; the **cheap** tier serves analysts, summaries, and
tweets; and a separate **judge** tier serves the graders — the grounding gate and
the decision-quality rubric. Each tier resolves to a `(provider, model)` route. The strong tier
defaults to `gpt-5.6-terra` and the cheap tier to `gpt-5.6-luna` — a *measured* choice:
`make eval-compare` runs the decision evals under each candidate model and reports a
quality-vs-cost table. It found the flagships (`gpt-4o`, `gpt-4.1`) cost ~11× more for
no reliable quality gain, and later that both `gpt-5.6` variants beat the incumbent
`gpt-4.1-mini` (4.21 and 4.17 vs 3.71 out of 5), with `luna` costing *less* per token
(see [docs/model-selection.md](docs/model-selection.md)).
The judge tier is pinned to `gpt-4.1-mini` (`LLM_JUDGE_MODEL`) and is deliberately
slow to change: a grader that follows the model under test measures nothing, since
upgrading the model silently upgrades its own examiner. Override any tier via
`LLM_STRONG_MODEL` / `LLM_CHEAP_MODEL` / `LLM_JUDGE_MODEL`, and run
`make probe-models` before a swap to surface the new model's API quirks. If
`LLM_FALLBACK_PROVIDER` / `LLM_FALLBACK_MODEL` are set, a call that exhausts retries
on its primary route falls back to that route before failing; the cost log records
the serving `provider` and whether it `fell_back`. Only OpenAI ships today — the
interface is provider-agnostic so others slot in.

### Grounding Check

Before a decision is journaled and tweeted, an LLM-as-judge grounding check
(`src/scoring/grounding.py`) verifies its factual claims (prices, returns, news,
memory references) against the context the manager actually had. Findings are
stored on the decision journal entry under `grounding`, and a flagged decision
**blocks tweeting** (`tweet_publish.status = "blocked_grounding"`) so the fund never
posts unsupported claims. If the judge is unavailable the check degrades to
`unavailable` (non-blocking) rather than failing the run. The judge shares its
schema with the offline eval harness (`evals/grounding.py`).

### Daily X posts

The fund posts to X from the daily run (`POST_TWEET=true`; unset, every publish is a
dry run that is logged to `data/social_posts.jsonl` but never sent). `.env` is read
from the checkout's own root only, never from a directory above it, so a git worktree
without one has no keys and posting off; and `tests/conftest.py` pins `POST_TWEET=false`
and refuses any request to an X host, so `pytest` cannot post from any checkout.
Three kinds of post, each a different shape so no two tweets in a day say the same
thing twice:

- **The daily tweet** (both runs) — written by the tweet-writer agent
  (`src/agents/tweet_generator.py`, `prompts/tweet_writer.txt`). It leads with the
  day's trade and its thesis; failing that, a *beat* call that clears 60% conviction
  (the fund says "lag" four times in five, so the beat call is the rarer read); then a
  lag call; then the market read on a quiet day. The prompt forbids restating the
  5-day/30-day return as the reason for a call — the thesis the PM wrote is usually
  just that — and asks for what the fund is watching instead.
- **The receipts tweet** (morning run, when predictions resolved) — the scorecard for
  the calls that just settled, with the running record (`src/agents/receipts_tweet.py`).
- **The spotlight** (afternoon run) — the most instructive call the fund has *scored*
  in the last `SPOTLIGHT_SCORED_WINDOW_DAYS` (7): what it said, at what confidence,
  what happened, and the hit rate of calls at that confidence; falling back to a
  position's P&L-since-entry note when nothing has resolved lately
  (`src/agents/spotlight_tweet.py`). Until 2026-12-20 the spotlight was a second
  forward call in the same shape as the daily tweet's usual lead; the module docstring
  records why it changed.

**Calibration rule.** The fund's stated confidences average ~74% while its scored
record is ~55% right, so a tweet that quotes a confidence must quote the record next
to it: `72% (our 70%+ calls have hit 62% so far, 120/192)`. The record is computed
once, from `data/predictions.jsonl`, in `src/social/track_record.py` (bands: sub-60%,
60–69%, 70%+; a band under 30 scored calls falls back to the overall record), and
reaches the spotlight and receipts templates directly and the tweet writer through
its context, with a prompt rule that a confidence without its record is not allowed.
Percentages in tweets are rounded to one decimal. One `$cashtag` per tweet
(`_apply_cashtag`); the X API rejects more.

### Human-in-the-Loop Approval

By default (`AUTO_APPROVE=true`) the daily cycle runs unattended. Set
`AUTO_APPROVE=false` to insert a human approval gate after risk review and before
execution: the run prints the pending trades and prompts you in the terminal to
approve all, reject all, or edit down to a chosen subset. The decision is recorded
in `run_status.human_review`. (This gate is in-process; the run must stay open for
approval. Durable cross-process approval is a planned follow-up.)

### Weekly Reflection

A separate weekly graph (`src/workflows/weekly_reflection_graph.py`, run via
`make reflect` or the `Weekly Reflection` GitHub Action) gathers the past week's
*resolved* predictions and executed trades, asks the model to distill concrete
`risk_lesson` / `mistake` memories — each carrying the source prediction/trade ids
it was grounded in — and ingests them. Memory ids are deterministic per
`(week, index)`, so re-running a week upserts the same points instead of
duplicating. Because the lessons are `risk_lesson` / `mistake` memories, they
surface in the next daily run's `risk_lessons` retrieval group.

### Risk Engine V2

Beyond per-position sizing and daily turnover, the deterministic risk layer adds:

- **Sector-concentration limits** — the `RiskManagerAgent` caps BUYs so no single
  GICS sector (`config/sectors.yaml`) exceeds `MAX_SECTOR_CONCENTRATION` (default
  40%) of the portfolio; a breaching BUY is trimmed or rejected. Applies wherever
  risk review runs, including rebalance deployment.
- **Stop-loss / take-profit exits** — before risk review, `generate_risk_events`
  scans marked-to-market positions and emits **system** SELLs for any position down
  more than `STOP_LOSS_PCT` (15%) or up more than `TAKE_PROFIT_PCT` (40%) from cost
  basis. These take precedence over any LLM trade for the same symbol, flow through
  the same guardrails and execution path, and are journaled as first-class risk
  events (`risk_events`, `origin="system"`).

### Weekly Investor Letter

`make letter` (or the `Weekly Investor Letter` GitHub Action) computes the week's
facts deterministically — portfolio return vs SPY, winners/losers, and the week's
trades — then has the model (via the gateway) write a letter grounded in *exactly*
those facts. The shared grounding check (`check_grounding`) runs **before publish**:
a flagged letter is blocked and nothing is written. A grounded letter is recorded
(idempotent per week via `InvestorLetterStore`) and exported to
`public/investor_letter.{json,md}`. Set `POST_INVESTOR_LETTER=true` to also post it
as an X thread (off by default).

### MCP Server

A read-only MCP server (`mcp_server/`, `make mcp`) exposes the fund to any MCP
client (Claude Desktop / Claude Code) with tools for holdings, performance history,
trades, decision journal, debate transcripts, and memory search — so you can ask
*"why did the fund sell NVDA in June?"* against the real committed data. No tool can
place a trade or mutate state. Setup and the client config snippet are in
[`mcp_server/README.md`](mcp_server/README.md).

Do not commit `.env` or real API keys.

## Roadmap

**Current plan (V2):** [docs/ROADMAP-V2.md](docs/ROADMAP-V2.md) — after the v1 roadmap
was fully executed, a clean-slate audit reframed the work around *proving the AI
machinery helps* (baselines + ablations), distribution (presentation, launch,
content), and turning the fund into a multi-fund experimentation platform. Task specs
are in [.claude/TODO.md](.claude/TODO.md).

**v1 (all delivered):** [docs/ROADMAP.md](docs/ROADMAP.md) — six phases that built the
machinery:

0. **Harden the foundation** — an LLM gateway with Pydantic-validated structured outputs, retries, configurable models, and idempotent stores.
1. **Orchestration & observability** — promote the LangGraph runner to the default path, add checkpointing, conditional routing, a human-in-the-loop approval gate before execution, and Langfuse tracing with cost tracking.
2. **Evals & calibration** — golden-scenario decision evals in CI, grounding checks before journaling, and Brier-score/calibration dashboards for prediction accuracy.
3. **Multi-agent & tools** — bull/bear/risk analyst debate with recorded transcripts, typed tool calling for research, and cheap-vs-strong model routing.
4. **Knowledge layer** — chunked, metadata-filtered RAG over SEC filings and earnings transcripts, plus a weekly lessons-learned reflection agent.
5. **Surface & reach** — an MCP server exposing the fund, Risk Engine V2 (sector limits, stop-loss/take-profit), and a weekly investor letter.

## License

MIT
