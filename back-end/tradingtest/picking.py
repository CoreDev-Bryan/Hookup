"""
Random scenarios for every try.

classify()  (run once by `manage.py fetch_btc_scenarios`) looks at every window of the pool
            (warm-up + replay candles, every 4 candles) and keeps the start positions of the clearest
              trend   strongest one-way moves (big net move, little back-and-forth)
              range   among the livelier windows, the ones with the least net progress (choppy)
              shock   the biggest 4-candle moves, happening in the middle of the replay
pick()      (each time a candidate starts a try) draws one random window of each kind - in random
            order - plus a random trend window for the Part B chart. Windows never overlap each other,
            and windows this candidate has already seen (earlier tries) are avoided while possible.
            Windows with a full 6 months of history before them (the "History" view, history.py)
            are preferred; ones too close to the start of the pool are used only when needed.
"""

from __future__ import annotations

import random
from datetime import datetime, timezone

from .history import history_bars
from .models import Kind, PricePool, ScenarioRun

STEP = 4  # look at a window starting every 4 candles (1 hour)
SHARE = {"trend": 0.12, "range": 0.12, "shock": 0.08}  # how many windows count as clear examples
_rng = random.SystemRandom()


def measures(window: list, warmup: int) -> dict:
    """window: [time, open, high, low, close] rows."""
    play = window[warmup:]
    start = play[0][1]
    closes = [r[4] for r in play]
    net = (closes[-1] - start) / start
    path = sum(abs(b - a) for a, b in zip([start, *closes], closes)) / start
    high, low = max(r[2] for r in play), min(r[3] for r in play)
    shock_size, shock_at = 0.0, 0
    for i in range(len(play) - 4):
        move = abs(play[i + 4][4] - play[i][1]) / play[i][1]
        if move > shock_size:
            shock_size, shock_at = move, i
    return {
        "net": net,
        "efficiency": abs(net) / path if path else 0,
        "range": (high - low) / start,
        "shock": shock_size,
        "shock_at": shock_at / max(1, len(play)),
    }


def classify(candles: list, warmup: int, play: int, bar_seconds: int = 900) -> dict:
    """Start indexes of the clearest trend / range / shock windows (gap-free windows only)."""
    size = warmup + play
    found = []
    for i in range(0, len(candles) - size + 1, STEP):
        window = candles[i : i + size]
        if window[-1][0] - window[0][0] != (size - 1) * bar_seconds:
            continue  # the exchange skipped a candle somewhere in here
        found.append((i, measures(window, warmup)))
    if not found:
        return {k: [] for k in SHARE}

    def top(items, key, share):
        items = sorted(items, key=key, reverse=True)
        return sorted(i for i, _ in items[: max(1, int(len(found) * share))])

    median_range = sorted(m["range"] for _, m in found)[len(found) // 2]
    return {
        "trend": top(found, lambda x: abs(x[1]["net"]) * x[1]["efficiency"], SHARE["trend"]),
        "range": top([x for x in found if x[1]["range"] >= median_range], lambda x: -x[1]["efficiency"], SHARE["range"]),
        "shock": top([x for x in found if 0.25 <= x[1]["shock_at"] <= 0.7], lambda x: x[1]["shock"], SHARE["shock"]),
    }


def _seen(user) -> dict[int, list[int]]:
    """Windows this person already got, per pool."""
    seen: dict[int, list[int]] = {}
    rows = ScenarioRun.objects.filter(attempt__application__user=user, pool__isnull=False)
    for pool_id, index in rows.values_list("pool_id", "pool_index"):
        seen.setdefault(pool_id, []).append(index)
    return seen


def pick(user) -> dict | None:
    """Random windows for a new try: {"runs": [...], "review": {...}} or None if no data is loaded."""
    pools = list(PricePool.objects.filter(is_active=True))
    if not pools:
        return None
    seen = _seen(user)
    taken: list[tuple[int, int]] = []  # (pool id, index) used in this try

    def clashes(pool, index, others):
        return any(p == pool.pk and abs(index - i) < pool.window_bars for p, i in others)

    def window(kind, pool, index):
        taken.append((pool.pk, index))
        rows = pool.candles[index : index + pool.window_bars]
        return {
            "kind": kind,
            "pool": pool,
            "index": index,
            "time": datetime.fromtimestamp(rows[0][0], tz=timezone.utc),
            "candles": [r[1:5] for r in rows],
            "warmup": pool.warmup_bars,
        }

    def draw(kind):
        options = [(pool, i) for pool in pools for i in pool.windows.get(kind, [])]
        _rng.shuffle(options)
        earlier = [(p, i) for p, idx in seen.items() for i in idx]
        # first choice: new to this person AND with full history before it; then relax step by step
        for avoid_seen in (True, False):
            for need_history in (True, False):
                for pool, index in options:
                    if clashes(pool, index, taken) or (avoid_seen and clashes(pool, index, earlier)):
                        continue
                    if need_history and index < history_bars(pool):
                        continue
                    return window(kind, pool, index)
        return None

    kinds = [Kind.TREND, Kind.RANGE, Kind.SHOCK]
    _rng.shuffle(kinds)
    runs = [r for r in (draw(k) for k in kinds) if r]
    if not runs:
        return None
    return {"runs": runs, "review": draw(Kind.TREND)}
