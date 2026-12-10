"""
API of the trading test (login required; only for the applicant's own application, while it is at the
"Qualification test" step of a position whose test type is "Trading test").

    GET  /api/trading-test/<application id>/                      overview of the current try
    POST /api/trading-test/<application id>/start/                start a try (random scenarios are drawn)
    POST /api/trading-test/<application id>/runs/<n>/begin/       start replaying scenario n (1, 2, ...)
    GET  /api/trading-test/<application id>/runs/<n>/             candles so far, account, trades
    GET  /api/trading-test/<application id>/runs/<n>/history/?range=1w|1m|3m|6m
                                                                  up to 6 months of history before the
                                                                  latest candle on screen (history.py)
    POST /api/trading-test/<application id>/runs/<n>/order/       {side, risk_pct, stop, take_profit?, reasoning}
    POST /api/trading-test/<application id>/runs/<n>/modify/      {stop, take_profit?}
    POST /api/trading-test/<application id>/runs/<n>/close/       close the position (next open)
    GET  /api/trading-test/<application id>/questions/            Part B + Part C (after all scenarios)
    POST /api/trading-test/<application id>/submit/               {answers: {key: {selected: [...], text}}}

A new try is possible when an admin ticked "retake allowed" on the last finished try; it gets new random data.
"""

from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from positions.models import Application, Position

from . import engine
from .history import RANGES, history
from .models import PricePool, ScenarioRun, TestAttempt
from .picking import pick
from .questions import (
    ALL_QUESTIONS,
    AUDIT_QUESTIONS,
    AUDIT_TEXT,
    REVIEW_INTRO,
    REVIEW_QUESTIONS,
    agent_trades,
    grade,
    public,
)
from .scoring import score_attempt

RULES = {
    "starting_equity": 10_000,
    "max_risk_pct": engine.MAX_RISK_PCT,
    "max_drawdown_pct": engine.MAX_DRAWDOWN_PCT,
    "max_leverage": engine.MAX_LEVERAGE,
    "fee_pct": engine.FEE * 100,
    "slippage_pct": engine.SLIPPAGE * 100,
    "seconds_per_bar": engine.SECONDS_PER_BAR,
}


def _application(request, pk) -> Application:
    app = get_object_or_404(Application.objects.select_related("position"), pk=pk, user=request.user)
    if app.position.test_type != Position.TestType.TRADING:
        raise PermissionDenied("This position uses a different qualification test.")
    if app.stage != Application.Stage.QUALIFICATION or app.status != Application.Status.IN_PROGRESS:
        raise PermissionDenied("The qualification test is not open for this application.")
    return app


def _latest(app) -> TestAttempt | None:
    return app.trading_attempts.order_by("-number").first()


def _attempt(app) -> TestAttempt:
    attempt = _latest(app)
    if attempt is None:
        raise ValidationError({"detail": "Start the test first."})
    return attempt


def _run(attempt, order) -> ScenarioRun:
    run = get_object_or_404(attempt.runs, order=order)
    if attempt.finished_at:
        raise PermissionDenied("You already submitted this test.")
    for previous in attempt.runs.filter(order__lt=order, finished_at__isnull=True):
        engine.sync(previous)
    if attempt.runs.filter(order__lt=order, finished_at__isnull=True).exists():
        raise PermissionDenied("Finish the previous scenario first.")
    return run


def _run_status(run) -> str:
    return "finished" if run.finished_at else "running" if run.started_at else "not_started"


def _ready() -> bool:
    return PricePool.objects.filter(is_active=True).exists()


def _overview(app) -> dict:
    attempt = _latest(app)
    runs = []
    if attempt:
        for run in attempt.runs.all():
            run = engine.sync(run)
            runs.append(
                {
                    "order": run.order,
                    "status": _run_status(run),
                    "play_bars": run.play_bars,
                    "seconds": run.play_bars * run.seconds_per_bar,
                }
            )
    if not attempt:
        state = "not_started"
    elif attempt.finished_at:
        state = "retake" if attempt.retake_allowed else "finished"
    elif runs and all(r["status"] == "finished" for r in runs):
        state = "questions"
    else:
        state = "trading"
    return {
        "application": app.pk,
        "position_title": app.position.title,
        "state": state,
        "attempt_number": attempt.number if attempt else 0,
        "ready": _ready(),
        "runs": runs if state in ("trading", "questions") else [],
        "rules": RULES,
    }


