# Incident Log — "Everything That Broke Running an Autonomous AI Fund"

A running log of production incidents and their root causes. Source material for
the ops-retro article (ROADMAP-V2 §5, Article 3) and build-in-public posts. Append
a new entry each time something breaks; keep the *honest* detail (symptom → root
cause → fix → what let it through) — the honesty is the point.

Entry template:
- **Date · one-line title**
- **Symptom** — what was observed
- **Root cause** — the real reason
- **Fix** — what changed (link PR/commit)
- **Detection gap** — why it wasn't caught earlier
- **Article angle** — the lesson worth writing about

---

## 2026-12-21 · pytest in a worktree made a live request to the X API

- **Symptom.** A Claude Code session working in a git worktree
  (`.claude/worktrees/<name>/`) ran the unit suite while building the tweet rework
  (#136). The graph integration test reached the receipts and spotlight publishers
  unstubbed, and the run made a real `POST https://api.twitter.com/2/tweets`. X
  answered 403, so nothing was posted; the session noticed only because the response
  surfaced in the test output.
- **Root cause.** `src/config.py` called a bare `load_dotenv()`, which searches
  *upward* from the file for a `.env`. The worktree has none of its own, so the
  search climbed four directories and loaded the main checkout's — `POST_TWEET=true`
  and the live X keys included. Same mechanism as the 2026-07-06 entry (dotenv
  re-supplying a flag the caller believed absent), reached by a new path: a sibling
  checkout instead of an unset shell variable. Worse, in the main checkout itself
  every local `pytest` had been running with `POST_TWEET=True` and real credentials
  in config; only the tests' own per-call stubs stood between the suite and the API.
- **Fix.** `load_dotenv(PROJECT_ROOT / ".env")` — the checkout's own file or nothing.
  `tests/conftest.py` pins `POST_TWEET=false` and blanks the X credentials before
  `src.config` is imported, and wraps `requests.Session.request` to refuse any X
  host, so an unstubbed publisher fails the test instead of posting.
  `tests/test_env_isolation.py` rebuilds the worktree layout in a subprocess and
  asserts the parent's `.env` does not reach the child.
- **Detection gap.** Nothing distinguished "this process has credentials because it
  should" from "because dotenv found some". The suite is built to pass on a bare
  checkout (CI has no `.env`), so CI never saw the condition; only local runs did,
  and there the stubs happened to hold until #136 added a publisher path they did
  not cover.
- **Article angle.** *Configuration discovery is a trust boundary.* "Search upward
  for config" assumes the only thing above you is your own project; a worktree, a
  monorepo or a vendored checkout breaks that. Pin the path. And a test harness
  should make the dangerous side effect *impossible* (a transport that refuses),
  not merely *unlikely* (a stub in each test that remembers to add one).

---

## 2026-11-16 → 2026-12-04 · Every tweet failed for thirteen runs and nothing paged

- **Symptom.** From the 2026-11-16 afternoon run to the 2026-12-04 run, every post to X
  returned `402 Client Error: Payment Required` (one `403 Forbidden` on 11-24): 13 runs,
  25 tweets — daily, receipts and spotlight alike — none delivered. The account went quiet
  for three weeks in the middle of the launch window. Posting resumed by itself on
  2026-12-16 once the account was back.
- **Root cause.** The X API plan's billing lapsed (402 is X's billing status; the 403 on
  11-24 is consistent with the app being restricted in between). An account-side event,
  not a code change — the publisher's request was the same one that had posted 143 times.
- **Fix.** `scripts/check_run_health.py` now pages when any tweet on a successful run has
  publish status `error`, naming the tweet, the run, the HTTP status and what that status
  usually means (402 billing, 401/403 auth, 429 cap). Skipped, dry-run and
  grounding-blocked tweets are decisions and stay quiet. Verified against the real
  2026-12-03 rows: `TWEETS FAILED ... 4 tweet(s) errored across 2 run(s)`.
- **Detection gap.** The run *did* record it — `tweet_publish.status = "error"` on every
  row and a `Tweet publish status=error: 402 ...` line in `warnings` — and the job stayed
  green because a tweet failure is non-fatal by design (the trade must not depend on the
  tweet). The watchdog asked only "did the fund run, in both slots, and succeed?", so it
  passed all thirteen. Found on 2026-12-20 during a health check, by counting warning
  strings across `run_history.jsonl`. The same shape as the September slot loss: the
  signal was in the data, nothing read it.
- **Article angle.** "Non-fatal" needs an owner. Every time a step is made non-fatal so
  the critical path survives it, that step's failure has to be routed *somewhere* that a
  human reads — otherwise non-fatal becomes invisible, and the fund can trade perfectly
  for three weeks while its only public channel is dead.

## 2026-08-18 → 2026-12-04 · Two NaNs blanked the live trade log for three and a half months

- **Symptom.** `glasshousefund.com/decisions.html` showed "Loading..." forever. Found by
  the owner on 2026-12-04 while checking the site after the X account came back; the
  console said `JSON.parse: Unexpected token 'N', ..."d_price": NaN`.
- **Root cause.** The research agent's `get_history` tool took `float(hist["Close"].iloc[-1])`
  from yfinance, which on 2026-08-18 and 2026-09-23 was `NaN` for AAPL and AMZN (a 30-day
  window whose newest row had no close). `json.dumps` wrote it as the bare token `NaN`,
  which Python's own `json.loads` accepts — so the store re-read and re-wrote the rows
  every run, every Python-side check passed, and the exporter copied the file to
  `public/` byte for byte. Browsers follow the JSON spec and refuse the token. The page
  did `.map(JSON.parse)` over all 188 rows before rendering any, so two bad rows out of
  188 took down the whole page, and the per-day permalinks (rendered in Python) looked
  fine next to it.
- **Fix.** `get_history` now uses the last *real* close (`dropna()`), the decision store
  serializes with non-finite floats mapped to `null` and `allow_nan=False` so a repeat
  fails loudly at write time, the four values in the two rows were nulled in `data/` and
  `public/`, the page parses row by row and skips (and counts) what it cannot read, and
  `tests/test_public_json_is_strict.py` parses every served JSON file with a strict
  decoder — the committed data is the fixture.
- **Detection gap.** Nothing read the site the way a browser does. Every reader of the
  journal in CI, in tests and in the MCP server is Python, and Python is lenient about
  exactly the token that broke it. The watchdog checks that runs happened, not that the
  published pages render. Three and a half months is the cost of having no end-to-end
  check on the one page the project's public claim rests on.
