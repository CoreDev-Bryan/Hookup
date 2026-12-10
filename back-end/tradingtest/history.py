"""
Longer price history for a scenario ("History" view next to the replay chart).

The candidate can look back up to 6 months before the current candle. The history comes from the
scenario's price data pool and always ENDS AT THE LATEST CANDLE ON SCREEN, so it never shows
anything the replay hasn't revealed yet. Prices use the scenario's own rescaling (last warm-up
close = 100) and no dates are sent.

Too many 15-minute candles to draw, so they are grouped into bigger candles:
    1w  1-hour candles,  7 days     (168 candles)
    1m  4-hour candles,  30 days    (180)
    3m  12-hour candles, 91 days    (182)
    6m  1-day candles,   182 days   (182)
Groups are counted back from the latest candle, so the newest one may still be "forming".
"""

from .engine import scale

RANGES = {
    "1w": {"label": "1 week", "bar_minutes": 60, "days": 7},
    "1m": {"label": "1 month", "bar_minutes": 240, "days": 30},
    "3m": {"label": "3 months", "bar_minutes": 720, "days": 91},
    "6m": {"label": "6 months", "bar_minutes": 1440, "days": 182},
}
MAX_DAYS = max(r["days"] for r in RANGES.values())


def history_bars(pool) -> int:
    """Pool candles needed before a window for the full 6-month history."""
    return MAX_DAYS * 24 * 60 // pool.bar_minutes


def history(run, range_key: str, visible: int) -> dict | None:
    """Grouped candles for `range_key`, ending at the run's `visible`-th candle. None if no pool data."""
    pool = run.pool
    if pool is None or run.pool_index is None or range_key not in RANGES:
        return None
    spec = RANGES[range_key]
    per = max(1, spec["bar_minutes"] // pool.bar_minutes)  # pool candles per grouped candle
    wanted = spec["days"] * 24 * 60 // pool.bar_minutes
    end = run.pool_index + max(1, visible)  # exclusive: nothing after the latest visible candle
    start = max(0, end - wanted)
    rows = pool.candles[start:end]
    k = scale(run.candles, run.warmup_bars)

    groups = []
    replay_from = run.pool_index + run.warmup_bars  # first replayed candle, in pool positions
    replay_start = None
    for group_end in range(len(rows), 0, -per):  # newest group first
        chunk = rows[max(0, group_end - per) : group_end]
        groups.append(
            [
                round(chunk[0][1] * k, 4),
                round(max(r[2] for r in chunk) * k, 4),
                round(min(r[3] for r in chunk) * k, 4),
                round(chunk[-1][4] * k, 4),
            ]
        )
        if start + max(0, group_end - per) <= replay_from < start + group_end:
            replay_start = len(groups) - 1
    groups.reverse()
    if replay_start is not None:
        replay_start = len(groups) - 1 - replay_start
    return {
        "range": range_key,
        "label": spec["label"],
        "bar_minutes": spec["bar_minutes"],
        "candles": groups,
        "replay_start": replay_start,  # grouped candle where this scenario's replay begins
        "days_shown": round(len(rows) * pool.bar_minutes / 1440, 1),
        "complete": end - start == wanted,
    }