def _trade(t, last_close=None) -> dict:
    data = {
        "number": t.number,
        "side": t.side,
        "risk_pct": t.risk_pct,
        "quantity": round(t.quantity, 4),
        "reasoning": t.reasoning,
        "placed_bar": t.placed_bar,
        "entry_bar": t.entry_bar,
        "entry_price": t.entry_price,
        "stop": t.stop,
        "initial_stop": t.initial_stop,
        "take_profit": t.take_profit,
        "exit_bar": t.exit_bar,
        "exit_price": t.exit_price,
        "exit_reason": t.exit_reason,
        "pnl": round(t.pnl, 2) if t.pnl is not None else None,
        "r_multiple": round(t.r_multiple, 2) if t.r_multiple is not None else None,
        "pending": t.entry_bar is None,
        "closing": t.close_requested_bar is not None and t.exit_bar is None,
        "unrealized": None,
    }
    if t.exit_bar is None and t.entry_bar is not None and last_close is not None:
        direction = 1 if t.side == "long" else -1
        data["unrealized"] = round(direction * (last_close - t.entry_price) * t.quantity - t.fees, 2)
    return data


def _run_state(run, total_runs) -> dict:
    run = engine.sync(run)
    visible = engine.revealed(run)
    candles = engine.shown_candles(run, visible)
    last_close = candles[-1][3] if candles else None
    trades = [_trade(t, last_close) for t in run.trades.all()]
    return {
        "order": run.order,
        "total_runs": total_runs,
        "status": _run_status(run),
        "total_bars": run.total_bars,
        "warmup_bars": run.warmup_bars,
        "revealed": visible,
        "seconds_per_bar": run.seconds_per_bar,
        "next_bar_in": engine.next_bar_in(run),
        "candles": candles,
        "starting_equity": run.starting_equity,
        "equity": round(run.equity, 2),
        "max_drawdown_pct": round(run.max_drawdown_pct, 2),
        "rule_breaks": run.rule_breaks,
        "open_trade": next((t for t in trades if t["exit_bar"] is None), None),
        "trades": [t for t in trades if t["exit_bar"] is not None],
    }


class OverviewView(APIView):
    def get(self, request, pk):
        return Response(_overview(_application(request, pk)))


class StartView(APIView):
    def post(self, request, pk):
        app = _application(request, pk)
        with transaction.atomic():
            Application.objects.select_for_update().filter(pk=app.pk).first()  # one start at a time
            latest = _latest(app)
            if latest and not (latest.finished_at and latest.retake_allowed):
                return Response(_overview(app))  # already running, or finished without a retake
            drawn = pick(app.user)
            if not drawn:
                return Response(
                    {"detail": "The test is not ready yet. Please try again later."}, status=status.HTTP_409_CONFLICT
                )
            review = drawn["review"] or drawn["runs"][-1]
            attempt = TestAttempt.objects.create(
                application=app,
                number=(latest.number + 1) if latest else 1,
                review_candles=review["candles"],
                review_warmup_bars=review["warmup"],
                review_time=review["time"],
            )
            for order, item in enumerate(drawn["runs"], start=1):
                ScenarioRun.objects.create(
                    attempt=attempt,
                    order=order,
                    kind=item["kind"],
                    pool=item["pool"],
                    pool_index=item["index"],
                    source_time=item["time"],
                    candles=item["candles"],
                    warmup_bars=item["warmup"],
                    seconds_per_bar=engine.SECONDS_PER_BAR,
                )
            # the "Form opened" log on the admin Applications page
            Application.objects.filter(pk=app.pk).update(test_opened_count=F("test_opened_count") + 1)
            Application.objects.filter(pk=app.pk, test_opened_at__isnull=True).update(test_opened_at=timezone.now())
        app.refresh_from_db()
        return Response(_overview(app))


class RunView(APIView):
    def get(self, request, pk, order):
        attempt = _attempt(_application(request, pk))
        run = _run(attempt, order)
        return Response(_run_state(run, attempt.runs.count()))