- **Article angle.** The same shape as the fixture-drift bugs: a producer and its tests
  share a tolerance the real consumer does not have. "Valid JSON" meant "Python can read
  it" everywhere in this codebase, and the browser was the only consumer that disagreed.

## 2026-11-11 → 2026-12-04 · The deploy step lost a race with the artifact API, three times

- **Symptom.** Three of the last four red daily runs (2026-11-11 run 43094309678, 2026-11-27
  run 46056723874, 2026-12-04 run 47403597205) failed only at the last step, `Deploy to
  GitHub Pages`. `actions/upload-pages-artifact@v5` had finalized the `github-pages` artifact
  successfully (on 12-04: ID 15879995011 at 19:03:24.14Z); ~370 ms later
  `actions/deploy-pages@v5` logged `Fetching artifact metadata ... Found 0 artifact(s)` and
  `No artifacts named "github-pages" were found`. The cycle, the journal commit and the push
  to `main` had all succeeded, so the fund traded and the audit trail is intact — the only
  loss was site freshness: glasshousefund.com served the 2026-12-03 17:52Z run all of
  2026-12-04.
- **Root cause.** Eventual consistency in the Actions artifacts API. The upload action's
  "finalized" and the deploy action's "list artifacts" are two different endpoints, and the
  list lags the write by at least a few hundred milliseconds some of the time. deploy-pages
  has an `error_count: 10` retry loop, but it only wraps deployment-*status* polling; the
  one-shot metadata fetch before it is not retried, so a sub-second gap fails the job
  outright.
- **Fix.** The deploy step now runs with `continue-on-error: true`; if its outcome is
  `failure` a follow-up step sleeps 30 s and runs the identical `actions/deploy-pages@v5`
  again, without `continue-on-error`, so a second failure still turns the job red. The
  environment URL falls back to the retry's `page_url`. Nothing before the deploy step was
  touched. The three failed jobs were deliberately **not** re-run: the job is one unit and a
  rerun would re-execute the trading cycle.
- **Detection gap.** Caught, not missed — the job went red and the owner saw it. What was
  missing was the distinction: a red *deploy* and a red *cycle* look identical on the
  workflow list, and the first instinct (re-run the failed job) would have been wrong here.
  The red run is also the only signal; nothing watches whether the published site's run
  timestamp matches the latest `run_history` row.
- **Article angle.** *Read the retry loop before trusting it.* The action advertised retries
  and had them, just around a different call than the one that failed; "it retries" is a
  property of a code path, not of an action. And the cheapest resilience for a
  last-step-only failure is to make the step idempotent and run it twice — no new
  infrastructure, no change to what is being published. The subtler lesson is the
  one-unit job: because deploy is welded to the trading cycle, the obvious remediation
  (re-run) is forbidden, so the retry has to live *inside* the job.

## 2026-11-27 · Fix for the November scheduler drift (PR #130)

