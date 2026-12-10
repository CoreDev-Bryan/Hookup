"""
Replay engine for Part A (trading on real BTC candles).

Timing      When a run starts, the warm-up candles are visible. Every `seconds_per_bar` seconds one more
            candle is revealed, until the scenario ends. Only revealed candles ever leave the server.
Orders      Market orders only. An order placed while N candles are visible fills at the OPEN of candle N
            (the next one), with slippage. Each trade needs a stop-loss; the position size comes from the
            chosen risk: quantity = equity x risk% / |price - stop|.
Exits       Stop-loss and take-profit are checked on every candle's high/low (if both are hit in the
            same candle, the stop counts - the cautious assumption). "Close" fills at the next open.
            Anything still open when the scenario ends closes at the last close.
Costs       FEE per side on the traded value, plus SLIPPAGE against the trader on every fill.
Rules       (breaking them doesn't block the trade; it is recorded and lowers the score)
              - risk at most MAX_RISK_PCT per trade
              - never move a stop further away from the price
              - stay above -MAX_DRAWDOWN_PCT from the peak equity
Prices      Shown rescaled: the last warm-up close = 100 (see `scale`). Everything a candidate sends or sees
            is in shown prices; the engine works in shown prices too.
"""

from __future__ import annotations

import math

from django.db import transaction
from django.utils import timezone

from .models import ScenarioRun, Trade

FEE = 0.0004  # 0.04% per side
SLIPPAGE = 0.0002  # 0.02% against the trader
MAX_RISK_PCT = 1.0  # rule
MAX_RISK_ALLOWED = 5.0  # hard limit the form accepts
MAX_DRAWDOWN_PCT = 5.0  # rule
MAX_LEVERAGE = 3.0  # position value at most 3 x equity
SECONDS_PER_BAR = 5


class OrderError(Exception):
    """A message for the candidate (bad input, not allowed right now)."""


# --------------------------------------------------------------------------- prices
def scale(candles: list, warmup: int) -> float:
    """Factor that turns real prices into shown prices (last warm-up close -> 100)."""
    base = candles[max(0, min(warmup, len(candles)) - 1)][3]
    return 100.0 / base if base else 1.0


def rescaled(candles: list, warmup: int, count: int | None = None) -> list[list[float]]:
    """The first `count` candles (all by default), rescaled and rounded for display."""
    k = scale(candles, warmup)
    rows = candles if count is None else candles[:count]
    return [[round(v * k, 4) for v in c[:4]] for c in rows]


def shown_candles(run, count: int | None = None) -> list[list[float]]:
    return rescaled(run.candles, run.warmup_bars, count)