class HistoryView(APIView):
    def get(self, request, pk, order):
        attempt = _attempt(_application(request, pk))
        run = _run(attempt, order)
        range_key = request.query_params.get("range", "1w")
        if range_key not in RANGES:
            raise ValidationError({"detail": f"range must be one of: {', '.join(RANGES)}"})
        run = engine.sync(run)
        data = history(run, range_key, engine.revealed(run))
        if data is None:
            return Response({"detail": "No longer history for this scenario."}, status=status.HTTP_404_NOT_FOUND)
        return Response(data)


class BeginRunView(APIView):
    def post(self, request, pk, order):
        attempt = _attempt(_application(request, pk))
        run = _run(attempt, order)
        if not run.started_at:
            run.started_at = timezone.now()
            run.processed_bars = run.warmup_bars
            run.save(update_fields=["started_at", "processed_bars"])
        return Response(_run_state(run, attempt.runs.count()))


class _ActionView(APIView):
    def act(self, run, data):  # pragma: no cover - overridden
        raise NotImplementedError

    def post(self, request, pk, order):
        attempt = _attempt(_application(request, pk))
        run = _run(attempt, order)
        try:
            self.act(run, request.data)
        except engine.OrderError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        run.refresh_from_db()
        return Response(_run_state(run, attempt.runs.count()))


class OrderView(_ActionView):
    def act(self, run, data):
        engine.place_order(
            run,
            side=data.get("side"),
            risk_pct=data.get("risk_pct"),
            stop=data.get("stop"),
            take_profit=data.get("take_profit"),
            reasoning=str(data.get("reasoning") or ""),
        )


class ModifyView(_ActionView):
    def act(self, run, data):
        engine.modify_trade(run, stop=data.get("stop"), take_profit=data.get("take_profit"))


class CloseView(_ActionView):
    def act(self, run, data):
        engine.close_trade(run)


def _all_runs_finished(attempt) -> bool:
    for run in attempt.runs.filter(finished_at__isnull=True):
        engine.sync(run)
    return not attempt.runs.filter(finished_at__isnull=True).exists()


class QuestionsView(APIView):
    def get(self, request, pk):
        attempt = _attempt(_application(request, pk))
        if attempt.finished_at:
            raise PermissionDenied("You already submitted this test.")
        if not _all_runs_finished(attempt):
            raise PermissionDenied("Finish all trading scenarios first.")
        warmup = attempt.review_warmup_bars
        candles = engine.rescaled(attempt.review_candles, warmup) if attempt.review_candles else []
        return Response(
            {
                "review": {
                    "intro": REVIEW_INTRO,
                    "candles": candles,
                    "warmup_bars": warmup,
                    "agent_trades": agent_trades(candles, warmup) if candles else [],
                    "questions": public(REVIEW_QUESTIONS),
                },
                "audit": {"text": AUDIT_TEXT, "questions": public(AUDIT_QUESTIONS)},
            }
        )


class SubmitView(APIView):
    def post(self, request, pk):
        app = _application(request, pk)
        attempt = _attempt(app)
        if attempt.finished_at:
            raise PermissionDenied("You already submitted this test.")
        if not _all_runs_finished(attempt):
            raise PermissionDenied("Finish all trading scenarios first.")
        answers = request.data.get("answers") or {}
        if not isinstance(answers, dict):
            raise ValidationError({"detail": "Answers are missing."})
        missing = [
            key
            for key, q in ALL_QUESTIONS.items()
            if q["kind"] != "text" and not (answers.get(key) or {}).get("selected")
        ]
        if missing:
            raise ValidationError({"detail": "Please answer every question.", "missing": missing})
        for key, question in ALL_QUESTIONS.items():
            given = answers.get(key) or {}
            selected = [int(i) for i in given.get("selected") or [] if str(i).isdigit()]
            attempt.answers.update_or_create(
                question=key,
                defaults={
                    "selected": selected,
                    "text": str(given.get("text") or "")[:4000],
                    "points": grade(question, selected),
                    "max_points": question["points"],
                },
            )
        attempt.finished_at = timezone.now()
        score_attempt(attempt)
        app.test_submitted = True  # "Application submitted" on the admin Applications page
        app.save()
        return Response(_overview(app))
