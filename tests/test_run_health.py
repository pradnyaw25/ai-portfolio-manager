"""The watchdog for the daily cycle.

#92 made a failed run visible (non-zero exit, red job). It did not make it *noticed* —
both August 2026 incidents were found days later by hand. This check is the observer,
and it must satisfy two competing constraints:

1. Catch a day the fund silently skipped. A run cancelled before its first step writes
   no run_history row at all, so only an independent check can see the hole.
2. Never cry wolf. An alert that fires on weekends, market holidays, or a failure the
   second cron slot already recovered is an alert people learn to ignore, which is
   worse than no alert.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from scripts.check_run_health import (
    MARKET_HOLIDAYS,
    check,
    is_trading_day,
    target_day,
)

ET = ZoneInfo("America/New_York")


def _run(started_at, status="success", run_id="r1", errors=None):
    return {
        "run_id": run_id,
        "started_at": started_at,
        "completed_at": started_at,
        "status": status,
        "errors": errors or [],
    }


def _date(s):
    return datetime.fromisoformat(f"{s}T12:00:00+00:00").date()


# --- what counts as a day the fund owes us a run ---------------------------


@pytest.mark.parametrize(
    "day,expected",
    [
        ("2026-08-07", True),  # Friday
        ("2026-08-08", False),  # Saturday
        ("2026-08-09", False),  # Sunday
        ("2026-07-03", False),  # Independence Day (observed)
        ("2026-11-26", False),  # Thanksgiving
    ],
)
def test_trading_day_recognises_weekends_and_holidays(day, expected):
    assert is_trading_day(_date(day)) is expected


def test_every_listed_holiday_is_a_weekday():
    """A weekend date in the list is dead weight and hints the list is wrong."""
    for iso in MARKET_HOLIDAYS:
        assert _date(iso).weekday() < 5, f"{iso} is not a weekday"


# --- the two real incidents ------------------------------------------------


def test_a_day_with_no_run_at_all_alerts():
    """The 2026-08-06 failure: the fund lost a whole trading day and nothing noticed.

    A cancelled run leaves no run_history row, so absence is the only signal.
    """
    runs = [_run("2026-08-05T16:18:00Z"), _run("2026-08-07T15:30:00Z")]

    healthy, message = check(runs, _date("2026-08-06"))

    assert healthy is False
    assert "NO RUN RECORDED" in message
    assert "2026-08-06" in message


def test_a_failed_run_alerts_with_its_error():
    """The 2026-08-05 failure mode, when nothing recovers it."""
    runs = [
        _run(
            "2026-08-05T16:18:00Z",
            status="failed",
            run_id="r_bad",
            errors=["decide_trades: Request timed out."],
        )
    ]

    healthy, message = check(runs, _date("2026-08-05"))

    assert healthy is False
    assert "RUN FAILED" in message
    assert "decide_trades: Request timed out." in message
    assert "r_bad" in message


# --- not crying wolf -------------------------------------------------------


def test_a_recovered_failure_does_not_alert_but_is_reported():
    """What actually happened on 2026-08-05: the morning run failed, the afternoon
    run succeeded, and the fund did trade. Paging on that is noise."""
    runs = [
        _run("2026-08-05T16:18:00Z", status="failed", run_id="r_am"),
        _run("2026-08-05T19:06:00Z", status="success", run_id="r_pm"),
    ]

    healthy, message = check(runs, _date("2026-08-05"))

    assert healthy is True
    assert "1 earlier run(s) failed" in message  # surfaced, not hidden


def test_weekends_and_holidays_never_alert():
    for day in ("2026-08-08", "2026-07-03"):
        healthy, message = check([], _date(day))
        assert healthy is True
        assert "not a trading day" in message


def test_a_late_evening_run_still_counts_for_that_day():
    """Runs are stamped UTC; 2026-08-07T23:30Z is still Aug 7 in market time."""
    runs = [_run("2026-08-07T15:30:00Z", run_id="r_am"), _run("2026-08-07T23:30:00Z")]

    healthy, _ = check(runs, _date("2026-08-07"))

    assert healthy is True


# --- the September 2026 half days ------------------------------------------


def test_a_day_with_both_slots_is_healthy():
    runs = [_run("2026-09-15T14:41:00Z", run_id="r_am"), _run("2026-09-15T17:51:00Z")]

    healthy, message = check(runs, _date("2026-09-15"))

    assert healthy is True
    assert "2 run(s)" in message


def test_only_an_afternoon_run_alerts_for_the_missing_morning():
    """2026-09-15 as it actually happened: one run at 18:51Z, no morning slot, no
    receipts tweet, and the watchdog said OK."""
    runs = [_run("2026-09-15T18:51:00Z")]

    healthy, message = check(runs, _date("2026-09-15"))

    assert healthy is False
    assert "HALF A DAY" in message
    assert "morning slot never ran" in message


def test_only_a_morning_run_alerts_for_the_missing_afternoon():
    runs = [_run("2026-09-15T15:02:00Z")]

    healthy, message = check(runs, _date("2026-09-15"))

    assert healthy is False
    assert "afternoon slot never ran" in message


def test_two_runs_in_the_same_slot_do_not_cover_the_other():
    """Two morning runs (a failure and its retry) are still half a day."""
    runs = [
        _run("2026-09-15T14:41:00Z", status="failed", run_id="r_am"),
        _run("2026-09-15T15:30:00Z", run_id="r_am2"),
    ]

    healthy, message = check(runs, _date("2026-09-15"))

    assert healthy is False
    assert "afternoon slot never ran" in message


def test_an_explicit_slot_field_outranks_the_start_hour():
    """November 2026: the scheduler landed every morning run after the 17Z cutoff, so
    the hour heuristic called them afternoon runs and paged HALF A DAY on days both
    crons had run. Rows now say which slot they served; that wins."""
    runs = [
        _run("2026-11-20T18:35:00Z", run_id="r_am") | {"slot": "morning"},
        _run("2026-11-20T20:10:00Z", run_id="r_pm") | {"slot": "afternoon"},
    ]

    healthy, message = check(runs, _date("2026-11-20"))

    assert healthy is True, message


def test_a_manual_run_is_neither_slot():
    """A workflow_dispatch at 19:00Z used to be counted as the afternoon run by its
    start hour. It says "manual" now and covers no slot - the fund still owes both."""
    runs = [
        _run("2026-11-20T14:41:00Z", run_id="r_am") | {"slot": "morning"},
        _run("2026-11-20T19:00:00Z", run_id="r_manual") | {"slot": "manual"},
    ]

    healthy, message = check(runs, _date("2026-11-20"))

    assert healthy is False
    assert "afternoon slot never ran" in message
    assert "slot_claims" in message  # where to look if the row never landed


def test_rows_without_a_slot_field_still_use_the_start_hour():
    """Pre-field rows, which have no slot."""
    runs = [_run("2026-09-15T14:41:00Z", run_id="r_am"), _run("2026-09-15T17:51:00Z")]
    runs[0]["slot"] = None

    healthy, _ = check(runs, _date("2026-09-15"))

    assert healthy is True


def test_two_explicit_morning_rows_are_still_half_a_day():
    runs = [
        _run("2026-11-20T14:41:00Z", run_id="r1") | {"slot": "morning"},
        _run("2026-11-20T19:00:00Z", run_id="r2") | {"slot": "morning"},
    ]

    healthy, message = check(runs, _date("2026-11-20"))

    assert healthy is False
    assert "afternoon slot never ran" in message


def test_a_failed_latest_run_outranks_a_missing_slot():
    """The louder failure wins the message: a failed day is worse than a half day."""
    runs = [_run("2026-09-15T18:51:00Z", status="failed", errors=["boom"])]

    healthy, message = check(runs, _date("2026-09-15"))

    assert healthy is False
    assert "RUN FAILED" in message


# --- the watchdog's own lateness -------------------------------------------


@pytest.mark.parametrize(
    "fired,expected",
    [
        (datetime(2026, 8, 7, 18, 15, tzinfo=ET), "2026-08-07"),  # on time
        (datetime(2026, 8, 7, 22, 15, tzinfo=ET), "2026-08-07"),  # hours late
        (datetime(2026, 8, 8, 0, 30, tzinfo=ET), "2026-08-07"),  # past midnight
        (datetime(2026, 8, 10, 2, 0, tzinfo=ET), "2026-08-07"),  # Mon, back to Fri
        (datetime(2026, 7, 6, 0, 30, tzinfo=ET), "2026-07-02"),  # skips Jul 3 holiday
    ],
)
def test_target_day_survives_the_scheduler_being_late(fired, expected):
    """This repo's scheduler has fired up to ~4h45m late. If a 22:15 UTC check rolls
    past midnight in market time, judging "today" would test a day the fund hasn't run
    yet and alarm every single time — the watchdog itself becoming the false alarm."""
    assert target_day(fired).isoformat() == expected


# --- robustness ------------------------------------------------------------


def test_unparseable_timestamps_do_not_mask_a_real_alert():
    runs = [_run(None), _run("garbage"), _run("")]

    healthy, message = check(runs, _date("2026-08-06"))

    assert healthy is False
    assert "NO RUN RECORDED" in message


def test_an_unknown_status_is_treated_as_a_failure():
    """Fail closed: a status we don't recognise is not evidence of success."""
    runs = [_run("2026-08-07T15:30:00Z", status="cancelled")]

    healthy, message = check(runs, _date("2026-08-07"))

    assert healthy is False
    assert "RUN FAILED" in message


