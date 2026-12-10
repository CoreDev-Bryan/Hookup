"""
Download a long stretch of real BTC candles as a "price data pool" for the trading test.

    python manage.py fetch_btc_scenarios                 # the last 365 days
    python manage.py fetch_btc_scenarios --days 730      # two years = even more different scenarios
    python manage.py fetch_btc_scenarios --replace       # stop using the older pools (tries already taken keep their data)

Data: Coinbase Exchange public candles (BTC-USD), or Binance's public data mirror (BTCUSDT) as a fallback
or with --source binance. No account or API key needed. 15-minute candles.

The command marks every window (--warmup candles shown at once, default 64 = 16 hours, plus --play candles
replayed, default 40 = 10 hours) that clearly shows a trend, a range or a shock (see tradingtest/picking.py).
Each time a candidate starts a try, one random window of each kind is drawn - so every candidate, every try
and every scenario gets different data. One year gives a few hundred windows of each kind.
Run it again every few months to add fresh data.
"""

import time
from datetime import datetime, timedelta, timezone

import requests
from django.core.management.base import BaseCommand, CommandError

from tradingtest.models import PricePool
from tradingtest.picking import classify

COINBASE = "https://api.exchange.coinbase.com/products/BTC-USD/candles"
BINANCE = "https://data-api.binance.vision/api/v3/klines"
HEADERS = {"User-Agent": "engivexlab-trading-test/1.0"}
BAR = timedelta(minutes=15)


def fetch_coinbase(start: datetime, end: datetime) -> list[tuple]:
    rows, cursor = {}, start
    while cursor < end:
        chunk_end = min(cursor + BAR * 300, end)  # Coinbase sends at most 300 candles per request
        response = requests.get(
            COINBASE,
            params={"granularity": 900, "start": cursor.isoformat(), "end": chunk_end.isoformat()},
            headers=HEADERS,
            timeout=20,
        )
        response.raise_for_status()
        for t, low, high, open_, close, _volume in response.json():
            rows[int(t)] = (int(t), float(open_), float(high), float(low), float(close))
        cursor = chunk_end
        time.sleep(0.35)  # stay well under the public rate limit
    return [rows[k] for k in sorted(rows)]


def fetch_binance(start: datetime, end: datetime) -> list[tuple]:
    rows, cursor = {}, int(start.timestamp() * 1000)
    stop = int(end.timestamp() * 1000)
    while cursor < stop:
        response = requests.get(
            BINANCE,
            params={"symbol": "BTCUSDT", "interval": "15m", "startTime": cursor, "endTime": stop, "limit": 1000},
            headers=HEADERS,
            timeout=20,
        )
        response.raise_for_status()
        batch = response.json()
        if not batch:
            break
        for k in batch:
            t = int(k[0]) // 1000
            rows[t] = (t, float(k[1]), float(k[2]), float(k[3]), float(k[4]))
        cursor = int(batch[-1][0]) + 900_000
        time.sleep(0.2)
    return [rows[k] for k in sorted(rows)]


class Command(BaseCommand):
    help = "Download real BTC 15-minute candles as a price data pool for the trading test."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=365, help="How far back to download.")
        parser.add_argument("--source", choices=["coinbase", "binance"], default="coinbase")
        parser.add_argument("--warmup", type=int, default=64, help="Candles shown before the replay.")
        parser.add_argument("--play", type=int, default=40, help="Candles replayed one by one.")
        parser.add_argument("--replace", action="store_true", help="Stop drawing from the older pools.")

    def fetch(self, source, start, end):
        order = [source, "binance" if source == "coinbase" else "coinbase"]
        for name in order:
            try:
                rows = (fetch_coinbase if name == "coinbase" else fetch_binance)(start, end)
                if rows:
                    self.stdout.write(f"Downloaded {len(rows)} candles from {name}.")
                    return rows, name
            except requests.RequestException as error:
                self.stderr.write(f"{name}: {error}")
        raise CommandError("Could not download candles (check the server's internet access).")

    def handle(self, *args, **opt):
        warmup, play = opt["warmup"], opt["play"]
        if warmup < 10 or play < 10:
            raise CommandError("--warmup and --play must be at least 10.")
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        rows, source = self.fetch(opt["source"], now - timedelta(days=opt["days"]), now)
        candles = [list(r) for r in rows]
        windows = classify(candles, warmup, play)
        if not all(windows.values()):
            raise CommandError("Not enough data to find trend, range and shock windows - try a larger --days.")
        if opt["replace"]:
            count = PricePool.objects.filter(is_active=True).update(is_active=False)
            self.stdout.write(f"Stopped using {count} older pool(s).")
        first = datetime.fromtimestamp(candles[0][0], tz=timezone.utc)
        last = datetime.fromtimestamp(candles[-1][0], tz=timezone.utc)
        label = "Coinbase BTC-USD 15m" if source == "coinbase" else "Binance BTCUSDT 15m"
        pool = PricePool.objects.create(
            name=f"BTC {first:%Y-%m-%d} to {last:%Y-%m-%d}",
            source=label,
            bar_minutes=15,
            first_time=first,
            last_time=last,
            candles=candles,
            windows=windows,
            warmup_bars=warmup,
            play_bars=play,
        )
        self.stdout.write(
            f"  + {pool.name}: {len(candles)} candles, windows: "
            + ", ".join(f"{len(v)} {k}" for k, v in windows.items())
        )
        self.stdout.write(self.style.SUCCESS("Done. See admin → Trading test → Price data pools."))
