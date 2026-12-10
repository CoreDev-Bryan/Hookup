"""
Built-in trading qualification test (for positions whose "Test type" is "Trading test").

    PricePool     a long stretch of real BTC candles (downloaded with `manage.py fetch_btc_scenarios`),
                  plus the start positions of windows that look like a trend / a range / a shock.
    TestAttempt   one try of one application. A new try is possible once an admin ticks "retake allowed".
                  Each try gets its own random windows (see tradingtest/picking.py):
    ScenarioRun   one replayed window inside a try (Part A): kind, its own candles, the hidden real time.
                  The first `warmup_bars` candles are shown at once; the rest are revealed one by one.
                  Candidates never see the date and prices are rescaled (last warm-up close = 100).
    Trade         one trade the candidate placed in a run
    Answer        one answer to a Part B / Part C question (questions: tradingtest/questions.py)

The replay engine is tradingtest/engine.py, scoring is tradingtest/scoring.py.
"""

from django.db import models


class Kind(models.TextChoices):
    TREND = "trend", "Trend"
    RANGE = "range", "Range / chop"
    SHOCK = "shock", "Shock (crash or spike)"


class PricePool(models.Model):
    name = models.CharField(max_length=120)
    source = models.CharField(max_length=120, blank=True, help_text='e.g. "Coinbase BTC-USD 15m".')
    bar_minutes = models.PositiveSmallIntegerField(default=15)
    first_time = models.DateTimeField(null=True, blank=True)
    last_time = models.DateTimeField(null=True, blank=True)
    candles = models.JSONField(help_text="[unix time, open, high, low, close], oldest first, no gaps.")
    windows = models.JSONField(
        default=dict, help_text='{"trend": [start index, ...], "range": [...], "shock": [...]}'
    )
    warmup_bars = models.PositiveSmallIntegerField(default=64)
    play_bars = models.PositiveSmallIntegerField(default=40)
    is_active = models.BooleanField(default=True, help_text="Untick to stop drawing new tests from it.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "price data pool"

    def __str__(self):
        return self.name

    @property
    def window_bars(self) -> int:
        return self.warmup_bars + self.play_bars


class TestAttempt(models.Model):
    application = models.ForeignKey(
        "positions.Application", on_delete=models.CASCADE, related_name="trading_attempts"
    )
    number = models.PositiveSmallIntegerField(default=1, help_text="1 = first try, 2 = first retake, ...")
    retake_allowed = models.BooleanField(
        default=False, help_text="Tick (or use the list action) to let the candidate take the test again."
    )
    review_candles = models.JSONField(default=list, blank=True, help_text="Part B chart (real prices).")
    review_warmup_bars = models.PositiveSmallIntegerField(default=64)
    review_time = models.DateTimeField(null=True, blank=True, help_text="Real time of the Part B chart (hidden).")
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    score_trading = models.FloatField("Part A: trading", null=True, blank=True)
    score_review = models.FloatField("Part B: agent review", null=True, blank=True)
    score_audit = models.FloatField("Part C: backtest audit", null=True, blank=True)
    score_total = models.FloatField("total", null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        constraints = [models.UniqueConstraint(fields=["application", "number"], name="unique_try")]
        verbose_name = "test attempt"

    def __str__(self):
        return f"Trading test try {self.number} – {self.application}"


class ScenarioRun(models.Model):
    attempt = models.ForeignKey(TestAttempt, on_delete=models.CASCADE, related_name="runs")
    order = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=8, choices=Kind.choices)
    pool = models.ForeignKey(PricePool, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    pool_index = models.PositiveIntegerField(null=True, blank=True, help_text="Window start in the pool.")
    source_time = models.DateTimeField(null=True, blank=True, help_text="Real time of the first candle (hidden).")
    candles = models.JSONField(default=list, help_text="[open, high, low, close] in real prices, oldest first.")
    warmup_bars = models.PositiveSmallIntegerField(default=64)
    seconds_per_bar = models.PositiveSmallIntegerField(default=5)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    processed_bars = models.PositiveIntegerField(default=0, help_text="Bars the engine has already handled.")

    starting_equity = models.FloatField(default=10_000)
    equity = models.FloatField(default=10_000)
    peak_equity = models.FloatField(default=10_000)
    max_drawdown_pct = models.FloatField(default=0)
    rule_breaks = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["attempt", "order"]
        constraints = [models.UniqueConstraint(fields=["attempt", "order"], name="unique_run_order")]
        verbose_name = "scenario"

    def __str__(self):
        return f"Scenario {self.order} ({self.get_kind_display()})"

    @property
    def total_bars(self) -> int:
        return len(self.candles)

    @property
    def play_bars(self) -> int:
        return max(0, self.total_bars - self.warmup_bars)


class Trade(models.Model):
    class Side(models.TextChoices):
        LONG = "long", "Long"
        SHORT = "short", "Short"

    class ExitReason(models.TextChoices):
        STOP = "stop", "Stop-loss"
        TARGET = "target", "Take-profit"
        MANUAL = "manual", "Closed by candidate"
        END = "end", "Scenario ended"

    run = models.ForeignKey(ScenarioRun, on_delete=models.CASCADE, related_name="trades")
    number = models.PositiveSmallIntegerField()
    side = models.CharField(max_length=5, choices=Side.choices)
    risk_pct = models.FloatField(help_text="Risk the candidate chose, % of equity.")
    quantity = models.FloatField(default=0)
    reasoning = models.TextField(blank=True)

    placed_bar = models.PositiveIntegerField(help_text="Bars visible when the order was placed.")
    entry_bar = models.PositiveIntegerField(null=True, blank=True)
    entry_price = models.FloatField(null=True, blank=True)
    initial_stop = models.FloatField()
    stop = models.FloatField()
    take_profit = models.FloatField(null=True, blank=True)
    stop_widened = models.BooleanField(default=False)

    close_requested_bar = models.PositiveIntegerField(null=True, blank=True)
    exit_bar = models.PositiveIntegerField(null=True, blank=True)
    exit_price = models.FloatField(null=True, blank=True)
    exit_reason = models.CharField(max_length=6, choices=ExitReason.choices, blank=True)
    fees = models.FloatField(default=0)
    pnl = models.FloatField(null=True, blank=True)
    r_multiple = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["run", "number"]

    def __str__(self):
        return f"#{self.number} {self.side}"

    @property
    def is_open(self) -> bool:
        return self.exit_bar is None


class Answer(models.Model):
    attempt = models.ForeignKey(TestAttempt, on_delete=models.CASCADE, related_name="answers")
    question = models.CharField(max_length=20, help_text="Question key, see tradingtest/questions.py.")
    selected = models.JSONField(default=list, blank=True)
    text = models.TextField(blank=True)
    points = models.FloatField(null=True, blank=True, help_text="Empty = written answer, review it yourself.")
    max_points = models.FloatField(default=0)

    class Meta:
        ordering = ["attempt", "question"]
        constraints = [models.UniqueConstraint(fields=["attempt", "question"], name="unique_answer")]

    def __str__(self):
        return self.question