# --- the November 2026 silence: every tweet failed, every job was green --------


def _publish(status="posted", http_status=None, error=None):
    return {
        "status": status,
        "posted": status == "posted",
        "dry_run": status == "dry_run",
        "tweet_id": "1" if status == "posted" else None,
        "error": error,
        "http_status": http_status,
    }


def _both_slots(**fields):
    am = _run("2026-11-17T14:41:00Z", run_id="r_am")
    pm = _run("2026-11-17T17:51:00Z", run_id="r_pm")
    am.update(fields)
    pm.update(fields)
    return [am, pm]


def test_a_day_whose_tweets_all_errored_pages():
    """2026-11-16 → 12-04: 13 runs, every tweet 402 Payment Required, every check OK.

    The fund traded, so the run was a success by the old definition — but the tweets
    are its only outbound channel, and nobody noticed for three weeks.
    """
    runs = _both_slots(
        tweet_publish=_publish(
            "error", 402, "402 Client Error: Payment Required for url: https://api.twitter.com/2/tweets"
        ),
        spotlight_publish=_publish(
            "error", 402, "402 Client Error: Payment Required for url: https://api.twitter.com/2/tweets"
        ),
    )

    healthy, message = check(runs, _date("2026-11-17"))

    assert healthy is False
    assert message.startswith("TWEETS FAILED on 2026-11-17: 4 tweet(s)")
    assert "402 is billing" in message
    assert "daily tweet (r_am, HTTP 402)" in message
    assert "spotlight tweet (r_pm, HTTP 402)" in message