The incident itself - the delay reaching ~8.5 h, the DST close shift, the morning run
mistaken for the afternoon one, 11-23 lost, the watchdog paging the same sentence for
19 days - is written up in the *2026-11-02 → 2026-11-26* entry (PR #128). This records
only what changed:

- **Redundancy instead of headroom.** Each slot is one cron *expression* that fires every
  two hours from ~10 h before the slot (`40 4,6,8,10,12 * * 1-5` → 14:40, `50 7,9,11,13,15
  * * 1-5` → 17:50). Every fire sleeps to the slot (5 h cap); fires more than 5 h early
  land pre-open and are skipped. For any delay from 0 to 10 h at least two fires reach the
  slot on time. One expression per slot keeps all its fires in the concurrency group keyed
  on `github.event.schedule`, so GitHub serializes them - two fires can never both run
  the cycle.
- **Idempotency, twice.** After the wait and the checkout refresh,
  `scripts/slot_already_served.py` ends a backup fire green if `run_history.jsonl` has a
  row for the slot's market date and slot. Because the row is pushed *last*, the serving
  run first pushes a claim file (`data/slot_claims/<date>-<slot>.json`,
  `scripts/claim_slot.py`) *before* its cycle; the served check honours the claim, so a
  failed final push can no longer lead to a second decision and a duplicate tweet. A
  failed claim push fails the job before anything irreversible.
- **Identity is told, not inferred.** The wait step resolves the slot name, the slot
  instant, the fire time, the delay and whether this was the cron's last fire, as step
  outputs. `RUN_SLOT` reaches the cycle and is written to the `run_history` row;
  `_is_morning_run` and the watchdog's `_slot` prefer it, and a `workflow_dispatch` is
  recorded as `manual` so it never counts as - or consumes - a slot.
- **A skipped run looks different from a run.** The guard prints a `::notice::` when it
  skips an early backup fire (pre-open by design) and a `::warning::` with fire time and
  delay on the cron's *last* fire, when a skip means the slot is lost.
- `tests/test_daily_schedule.py` simulates every delay from 0 to 600 min in 15-min steps
  against both DST seasons; the failed-push scenario has its own test.

## 2026-11-26 · The fund traded on Thanksgiving

Scoped to the holiday-calendar fault; the November scheduler story around it is its own
entry (2026-11-02 → 2026-11-26).

- **Symptom.** The 14:40 UTC slot fired 4h54m late (cron 10:10, 9h24m late), started at
  19:34 UTC = 14:34 ET on Thanksgiving Day with the NYSE closed, passed the market-hours
  guard with "regular market hours", and sold the whole ORCL position (113 shares at
  $103.88). The exchange printed nothing that day: the fill was Wednesday's close,
  which yfinance serves as the latest price because it is. The 17:50 slot fired at
  22:22 UTC and was correctly skipped as after the close.
- **Root cause.** `is_regular_market_hours()` knew weekdays and 09:30–16:00 ET only. Its
  docstring said holidays were ignored because "a holiday just means a no-op run" — true
  of research, false of execution: a holiday is a weekday on which the data source still
  answers, so the guard, the in-cycle gate and the price feed all said yes. The next
  day, 2026-11-27, was a 13:00 ET early close the check did not know either — and the
  14:40 slot fired at 19:26 UTC (14:26 ET, 86 minutes after the early bell), passed the
  guard as "regular market hours" and executed six trades (XOM sell; UNH, CAT, ORCL,
  GLW, AMD buys), every one at that day's official 13:00 close. Same fault, milder
  symptom: the stale print was the same day's close rather than the previous day's.
- **Fix.** (#129) `src/utils/market_hours.py` carries the NYSE calendar for 2026–2027:
  full-day closures (the list `scripts/check_run_health.py` already had; a test keeps
  the two copies equal, since the watchdog must stay dependency-free) and the 13:00
  early closes. `market_status()` returns the reason with the verdict; the guard and the
  execution gate both print it. Tests refuse 19:34 UTC on 11-26 and 18:30 UTC on 11-27
  (the 19:26 UTC run that traded sits inside that window).
- **Detection gap.** Everything checked the clock; nothing checked whether the market had
  opened. The watchdog knows the holiday list and so stayed quiet on a day it expected no
  run — right for "did the fund run?", blind to "did it run when it shouldn't have?".
  Found by reading the trades CSV the next morning.
- **Article angle.** The stale-price trade from the manual-run stub below, on the
  *scheduled* path. A data source that answers is not a market that is open, and "this
  case is a harmless no-op" is a claim about the whole pipeline, not the node you were
  thinking about when you wrote it.

## 2026-11-02 → 2026-11-26 · The delay reached 8.5 hours, the clocks changed, X stopped taking tweets, and the fund traded on Thanksgiving

- **Symptom.** The run-health watchdog went red on **every trading day from 11-03 through
  11-26** — 19 consecutive pages — while `Daily Portfolio Run` showed two green runs on every
  weekday. 18 pages read `HALF A DAY … the morning slot never ran`; the 11-24 check read
  `NO RUN RECORDED for 2026-11-23`. `data/run_history.jsonl` has no row for 11-23, one row
  on 11-02, 11-09, 11-16..11-20, 11-24 and 11-25 (nine half days), and two rows on
  11-03..11-06 and 11-10..11-13 (eight full days). All 26 November runs record receipts as
  `skipped (afternoon run — receipts post on the morning run only)`: **no receipts tweet was
  even attempted in November.** Independently, every tweet since 11-15 — daily, spotlight
  and the weekly state-of-fund tweet — carries `402 Client Error: Payment Required` from
  `api.twitter.com/2/tweets` (one 403 on 11-24); the last post that succeeded was 11-13
  20:32 UTC. And on 11-26, Thanksgiving, a run started 19:34 UTC, the guard printed
  `should_run=true (regular market hours)`, and the fund sold ORCL against Wednesday's
  close.
- **Root cause.** Three unrelated faults, one of them predicted by the entry below.
  1. *Scheduler delay, again.* Fire time minus cron time for the 10:10 / 13:20 UTC crons
     (pairs ordered within the day; the API does not say which cron fired):

     | month | AM median | AM p90 | AM max | PM median | PM p90 | PM max |
     |---|---|---|---|---|---|---|
     | Oct | 400 min | 594 | 723 | 350 min | 537 | 627 |
     | Nov | **519 min** | 627 | 710 | **487 min** | 579 | 694 |

     Against a 270-minute headroom (`wait_for_slot.py` sleeps to 14:40 / 17:50 from a
     10:10 / 13:20 fire), the wait step printed "slot has passed … starting immediately" on
     every November run; both runs start between 17:27 and 23:01 UTC. US daylight time
     ended 11-01, so the close moved from 20:00 to **21:00 UTC** — that extra hour is the
     only reason the fund ran at all: the 14:40-slot run lands in-hours (17:27–20:41) but
     past `RECEIPTS_MORNING_CUTOFF_HOUR_UTC` (17), so `_is_morning_run` calls it the
     afternoon run (spotlight, no receipts), and the 17:50-slot run lands 19:57–23:01,
     after the close on 10 of 18 days, where the guard skips it. On 11-23 the two runs fired
     at 22:00 and 00:54 UTC: both skipped, day lost.
  2. *The watchdog labels slots by UTC hour.* On the eight days both crons ran, both rows
     have `started_at` ≥ 17 UTC, so `check_run_health.py` counts two afternoon runs and
     zero morning ones and pages `HALF A DAY`. The page is wrong about the decision (there
     were two) and right about the tweet (receipts were skipped) — the cycle uses the same
     hour-based rule, so the two agree with each other and disagree with the crons.
  3. *X returns 402.* No commit touched `src/social/`, the workflows or the secrets between
     11-05 and 11-22 (only data and content commits landed on `main`), and the 402 appears
     identically on the daily, spotlight and weekly paths. This is the X developer plan or
     credit lapsing, not a code change. The run records it as a *warning*; status stays
     `success` and the job stays green.
  4. *No market calendar.* `src/utils/market_hours.py` checks weekday and 09:30–16:00 ET
     only. Its docstring says it "does not account for market holidays — a holiday just
     means a no-op run". It was not a no-op: yfinance served Wednesday's close as the
     current price and the cycle traded on it. 11-27 (a 13:00 ET early close) is equally
     unknown to it; at 16:54 UTC that day neither run had fired yet, so a fire between
     18:00 and 21:00 UTC would trade after the close again. The watchdog, by contrast, has
     its own `MARKET_HOLIDAYS` literal and knew 11-26 was closed — it judged 11-25 that
     night and never looked at the holiday run.
- **Fix.** In progress, as two separate PRs, both the follow-ups the entry below proposed:
  (a) fire each slot from several staggered crons, exit early when `run_history` already
  has a row for that `(date, slot)`, write `slot` into the row from `github.event.schedule`
  so neither the cycle nor the watchdog infers it from the hour, and `::warning::` on a
  guard skip; (b) give `market_hours.py` the NYSE full-day and early-close calendar for
  2026–2027 and make the watchdog's list agree with it. (b) landed as #129 — see the
  2026-11-26 entry above for the holiday trade itself. The 402 is an account action
  (X developer portal), not a repo change; until it is resolved every tweet will fail.
  Open: a tweet failure should be at least as visible as a skipped slot — today it is a
  warning in a JSONL row that nothing reads.
- **Detection gap.** The watchdog did its job: 19 pages in 19 trading days. They were not
  acted on until 11-27 — the same process gap as the previous entry, but worse, because the
  page text never changed. A message that reads identically on a labelling artefact (eight
  days), a genuine lost slot (nine days) and a lost day (one, different text) teaches the
  reader it is noise by the second week. Nothing at all watched the tweet path: 12 days of
  402s produced zero red jobs. Nothing watched for a trade on a closed market: the guard
  and the watchdog hold different calendars (one, none), and the component that *trades*
  is the one without. The delay growth itself was visible in `gh run list` from 11-02 — the
  previous entry says to reconstruct the distribution "before touching the schedule
  again", and nobody touched it, so nobody looked.
- **Article angle.** *The second budget failed exactly like the first, on schedule.* The
  October entry closed with "make the schedule redundant rather than predictive" and the
  system kept running on the predictive version for six more weeks; the 4.5h headroom was
  tuned to a ~5h median that became 8.5h. Second lesson: **a watchdog that pages every day
  with the same sentence is a watchdog nobody reads** — severity and cause have to be in
  the text, or the alert decays into wallpaper. Third: a side effect downgraded to a
  warning (tweet → `status=error`, job green) is a silent failure with extra steps; the
  fund went dark on X for two weeks while every dashboard said success. Fourth, smallest
  and most embarrassing: two components owned two different definitions of "is the market
  open", and the one that places trades had the weaker one.

---

## 2026-10-01 → 2026-10-12 · The fix was written and sat unmerged for ten days; four more days lost

- **Symptom.** `data/run_history.jsonl` has no run of any kind on 10-05, 10-07, 10-08 and
  10-12, and exactly one run on 10-01, 10-02, 10-06 and 10-09. From 10-13 both slots run.
  `gh run list --workflow daily-run.yml` shows **two green runs on every weekday 10-01 →
  10-16** — nothing was dropped, cancelled or failed.
- **Root cause.** Every missing run *fired* and was skipped by the market-hours guard,
  because GitHub's scheduler started the cron 4–7.5 hours late. The fix for exactly this
  (cron fires early, `wait_for_slot.py` sleeps: PR #123) was opened 2026-10-03, but **merged
  2026-10-13 02:34 UTC** (`a98db43`, committed 2026-10-12 22:34 ET). Until then `main` still
  ran the old 14:40 / 17:50 UTC crons with no headroom. Fire time minus cron time (the two
  runs per day pair unambiguously by order; the API doesn't expose which cron fired):

  | day | 14:40 cron fired | 17:50 cron fired | outcome |
  |---|---|---|---|
  | 10-01 | 19:46 (+5h06) | 22:00 (+4h10) | first in-hours, ran; second after close, skipped |
  | 10-02 | 19:29 (+4h49) | 21:26 (+3h36) | same |
  | **10-05** | 21:35 (+6h55) | 23:22 (+5h32) | **both after close, both skipped** |
  | 10-06 | 19:47 (+5h07) | 21:54 (+4h04) | first ran, second skipped |
  | **10-07** | 20:06 (+5h26) | 22:16 (+4h26) | **both skipped** |
  | **10-08** | 20:04 (+5h24) | 22:29 (+4h39) | **both skipped** |
  | 10-09 | 19:41 (+5h01) | 21:52 (+4h02) | first ran, second skipped |
  | **10-12** | 22:13 (+7h33) | 23:46 (+5h56) | **both skipped** |

  Close is 20:00 UTC (EDT), so the 14:40 cron survives only if it is under 5h20 late.
  Stopping points, from the run logs: every skipped run reached "Check market hours" and
  printed `should_run=false (outside regular market hours)`, then skipped all later steps
  and finished in 12–18 s with conclusion `success`. No `wait_for_slot`, concurrency or
  job error was involved (the old workflow had no wait step; all concurrency groups were
  per-cron, no run was `cancelled`). The four "one run" days are the **14:40 cron firing
  late enough to land at 19:29–19:47 UTC, 13–31 minutes before the close**; the history
  labels it "afternoon" only because the labelling is by UTC hour (≥ 17). Their real
  afternoon-cron run fired at 21:26–22:00 and was skipped. The scheduler delay on the
  morning cron was 4h49–7h33 on every day in the window — well above the "median ~105 min"
  the previous entry and `daily-run.yml` still quote.
- **Fix.** In repo: #123 (already described in the entry below) is the fix, and it is
  what ended the losses — but it was merged ten days late. It is **not sufficient on its
  own**: post-merge delays were +7h23 / +6h32 on 10-13 and +4h06 → +4h54 on 10-14..10-16,
  against a 4h30 headroom. Slots now run, but late: 10-13's "morning" run started 17:34 UTC
  and its "afternoon" run **19:52 UTC, eight minutes before the close** (cycle finished
  19:55), and four of the six slots on 10-14..10-16 started 8–24 min past the slot time
  without waiting at all. Proposed follow-up: (1) fire each slot from several crons at
  staggered offsets (e.g. every 90 min from 05:10 UTC), each of which runs
  `wait_for_slot.py` and then exits early if `run_history.jsonl` already has a row for that
  `(date, slot)` — runner minutes are free, a single sleeping job cannot cover a 7.5h delay
  inside the 6h job limit, and redundancy does; (2) have the cycle write `slot` (derived
  from `github.event.schedule`) into each `run_history` row, and make `check_run_health.py`
  read it instead of inferring from the UTC start hour; (3) have the guard emit a
  `::warning::` plus a step summary naming fire time and delay when it skips a scheduled
  run, so a green-but-skipped run is distinguishable from a real one in the Actions list.
- **Detection gap.** The watchdog (`run-health.yml`) **did fire and did go red** on all four
  lost days (10-05, 10-07, 10-08, 10-12: `NO RUN RECORDED`), so the page was sent; the
  gap is that the previous entry's fix was in review while those pages arrived. Its text
  was also wrong: "the cycle never started" — it started and was skipped, and nothing
  told the reader to look at fire times. On the four half days the watchdog was the
  pre-#123 version, which only asked whether *a* run existed, and reported `OK — 1 run(s)`
  (10-01, 10-06, 10-09; 10-02's check was also green). The "expects both slots" check came
  in with #123 on 10-12 — `CLAUDE.md` says the fund-runs-early fix was done on 2026-10-02,
  which is the PR's open date, not when it reached `main`. The first post-merge check
  already misfires: on 10-13 it paged `HALF A DAY ... morning slot never ran` although
  both crons ran — the 14:40-slot run started at 17:34 UTC and was labelled "afternoon".
  `data/trades.csv`, `portfolio_state.json` and `decisions.jsonl` agree with each other;
  these days are missing rows, not corrupt ones.
- **Article angle.** *"Fixed" is a statement about `main`, not about a branch.* The previous
  entry's root cause was found and the fix written within a day; the fund then lost
  another four trading days and four half days while it waited to merge, with the
  watchdog paging correctly the whole time. And the same shape recurs: the repair is a
  second budget (4.5h) tuned to the observed delay (≈5h and rising), so it already runs
  late half the time. Make the schedule redundant rather than predictive.

---

## 2026-08-27 → 2026-10-02 · The scheduler drifted to 2–5 hours late and the fund quietly halved

- **Symptom.** Four whole trading days with no run at all (08-27, 08-28, 08-31, 09-28),
  and from 09-01 the fund ran **once** a day on 21 of 23 trading days — zero morning
  runs in September, so no receipts tweet posted for a month and every day had one
  decision instead of two. Every one of those workflow runs shows green: the
  market-hours guard skipped them cleanly and `exit 0`'d. `portfolio_history.csv`
  simply has four fewer rows and the site looked normal throughout.
- **Root cause.** The cron times were *budgeted* for GitHub's scheduler delay. Through
  July that delay was 59–101 min on every run, so 14:40 and 17:50 UTC were chosen to
  land in-hours up to ~2h late. From 2026-08-26 the distribution moved: median ~105
  min, p90 ~220 min, max 476 min, and both slots on a given day late by similar
  amounts (31 of 74 slots fired >130 min late). The afternoon slot — 2h10m from the
  close in EDT — landed after 16:00 ET almost every day; the morning slot only when
  the delay passed ~5h20m. #92 had made lateness *non-fatal* (slots can no longer
  evict each other) without touching the fragility it named: "the scheduler is still
  1–5h late, we just no longer die of it." Then it got later.
- **Fix.** Stop budgeting for the delay and absorb it. Each cron now fires 4.5 hours
  *early* (10:10 and 13:20 UTC) and a stdlib-only step (`scripts/wait_for_slot.py`)
  sleeps until the slot it serves (14:40 / 17:50 UTC). On time means a 4.5h sleep;
  3h late means 1.5h; later than the headroom means no wait, the guard decides as
  before. The job then fast-forwards its by-then-stale checkout before reading any
  data — the other slot has usually pushed in between, and running on yesterday's
  state would re-decide the morning's trades. Runner minutes are free on a public
  repo, so a sleeping job costs nothing. `tests/test_daily_schedule.py` pins the
  cron→slot mapping, the headroom against the 6h job limit, and the slot landing
  in-hours on its side of the receipts/spotlight boundary for delays up to 270 min.
- **Detection gap.** The run-health watchdog (#92, #120) asked exactly one question —
  *did the fund run today?* — and a half day answers yes. It paged correctly on the
  four lost days, and the emails were not acted on for five weeks; that is a process
  gap, not a tooling one. The half days were found on 2026-10-02 by reconstructing
  fire-time-minus-cron-time for every run since August. The watchdog now expects
  **both** slots (`MORNING_CUTOFF_HOUR_UTC`, mirroring the cycle's own
  morning/afternoon boundary) and pages on a missing one: "HALF A DAY on … the morning
  slot never ran".
- **Article angle.** *A budget tuned to the observed distribution is a bet that the
  distribution holds.* The first fix measured the delay carefully and then hard-coded
  the measurement into the cron times; when the platform's behaviour changed, the
  system degraded by exactly the amount the budget was short, and every surface said
  success. Second lesson, same shape as 2026-08-06: a guard that *skips* converts
  lateness into loss just as surely as a crash does, only quieter. And a watchdog is
  only as good as the question it asks — "did it run?" passed a month of half days.
  The durable move is to make timing a property the job controls (fire early, sleep
  to the slot) rather than one it hopes for.

## 2026-08-10 (second run) · The same model swap broke a second parameter, three hours later

- **Symptom.** The afternoon run got much further — research follow-up succeeded (the
  morning's fix held), the PM decided HOLD/HOLD on AAPL and NVDA, 34 market calls and
  the decision were journaled and pushed — then died at `generate_outputs` on
  *"Unsupported parameter: 'max_tokens' is not supported with this model. Use
  'max_completion_tokens' instead."* Lost: the report, both tweets, the public site
  export, and memory ingestion. Kept: the decision, the portfolio state, and 35 new
  predictions (tagged `gpt-5.6-terra`, the first rows carrying the new model).
- **Root cause.** The same #112 model swap, a different parameter. gpt-5.6 renamed the
  output cap; `chat.completions` rejects the old name outright rather than ignoring it.
  Fixing the first quirk simply moved the failure downstream to the next call shape the
  pipeline uses — `complete_text`, which is the only path that passes `max_tokens`.
- **Fix.** [#117](https://github.com/pradnyaw25/ai-portfolio-manager/pull/117) — the
  rename joins the same learned-per-model `_adapt` mechanism. More importantly,
  `scripts/probe_model_compat.py` (`make probe-models`) now issues one small live
  request per (model × call shape) and reports which quirks each model has and whether
  the provider absorbs them. Run before a model swap, it would have caught all three at
  once. The gpt-5.6 family has exactly three: `temperature`, `max_tokens`, and tools
  needing `reasoning_effort="none"`; `response_format` and plain calls are fine.
- **Detection gap.** Identical to the morning's, which is the point: the first fix
  addressed the *instance*, not the *class*. Between the two runs, the pipeline was
  never once exercised against the new models outside production — and one-quirk-at-a-
  time discovery costs one failed run per quirk. Three incidents in one day from a
  three-string diff.
- **Article angle.** *Fixing the instance versus fixing the class.* The morning fix was
  correct, tested, verified live, and still left the fund broken for the afternoon,
  because a quirk found in production tells you a model is unfamiliar — and unfamiliar
  models have more than one surprise. The cheap generalization (enumerate the call
  shapes you actually use, probe them all, once) existed the whole time and took twenty
  minutes to write. Good companion beat for the calibration piece too: this is what
  "the model changed" means in an operational system, as opposed to a benchmark table.

## 2026-08-10 · A model upgrade broke tool calling, and an optional node turned it into a lost day

- **Symptom.** The 14:40 UTC daily run failed 43 seconds in, at `research_followup`,
  with a 400: *"Function tools with reasoning_effort are not supported for
  gpt-5.6-luna in /v1/chat/completions ... or set reasoning_effort to 'none'."* No
  decision was recorded for 2026-08-10, 0 trades. Everything downstream of the failed
  node — decide, risk, rebalance, execute, journal, tweet — never ran.
- **Root cause.** Two, and the second is the interesting one.
  1. **The model quirk.** #112 moved both LLM tiers to the gpt-5.6 family on 08-08.
     That family applies a *server-side default* `reasoning_effort` which the
     `chat.completions` endpoint rejects when function tools are present. The code
     never sends `reasoning_effort` at all, so there was nothing in the diff to
     notice: the incompatibility is with a default we inherit. Verified against the
     API that both `gpt-5.6-luna` and `gpt-5.6-terra` 400 on tools, and both succeed
     with `reasoning_effort="none"` — the fix cannot be unconditional, because
     `gpt-4.1-mini` rejects that parameter as unrecognized.
  2. **The amplifier.** `research_followup` only *augments* the context — the fund can
     and does decide without it. But every node in the graph was fatal, so an optional
     enrichment ended the cycle. The cost of the model quirk should have been a
     slightly thinner run; instead it was the whole trading day.
- **Fix.** [#115](https://github.com/pradnyaw25/ai-portfolio-manager/pull/115) — the
  provider learns the quirk from the 400 and retries with `reasoning_effort="none"`,
  cached per model, folded into one `_adapt()` helper alongside the existing
  default-only-temperature workaround.
  [#116](https://github.com/pradnyaw25/ai-portfolio-manager/pull/116) — an
  `OPTIONAL_NODES` set in the daily
  graph: those nodes degrade to a warning plus a diagnostic and the cycle continues.
  Writing the test for that surfaced a third bug: `build_run_status_node` *overwrote*
  `run.warnings` with the freshly built status, so a degradation warning would never
  have reached `run_history` — the guard would have been silent. It merges now.
- **Detection gap.** CI was green on #112 and stayed green: no test exercises a live
  provider with tools, so the entire tool-calling path is only ever exercised in
  production. This is the repo's recurring shape: tests feed a shape production never
  produces (here, a mock client that accepts any kwargs), so a broken path survives
  with a passing suite. Nothing alerted, either — the failure was found only because
  someone asked about the day's run. `run_history.jsonl` *did* honestly record
  `status: failed` with the real error, which is an improvement on the 08-05 incident.
  Prediction scoring runs outside the cycle and still resolved the 08-03 batch, so the
  calibration dataset did not lose a day.
- **Article angle.** *A config change with no code in it.* The diff that broke this
  was three model strings; the failing parameter appears nowhere in the codebase. When
  behavior lives in a provider's defaults, "changing the model" is a code change with
  an invisible blast radius, and the only honest test is a live one. The second lesson
  is sharper and more portable: **an optional dependency wired as mandatory is a
  single point of failure you didn't know you had.** `retrieve_memory` degrades
  gracefully and has never cost a run; `research_followup` was one line of graph
  wiring away from the same treatment and cost a full day. Worth pairing with the
  08-05 entry — together they're a study in how an autonomous system's *error
  handling*, not its intelligence, decides what a bad day costs.

## 2026-08-06 · A late cron and a shared concurrency group cost the fund a whole trading day

- **Symptom.** No decisions, no journal entry, no site update, and no tweets for
  2026-08-06 — a normal Thursday. `data/portfolio_history.csv` jumps straight from
  08-05 to 08-07, and `run_history.jsonl` has no 08-06 rows at all. The fund simply
  wasn't there that day. Nothing reported an error, because from the pipeline's point
  of view nothing ever started.
- **Root cause.** Two causes compounding. GitHub's scheduler, which had been running
  59–101 minutes late on every observed run, fired the 14:40 UTC morning slot at 16:23
  (~103 min) and the 17:50 slot at **22:36 (~4h45m)** — far outside the delay the cron
  times were designed around. Meanwhile *both* daily slots sat in the same
  `concurrency: group: pages` as `deploy-pages.yml`. A concurrency group holds at most
  one in-progress plus one pending run, and a third arrival evicts the **pending** one.
  The badly delayed morning run was still queued when the afternoon run entered the
  group, so it was cancelled outright. The afternoon run then landed at 22:36, well
  after the close, and `market_hours_guard.py` correctly skipped it. Both slots gone.
- **Fix.** [#92](https://github.com/pradnyaw25/ai-portfolio-manager/pull/92) — key the
  group per cron slot (`daily-run-${{ github.event.schedule || github.run_id }}`) so
  each slot stays serialized against itself but the two can no longer evict each other;
  `workflow_dispatch` falls back to a per-run group. That permits the slots to overlap
  when the scheduler is >3h late, so the push step now rebases and retries up to 3
  times — the data files are append-mostly and each run's writes are idempotent.
  Tests pin the group and the rebase.
- **Detection gap.** Unusually, the platform *did* flag this one — the run shows
  `conclusion=failure` (job `cancelled`) and a red X in the Actions tab. Nobody was
  looking. There is no notification, no alert, and no check that the fund actually
  traded today; the Actions tab is only ever opened when something else prompts it. The
  application-side record is worse: `run_history.jsonl` only records runs that *start*,
  so a run cancelled before its first step leaves **no row at all** — the audit trail
  structurally cannot record its own absence. And every dashboard reads forward from
  whatever rows exist, so a missing day renders as a slightly shorter chart rather than
  a hole. Found 1 day later by scanning `portfolio_history.csv` for skipped weekdays
  during an unrelated review.
- **Article angle.** *The audit trail can't record the run that never happened.* Every
  observability surface here was built to explain what the fund **did**; none could
  represent a day it did nothing, so total absence was the one failure mode that looked
  like clean data. The deeper lesson is about inherited platform semantics: nobody
  chooses "evict the pending run" — it's a default buried in a concurrency group copied
  from the Pages deploy example, and it silently converts *lateness* into *loss*.
  Also a nice illustration of a fix that makes a failure non-fatal without fixing the
  underlying fragility: the scheduler is still 1–5h late, we just no longer die of it.

## 2026-08-05 · The fund timed out mid-decision and CI reported success

- **Symptom.** The 2026-08-05 morning run reached `decide_trades` and died with
  `Request timed out.` No trades were considered, no decision was journalled — and
  GitHub Actions marked the job **success**, committed, and deployed. The site published
  a normal-looking day on top of a run that never made a decision. The only evidence
  was a single `"status": "failed"` row in `data/run_history.jsonl` that no surface reads
  and no alert watches. It sat undiscovered for 2 days.
- **Root cause.** Two independent swallows in sequence. The LangGraph cycle catches a
  failed node, records it on the run, and returns normally so the run still journals and
  the site still publishes — deliberate, and correct. But `scripts/daily_run.py` then
  called `run_daily_cycle_graph(...)` and **discarded the returned run object**, falling
  off the end of `__main__` and exiting 0. The failure had been faithfully recorded and
  then thrown away one stack frame later.
- **Fix.** [#92](https://github.com/pradnyaw25/ai-portfolio-manager/pull/92) —
  `daily_run.py` returns 1 when the run records errors (logic moved into a `main()` so
  it's reachable from tests rather than stranded under `if __name__ == "__main__"`). The
  workflow runs it with `continue-on-error: true` so the journal and site still publish,
  then fails the job in a gate step placed *after* the deploy — failing immediately would
  have traded a silent failure for a lost audit trail, which is the same bug wearing a
  different hat.
- **Detection gap.** Nothing tested the script's exit code; all coverage stopped at the
  graph's return value, so the last four lines of the entry point — the part that decides
  whether the outside world hears about a failure — were untested. And `run_history.jsonl`
  had a `status` field that no dashboard, alert, or check ever read: recording a failure
  is not the same as reporting one. Notably the 60s `LLM_REQUEST_TIMEOUT` from the
  2026-07-08 incident *worked exactly as designed* here — it failed fast instead of
  hanging — and the fast failure was then rendered invisible by the exit code.
- **Article angle.** *Every layer handled the error correctly and the system still lied.*
  The graph caught it, the store recorded it, the log printed it — and the process exited
  0, so the only signal that crosses the boundary out of the process said "fine." Error
  handling is only as good as the narrowest channel it has to survive, and for a CI job
  that channel is one byte. Worth pairing with the observation that the previous
  incident's fix (fail fast on a stalled LLM call) is what *created* the failure this one
  hid — hardening one layer moves the failure to the next unguarded one.

## 2026-07-09 · The risk engine logged 22 "rejected trades" that were never trades

- **Symptom.** Today's decision journal showed **22 rejected trades** — every one a
  `HOLD` of 0 shares, "rejected" for `confidence 0.55 below minimum 0.60`. It read as if
  the risk engine had blocked 22 trade attempts; in reality the fund proposed **one**
  trade (BUY AAPL, approved) and held everything else. Across all history, **31 of 32**
  recorded "rejected trades" were these phantom HOLDs.
- **Root cause.** The portfolio manager emits a decision for *every* researched symbol,
  mostly `HOLD`. In `risk_manager.review()`, the minimum-**trade**-confidence gate ran
  inside `_base_rejection_reason` *before* the `if action == "HOLD": continue` skip — and
  unlike the sibling checks (`shares <= 0`, `symbol not in prices`), the confidence check
  had no `action != "HOLD"` guard. So every low-conviction HOLD was caught by the gate
  and appended to `rejected` before it could be skipped. A HOLD trades nothing, so it
  should be neither approved nor rejected.
- **Fix.** One guard — `if action != "HOLD" and confidence < MIN_TRADE_CONFIDENCE` — so a
  low-confidence HOLD passes through and is skipped as the no-op it is. Because the bad
  rows are already written into `decisions.jsonl` (history isn't rewritten), also filtered
  HOLDs out of every surface that renders rejected trades: the live journal
  (`decisions.html`), the prerendered decision pages (`decision_pages.py`), and the
  read-only MCP endpoint (`fund_data.py`). Regression test added.
- **Detection gap.** No test asserted what happens to a HOLD in review — tests covered
  low-confidence *BUYs* (correctly rejected) but never a HOLD, so the missing guard was
  invisible. And "rejected trades" was never sanity-checked against "trades actually
  proposed," so a list that was 96% phantom looked normal on the dashboard.
- **Article angle.** *A guardrail that's technically firing but semantically wrong.* The
  confidence gate worked; it just applied to the wrong set. The audit trail's credibility
  depends on it meaning what it says — "rejected trade" has to mean a trade that was
  actually going to happen, or the transparency is theater. Also: no-op actions leaking
  into an action log is a classic way audit trails quietly lie.

## 2026-07-08 · No LLM client timeout — one stalled call froze a whole batch for minutes

- **Symptom.** The new ablation harness "hung." The process was alive, CPU idle, and
  no new log lines for many minutes — indistinguishable from a deadlock. I killed and
  re-ran it twice, wrongly assuming my own code was stuck.
- **Root cause.** The OpenAI client was constructed as `OpenAI()` with **no `timeout`**.
  The SDK default is **600 seconds**, so a single stalled connection blocks the calling
  thread for up to ten minutes with no output. In a sequential batch (the harness, but
  equally the daily production run) one bad socket freezes everything behind it.
- **Fix.** Set `OpenAI(timeout=LLM_REQUEST_TIMEOUT)` with a 60s default
  (`src/config.py`); normal PM/debate calls finish in 10–15s, so 60s fails a genuine
  stall fast and lets the gateway's existing exponential-backoff retry recover. Also
  hardened the harness to skip a failed scenario rather than drop the whole variant.
- **Detection gap.** No test exercises a *stalled* (vs errored) connection — mocks
  return instantly, so the missing timeout was invisible. The liveness signal that
  finally diagnosed it was operational, not a test: `data/llm_calls.jsonl` is appended
  per completed call and unbuffered, so "process alive, zero new rows" = blocked on I/O.
- **Article angle.** Library defaults optimize for *don't give up*, not *don't hang my
  job* — every external client needs an explicit, aggressive timeout. And a per-call
  append-only log is the cheapest liveness probe you can have; buffered stdout hides
  exactly the failure you most need to see.

## 2026-07-06 · The grounding gate muzzled the fund over a rounding error

- **Symptom.** No daily tweet went out. The daily run had executed and Pages had
  deployed, so it looked like a deploy failure.
- **Root cause.** The tweet was generated fine, then the P2-3 **grounding gate
  blocked it**. The LLM judge flagged the *decision* because it said "AAPL increased
  **~5%**" when the context said **4.84%** — a rounding approximation treated as a
  fabrication. Any flagged decision hard-blocks publishing, so a ~0.16-point rounding
  difference killed the fund's main distribution channel. The judge was also
  *inconsistent*: in the same verdict it correctly declined to flag "26% vs 26.7%".
- **Fix.** [PR #40](https://github.com/pradnyaw25/ai-portfolio-manager/pull/40). Added
  an explicit `severity` (none/minor/material) to the grounding verdict; publication
  is now gated **only** on `material`. Minor imprecision (rounding, phrasing) is
  recorded on the decision for transparency but never blocks. Rewrote the judge prompt
  (v2) to define *material* narrowly and call out `4.84% → "about 5%"` as explicitly
  minor. Verified live against the real judge with a regression test.
- **Detection gap.** The grounding judge is `gpt-4o-mini` and unreliable at this
  precision call; the "don't flag rounding" instruction was in the prompt but ignored.
  256 tests, all against fakes — no test fed the *real* judge a rounding case. The tweet
  publish path returns a `blocked_grounding` status (not a job failure), so CI stayed
  green while the tweet silently died.
- **Article angle.** *The assurance feature built to protect the brand briefly muzzled
  it.* The correct move isn't to remove the gate (it's the differentiator) — it's to
  make it precise and gate on **materiality**, not any imperfection. Also: a "success"
  that silently drops the headline side effect is worse than a loud failure.

---

## 2026-07-06 · A "dry-run" that wasn't — a test tweet went live

- **Symptom.** While building the weekly "state of the fund" tweet, a run intended
  as a **dry-run** published a real tweet (with the chart image) to @GlassHouseFund.
- **Root cause.** `POST_TWEET=true` lives in `.env`. The dry-run was invoked with
  `env -u POST_TWEET` (unset in the shell), but `config.py` calls
  `load_dotenv()` — which only skips vars *already present* in the environment.
  Unsetting the shell var removed it, so dotenv happily loaded `POST_TWEET=true` from
  `.env` and the publish went out. The publish gate is a single boolean read from
  config at import; there was no dry-run switch independent of that config.
- **Fix / follow-up.** To truly suppress a post, set `POST_TWEET=false` *explicitly*
  (present in the environment → dotenv won't override it) rather than unsetting it.
  Follow-up: add an explicit `--dry-run` flag to `scripts/weekly_state_tweet.py` that
  forces `post_enabled=False` regardless of env. (The tweet itself was on-brand and
  was kept.)
- **Detection gap.** Disabling a real side effect relied on the *absence* of a flag,
  and a config layer (`.env` via dotenv) silently re-supplied it. There was no
  positive, explicit dry-run mode.
- **Article angle.** *The safest kill-switch is an explicit one.* "Unset the env var"
  is a trap when a `.env`/config layer can re-provide it — dangerous actions need a
  positive `--dry-run` flag, not the mere absence of `--live`. Precedent for a small
  section on operational footguns when building agents that touch the outside world.

---

## 2026-07-08 · The same judge, the same units — the weekly letter never published once

- **Symptom.** `data/investor_letters.jsonl` did not exist. The weekly investor letter
  had **never successfully published, not once**, and nobody noticed: the only workflow
  run (2026-07-05, run `28744889350`) "failed" quietly and the feature looked merely
  unstarted rather than broken.
- **Root cause.** `gather_letter_facts()` emits returns as **decimals** (`return_pct:
  0.0231`). The letter prompt said "Percentages are decimals (0.02 = 2%)", so the model
  correctly wrote **"2.31%"**. The grounding judge was then handed the *decimal* facts
  and the *percent* prose and concluded the letter had fabricated a number:
  > "The claim about a week-over-week return of 2.31% is incorrectly stated as '2.31%'
  > instead of the correct '0.0231' in decimal form."

  It graded that **material**, which hard-blocks publication. Reproduced live: with the
  raw facts, the judge read the position fact `0.5` as *"0.5%"* and called the letter's
  "50.00%" a material fabrication.
- **Fix.** Rather than argue with the judge, delete the disagreement. `format_facts_for_prompt()`
  renders every ratio-valued fact as a percent string once, and the **same** formatted
  view is handed to both the writer and the auditor — they can no longer disagree about
  units because they read identical numbers. Canonical decimals are still what gets
  *stored* in the journal, so the letters page stays machine-readable. Two live-judge
  regression tests: one that "2.31%" vs a `0.0231` fact publishes, one that an invented
  `$999` NVDA print still blocks `material`.
- **Detection gap.** This is **PR #40's incident, recurring.** That fix added the
  `severity` ladder *and* put "equivalent phrasing or units (0.12 vs \"12%\")" in the v2
  judge prompt as an explicit MINOR example — and the judge ignored its own prompt
  anyway. The lesson from #40 ("verify against the real judge") was learned for the
  *tweet* path only; the letter's grounding gate had **zero** tests, real or faked, and
  every letter test used a stub judge that returned `grounded=True`. Worse, the failure
  is silent by construction: `blocked_grounding` is a *status*, not an exception, so
  the script exits non-zero but the pipeline reads as "no letter this week."
- **Article angle.** *You cannot fix a prompt-following failure with more prompt.* #40
  told the judge, in writing, that `0.12` and `"12%"` are the same thing. It kept
  flagging them. The durable fix wasn't clearer instructions — it was removing the
  ambiguity from the input so there was nothing left to misjudge. Corollary for
  LLM-as-judge design: **give the judge and the generator the same view of the world.**
  A judge comparing prose against raw data is doing two jobs — unit conversion and
  fact-checking — and it will silently fail the one you didn't ask it to do. Also, twice
  now, an assurance feature has silently suppressed the artifact it was protecting; a
  gate that blocks should be at least as loud as a crash.

---

## Earlier incidents (from ROADMAP-V2 — expand with detail before writing)

> Stubs for the four incidents the audit already names. Fill in symptom/root-cause/
> fix/detection-gap from the relevant PRs and run logs before drafting Article 3.

### Qdrant payload-index 400 silently disabled memory
- **Symptom.** Memory retrieval returned nothing; decisions ran with no context.
- **Root cause.** A Qdrant payload-index 400 error was swallowed; memory degraded to
  empty without a loud signal. *(Expand: which call, which commit fixed it.)*
- **Article angle.** Graceful degradation that's *too* graceful hides real outages.

### After-hours stale-price trade (manual run)
- **Symptom.** A manual run traded at stale after-hours prices.
- **Root cause.** Manual `workflow_dispatch` bypasses the market-hours guard, which
  only gates *scheduled* runs. *(Expand with the specific run + fix.)*
- **Article angle.** Guards that protect the scheduled path but not the manual path.

### Repair-retries firing in production
- **Root cause / angle.** *(Expand: gateway repair-retry on invalid LLM output, seen
  live; what triggered it, cost/latency impact.)*

### Tweet double-post on crash-resume
- **Root cause / angle.** *(Expand: a non-idempotent side effect — tweet publish — ran
  twice when a run resumed after a crash; how it was guarded.)*
