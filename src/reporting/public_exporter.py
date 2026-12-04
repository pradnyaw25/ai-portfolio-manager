import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

from src.config import DATA_DIR
from src.models.portfolio import PortfolioSnapshot
from src.models.trade import Trade
from src.scoring.calibration import (
    compute_calibration,
    compute_calibration_by_model,
    constant_call_baseline,
    was_correct,
)
from src.reporting.decision_pages import strip_em_dashes
from src.utils.logger import get_logger

logger = get_logger(__name__)

PUBLIC_DIR = Path("public")


class PublicExporter:
    def export(
        self,
        snapshot: PortfolioSnapshot,
        trades: list[Trade],
        tweet: str,
        report_markdown: str,
        run_id: str | None = None,
        run_status: dict | None = None,
    ) -> None:
        PUBLIC_DIR.mkdir(exist_ok=True)

        self._write_portfolio(snapshot, run_id=run_id)
        self._write_latest_trades(trades)
        self._write_latest_report(report_markdown)
        self._write_site_meta()
        if run_status is not None:
            self._write_run_status(run_status)
        self._write_prediction_dashboard()
        self._copy_history_files()
        self._write_decision_pages()

    def write_run_status(self, run_status: dict) -> None:
        PUBLIC_DIR.mkdir(exist_ok=True)
        self._write_run_status(run_status)

    def write_baseline_comparison(self, market_data, *, picks: int = 5, trials: int = 500) -> None:
        """Refresh public/baseline_comparison.json for the dashboard's fund-vs-baselines
        panel. Best-effort — too little history or a slow price fetch must not fail the run."""
        from src.experiments.comparison import COMPARISON_FILENAME, build_comparison

        PUBLIC_DIR.mkdir(exist_ok=True)
        try:
            payload = build_comparison(market_data, picks=picks, trials=trials)
        except Exception as exc:
            logger.warning("Baseline comparison export skipped: %s", exc)
            return
        (PUBLIC_DIR / COMPARISON_FILENAME).write_text(json.dumps(payload, indent=2))

    def write_run_history(self, limit: int = 200) -> None:
        """Export the durable run history (most recent first) for the dashboard."""
        from src.storage.run_history_store import RunHistoryStore

        PUBLIC_DIR.mkdir(exist_ok=True)
        runs = RunHistoryStore().load()
        payload = {
            "updated_at": _utc_now(),
            "count": len(runs),
            "runs": [self._summarize_run(r) for r in reversed(runs[-limit:])],
        }
        (PUBLIC_DIR / "run_history.json").write_text(json.dumps(payload, indent=2))

    def _summarize_run(self, run_status: dict) -> dict:
        llm = run_status.get("llm") or {}
        return {
            "run_id": run_status.get("run_id"),
            "status": run_status.get("status"),
            "completed_at": run_status.get("completed_at"),
            "trades_executed": run_status.get("trades_executed", 0),
            "warnings": len(run_status.get("warnings", [])),
            "portfolio_value": run_status.get("portfolio_value"),
            "llm_cost_usd": llm.get("cost_usd", 0.0),
            "llm_calls": llm.get("calls", 0),
            "llm_latency_ms": llm.get("latency_ms", 0.0),
        }

    def _write_portfolio(self, snapshot: PortfolioSnapshot, run_id: str | None = None) -> None:
        payload = {
            "run_id": run_id,
            "date": snapshot.date.isoformat(),
            "total_value": snapshot.total_value,
            "cash": snapshot.cash,
            "cash_pct": snapshot.cash_pct,
            "invested_value": snapshot.invested_value,
            "positions": [
                {
                    "symbol": p.symbol,
                    "shares": p.shares,
                    "avg_cost": p.avg_cost,
                    "current_price": p.current_price,
                    "market_value": p.market_value,
                    "return_pct": p.return_pct,
                }
                for p in snapshot.positions
            ],
        }

        (PUBLIC_DIR / "portfolio.json").write_text(
            json.dumps(payload, indent=2)
        )

    def _write_latest_trades(self, trades: list[Trade]) -> None:
        payload = [
            {
                "run_id": t.run_id,
                "date": t.date.isoformat(),
                "symbol": t.symbol,
                "action": t.action.value,
                "shares": t.shares,
                "price": t.price,
                "total": t.total,
                "reasoning": t.reasoning,
            }
            for t in trades
        ]

        (PUBLIC_DIR / "latest_trades.json").write_text(
            json.dumps(payload, indent=2)
        )

    def _write_latest_report(self, report_markdown: str) -> None:
        # House style: the report is model-authored prose, same as the decision pages.
        (PUBLIC_DIR / "latest_report.md").write_text(strip_em_dashes(report_markdown))

    def _write_site_meta(self) -> None:
        payload = {
            "updated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        }

        (PUBLIC_DIR / "site_meta.json").write_text(json.dumps(payload, indent=2))

    def _write_run_status(self, run_status: dict) -> None:
        # Only the fields the public homepage reads (index.html shows the headline
        # portfolio value). Operational internals — LLM cost, warnings, memory
        # status, run id — are intentionally not exposed on the public site.
        public_status = {
            "portfolio_value": run_status.get("portfolio_value"),
            "updated_at": _utc_now(),
        }
        (PUBLIC_DIR / "run_status.json").write_text(json.dumps(public_status, indent=2))

    def _write_prediction_dashboard(self) -> None:
        predictions = self._load_predictions()
        resolved = [p for p in predictions if p.get("status") == "scored" and p.get("result")]
        open_predictions = [p for p in predictions if p.get("status") == "open"]
        # A "win" is a correct *call*, not a symbol that beat SPY — the fund predicts
        # in both directions (see was_correct).
        wins = [p for p in resolved if was_correct(p)]

        payload = {
            "metrics": {
                "total": len(predictions),
                "resolved": len(resolved),
                "open": len(open_predictions),
                "accuracy_pct": round((len(wins) / len(resolved)) * 100, 1) if resolved else None,
            },
            "calibration": compute_calibration(predictions),
            # The hit rate only means something against the window's base rate, and
            # the aggregate curve blends two models over two regimes. Both are
            # published so the page can't quote a flattering blur.
            "constant_call": constant_call_baseline(predictions),
            "by_model": compute_calibration_by_model(predictions),
            "best_predictions": self._rank_resolved_predictions(resolved, reverse=True)[:10],
            "worst_predictions": self._rank_resolved_predictions(resolved, reverse=False)[:10],
            # Show every open bet (one per symbol), not a top-10 slice — this is the
            # full pending list, not a ranking.
            "upcoming_predictions": sorted(
                [self._serialize_prediction(p) for p in open_predictions],
                key=lambda p: p.get("due_date") or "",
            ),
        }

        (PUBLIC_DIR / "predictions.json").write_text(json.dumps(payload, indent=2))

    def _load_predictions(self) -> list[dict]:
        path = DATA_DIR / "predictions.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

    def _rank_resolved_predictions(self, predictions: list[dict], *, reverse: bool) -> list[dict]:
        # Rank by edge (how much the CALL was right by), not raw alpha. Ranking by
        # alpha assumes every call is an outperform bet, so "Best Predictions" filled
        # up with underperform calls that were wrong — every row badged Loss.
        ranked = [self._serialize_prediction(p) for p in predictions]
        return sorted(ranked, key=lambda p: p.get("edge_pct") or 0, reverse=reverse)

    def _serialize_prediction(self, prediction: dict) -> dict:
        result = prediction.get("result") or {}
        symbol_return = result.get("symbol_return")
        spy_return = result.get("spy_return")
        alpha_pct = None
        if symbol_return is not None and spy_return is not None:
            alpha_pct = round((symbol_return - spy_return) * 100, 2)

        # Edge = alpha signed by the call's direction: how much the prediction was
        # right by. An underperform call on a stock that fell 7% behind SPY has
        # alpha -7 but an edge of +7. Direction is recovered from the two stored
        # flags (correct == outperformed iff the call was "outperform"), so this
        # works for legacy rows that predate the `direction` field.
        edge_pct = None
        if alpha_pct is not None:
            correct = was_correct(prediction)
            outperformed = result.get("outperformed")
            if correct is None or outperformed is None:
                edge_pct = alpha_pct
            else:
                predicted_outperform = bool(correct) == bool(outperformed)
                edge_pct = alpha_pct if predicted_outperform else -alpha_pct

        return {
            "id": prediction.get("id"),
            "date": prediction.get("date"),
            "symbol": prediction.get("symbol"),
            "prediction": prediction.get("prediction"),
            "thesis": prediction.get("thesis"),
            "horizon_days": prediction.get("horizon_days"),
            "confidence": prediction.get("confidence"),
            "start_price": prediction.get("start_price"),
            "spy_start_price": prediction.get("spy_start_price"),
            "due_date": prediction.get("due_date"),
            "status": prediction.get("status"),
            "scored_date": result.get("scored_date"),
            "symbol_return": symbol_return,
            "spy_return": spy_return,
            "outperformed": result.get("outperformed"),
            # Whether the call was right. `outperformed` alone can't say, since an
            # underperform call is correct precisely when the symbol lags.
            "correct": was_correct(prediction),
            "alpha_pct": alpha_pct,
            "edge_pct": edge_pct,
        }

    def _copy_history_files(self) -> None:
        for filename in ["portfolio_history.csv", "trades.csv", "benchmark_history.csv", "decisions.jsonl", "predictions.jsonl"]:
            src = DATA_DIR / filename
            if src.exists():
                shutil.copy(src, PUBLIC_DIR / filename)
        # The comparison models' calls are published raw, one file per model, so the
        # multi-model claim can be checked against the same dated receipts.
        shadow_dir = DATA_DIR / "predictions_shadow"
        if shadow_dir.exists():
            (PUBLIC_DIR / "predictions_shadow").mkdir(exist_ok=True)
            for src in sorted(shadow_dir.glob("*.jsonl")):
                shutil.copy(src, PUBLIC_DIR / "predictions_shadow" / src.name)

    def _write_decision_pages(self) -> None:
        """Prerender the journal to /decisions/*.html, the weekly investor letters to
        /letters/*.html, the articles to /articles/*.html, and regenerate sitemap.xml
        (which folds in all three).
        Best-effort — a template error must not fail an otherwise good run."""
        from src.reporting import article_pages, decision_pages, letter_pages

        # Letters first: their week_ends go into the sitemap that decision_pages owns.
        # Guard independently so a letter-render failure can't sink the decision pages.
        try:
            letter_weeks = letter_pages.export()
        except Exception as exc:  # noqa: BLE001 — a bad letter must not fail the run
            logger.warning("Investor-letter prerender skipped: %s", exc)
            letter_weeks = None

        try:
            article_slugs = article_pages.export()
        except Exception as exc:  # noqa: BLE001 — a bad article must not fail the run
            logger.warning("Article prerender skipped: %s", exc)
            article_slugs = None

        try:
            decision_pages.export(letters=letter_weeks, articles=article_slugs)
        except Exception as exc:  # noqa: BLE001 — export is not worth failing a run over
            logger.warning("Decision page prerender skipped: %s", exc)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")