# --------------------------------------------------------------------------- timing
def revealed(run: ScenarioRun, now=None) -> int:
    """How many candles are visible right now."""
    if not run.started_at:
        return run.warmup_bars
    if run.finished_at:
        return run.total_bars
    now = now or timezone.now()
    steps = int((now - run.started_at).total_seconds() // run.seconds_per_bar)
    return min(run.total_bars, run.warmup_bars + max(0, steps))


def next_bar_in(run: ScenarioRun, now=None) -> float | None:
    """Seconds until the next candle appears (None when the run isn't running)."""
    if not run.started_at or run.finished_at:
        return None
    now = now or timezone.now()
    elapsed = (now - run.started_at).total_seconds()
    return round(run.seconds_per_bar - (elapsed % run.seconds_per_bar), 2)


# --------------------------------------------------------------------------- fills
def _fill(price: float, side: str, opening: bool) -> float:
    """Price after slippage: buying costs a bit more, selling gets a bit less."""
    buying = (side == Trade.Side.LONG) == opening
    return price * (1 + SLIPPAGE) if buying else price * (1 - SLIPPAGE)


def _open(trade: Trade, run: ScenarioRun, bar: int, candles) -> None:
    open_price = candles[bar][0]
    price = _fill(open_price, trade.side, opening=True)
    distance = abs(price - trade.stop)
    wrong_side = (trade.side == Trade.Side.LONG and trade.stop >= price) or (
        trade.side == Trade.Side.SHORT and trade.stop <= price
    )
    if distance <= 0 or wrong_side:
        # the market gapped through the stop before the order filled: cancel it
        trade.delete()
        return
    qty = run.equity * trade.risk_pct / 100 / distance
    qty = min(qty, run.equity * MAX_LEVERAGE / price)
    trade.entry_bar, trade.entry_price, trade.quantity = bar, price, qty
    trade.fees = qty * price * FEE
    trade.save()


def _close(trade: Trade, run: ScenarioRun, bar: int, raw_price: float, reason: str) -> None:
    price = _fill(raw_price, trade.side, opening=False)
    direction = 1 if trade.side == Trade.Side.LONG else -1
    gross = direction * (price - trade.entry_price) * trade.quantity
    trade.fees += trade.quantity * price * FEE
    trade.pnl = gross - trade.fees
    risk_money = abs(trade.entry_price - trade.initial_stop) * trade.quantity
    trade.r_multiple = trade.pnl / risk_money if risk_money else 0
    trade.exit_bar, trade.exit_price, trade.exit_reason = bar, price, reason
    trade.save()
    run.equity += trade.pnl


def _mark(run: ScenarioRun) -> None:
    """Update peak equity / drawdown after a trade closed."""
    run.peak_equity = max(run.peak_equity, run.equity)
    dd = (run.peak_equity - run.equity) / run.peak_equity * 100 if run.peak_equity else 0
    if dd > run.max_drawdown_pct:
        run.max_drawdown_pct = dd
    if dd > MAX_DRAWDOWN_PCT and not any(r.startswith("drawdown") for r in run.rule_breaks):
        run.rule_breaks = [*run.rule_breaks, f"drawdown above {MAX_DRAWDOWN_PCT:g}%"]


def _step(run: ScenarioRun, bar: int, candles) -> None:
    """Handle one newly revealed candle."""
    o, h, l, c = candles[bar]
    for trade in list(run.trades.filter(exit_bar__isnull=True).order_by("number")):
        if trade.entry_bar is None:
            if trade.placed_bar <= bar:
                _open(trade, run, bar, candles)
                if trade.pk is None:  # cancelled
                    continue
            else:
                continue
        if trade.close_requested_bar is not None and trade.close_requested_bar <= bar:
            _close(trade, run, bar, o, Trade.ExitReason.MANUAL)
        elif trade.side == Trade.Side.LONG and l <= trade.stop:
            _close(trade, run, bar, min(o, trade.stop), Trade.ExitReason.STOP)  # gaps fill at the open
        elif trade.side == Trade.Side.SHORT and h >= trade.stop:
            _close(trade, run, bar, max(o, trade.stop), Trade.ExitReason.STOP)
        elif trade.take_profit and trade.side == Trade.Side.LONG and h >= trade.take_profit:
            _close(trade, run, bar, max(o, trade.take_profit), Trade.ExitReason.TARGET)
        elif trade.take_profit and trade.side == Trade.Side.SHORT and l <= trade.take_profit:
            _close(trade, run, bar, min(o, trade.take_profit), Trade.ExitReason.TARGET)
        else:
            continue
        _mark(run)


def sync(run: ScenarioRun, now=None) -> ScenarioRun:
    """Process every candle revealed since the last call; finish the run at the end."""
    if not run.started_at or run.finished_at:
        return run
    with transaction.atomic():
        run = ScenarioRun.objects.select_for_update().get(pk=run.pk)
        candles = shown_candles(run)
        visible = revealed(run, now)
        for bar in range(max(run.processed_bars, run.warmup_bars), visible):
            _step(run, bar, candles)
        run.processed_bars = max(run.processed_bars, visible)
        if visible >= run.total_bars:
            last = run.total_bars - 1
            for trade in run.trades.filter(exit_bar__isnull=True):
                if trade.entry_bar is None:
                    trade.delete()  # never filled
                else:
                    _close(trade, run, last, candles[last][3], Trade.ExitReason.END)
                    _mark(run)
            run.finished_at = now or timezone.now()
        run.save()
    return run


# --------------------------------------------------------------------------- candidate actions
def _number(value, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise OrderError(f"Enter a number for {name}.") from None
    if not math.isfinite(number) or number <= 0:
        raise OrderError(f"Enter a positive number for {name}.")
    return number


def _check_levels(side: str, price: float, stop: float, take_profit: float | None) -> None:
    if side == Trade.Side.LONG:
        if stop >= price:
            raise OrderError("For a long trade the stop-loss must be below the current price.")
        if take_profit is not None and take_profit <= price:
            raise OrderError("For a long trade the take-profit must be above the current price.")
    else:
        if stop <= price:
            raise OrderError("For a short trade the stop-loss must be above the current price.")
        if take_profit is not None and take_profit >= price:
            raise OrderError("For a short trade the take-profit must be below the current price.")


def place_order(run: ScenarioRun, side: str, risk_pct, stop, take_profit=None, reasoning: str = "") -> Trade:
    run = sync(run)
    if not run.started_at or run.finished_at:
        raise OrderError("This scenario is not running.")
    if side not in Trade.Side.values:
        raise OrderError("Choose long or short.")
    if run.trades.filter(exit_bar__isnull=True).exists():
        raise OrderError("You already have an open position or order. Close it first.")
    risk = _number(risk_pct, "risk")
    if risk > MAX_RISK_ALLOWED:
        raise OrderError(f"Risk can be at most {MAX_RISK_ALLOWED:g}% per trade.")
    stop = _number(stop, "the stop-loss")
    tp = _number(take_profit, "the take-profit") if take_profit not in (None, "") else None
    visible = revealed(run)
    last_close = shown_candles(run, visible)[-1][3]
    _check_levels(side, last_close, stop, tp)
    if run.equity * risk / 100 / abs(last_close - stop) * last_close > run.equity * MAX_LEVERAGE:
        raise OrderError(
            f"That stop is so close that this risk needs more than {MAX_LEVERAGE:g}x leverage. "
            "Use a wider stop or a smaller risk."
        )
    trade = Trade.objects.create(
        run=run,
        number=(run.trades.order_by("-number").values_list("number", flat=True).first() or 0) + 1,
        side=side,
        risk_pct=risk,
        reasoning=(reasoning or "").strip()[:2000],
        placed_bar=visible,
        initial_stop=stop,
        stop=stop,
        take_profit=tp,
    )
    if risk > MAX_RISK_PCT:
        run.rule_breaks = [*run.rule_breaks, f"trade {trade.number}: risked {risk:g}% (limit {MAX_RISK_PCT:g}%)"]
        run.save(update_fields=["rule_breaks"])
    return trade


def modify_trade(run: ScenarioRun, stop=None, take_profit=None) -> Trade:
    run = sync(run)
    trade = run.trades.filter(exit_bar__isnull=True).first()
    if not trade or run.finished_at:
        raise OrderError("There is no open position.")
    price = shown_candles(run, revealed(run))[-1][3]
    new_stop = _number(stop, "the stop-loss") if stop not in (None, "") else trade.stop
    new_tp = _number(take_profit, "the take-profit") if take_profit not in (None, "") else None
    _check_levels(trade.side, price, new_stop, new_tp)
    widened = new_stop < trade.stop if trade.side == Trade.Side.LONG else new_stop > trade.stop
    if widened and not trade.stop_widened:
        trade.stop_widened = True
        run.rule_breaks = [*run.rule_breaks, f"trade {trade.number}: stop moved further away"]
        run.save(update_fields=["rule_breaks"])
    trade.stop, trade.take_profit = new_stop, new_tp
    trade.save()
    return trade


def close_trade(run: ScenarioRun) -> Trade:
    run = sync(run)
    trade = run.trades.filter(exit_bar__isnull=True).first()
    if not trade or run.finished_at:
        raise OrderError("There is no open position.")
    if trade.entry_bar is None:  # not filled yet: just cancel
        trade.delete()
        return trade
    trade.close_requested_bar = revealed(run)
    trade.save(update_fields=["close_requested_bar"])
    return trade