def test_one_errored_tweet_is_enough_to_page():
    runs = _both_slots(tweet_publish=_publish("posted"))
    runs[1]["receipts_publish"] = _publish("error", 403, "403 Client Error: Forbidden")

    healthy, message = check(runs, _date("2026-11-17"))

    assert healthy is False
    assert "1 tweet(s) errored" in message
    assert "receipts tweet (r_pm, HTTP 403)" in message
    assert "401/403 is auth" in message


@pytest.mark.parametrize("status", ["posted", "dry_run", "skipped", "blocked_grounding", "missing_credentials"])
def test_a_tweet_that_was_not_attempted_or_was_withheld_does_not_page(status):
    """Skipped, dry-run and grounding-blocked tweets are decisions, not failures."""
    runs = _both_slots(tweet_publish=_publish(status), spotlight_publish=_publish(status))

    healthy, message = check(runs, _date("2026-11-17"))

    assert healthy is True, message


def test_rows_without_tweet_fields_are_fine():
    """Old rows (and failure rows) carry no publish dicts, or None."""
    runs = _both_slots(tweet_publish=None)

    healthy, _ = check(runs, _date("2026-11-17"))

    assert healthy is True


def test_a_missing_slot_outranks_a_tweet_failure():
    """Order matters: a half day is the bigger problem and names the smaller one's cause."""
    runs = [_run("2026-11-17T17:51:00Z", run_id="r_pm")]
    runs[0]["tweet_publish"] = _publish("error", 402, "402 Client Error: Payment Required")

    healthy, message = check(runs, _date("2026-11-17"))

    assert healthy is False
    assert message.startswith("HALF A DAY")


def test_a_tweet_error_without_http_status_still_pages_with_a_generic_hint():
    runs = _both_slots(tweet_publish=_publish("error", None, "connection reset"))

    healthy, message = check(runs, _date("2026-11-17"))

    assert healthy is False
    assert "no status" in message
    assert "Check the run's log" in message
