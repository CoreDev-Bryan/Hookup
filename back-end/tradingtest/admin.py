"""
Admin pages for the trading test (admin → Trading test).

Price data pools  real BTC history (load it with `python manage.py fetch_btc_scenarios`). Every try draws
                  random trend / range / shock windows from the active pools. Untick "is active" to stop using one.
Trading tests     one per try: scores of the three parts, every trade, every answer. To let a candidate
                  take the test again, tick "retake allowed" (or use the list action) - the new try gets new data.
                 Written answers (B3, C3) are not scored automatically - read them here.
                 Scores are a suggestion; decide with "Qualification failed" / the hiring stage
                 on the Applications page.
"""

from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from config.admin_site import AdminOnlyInlineMixin, AdminOnlyModelAdmin, admin_site

from .engine import shown_candles
from .models import Answer, Kind, PricePool, ScenarioRun, TestAttempt, Trade
from .questions import ALL_QUESTIONS
from .scoring import PASS_MARK, run_score


def spark(closes, width=320, height=60) -> str:
    """A tiny close-price line as inline SVG (admin preview)."""
    if len(closes) < 2:
        return "-"
    low, high = min(closes), max(closes)
    span = (high - low) or 1
    step = width / (len(closes) - 1)
    points = " ".join(f"{i * step:.1f},{height - (v - low) / span * height:.1f}" for i, v in enumerate(closes))
    return format_html(
        '<svg width="{}" height="{}" style="background:#f6f5fe;border-radius:6px">'
        '<polyline fill="none" stroke="#4f35e6" stroke-width="1.5" points="{}"/></svg>',
        width,
        height,
        points,
    )


@admin.register(PricePool, site=admin_site)
class PricePoolAdmin(AdminOnlyModelAdmin):
    list_display = ("name", "preview", "period", "candle_count", "trend_windows", "range_windows", "shock_windows",
                    "is_active", "created_at")
    list_editable = ("is_active",)
    readonly_fields = ("name", "source", "period", "bar_minutes", "candle_count", "warmup_bars", "play_bars",
                       "preview_large", "window_counts", "created_at")
    fields = (*readonly_fields[:-1], "is_active", "created_at")

    def has_add_permission(self, request):
        return False  # created with `python manage.py fetch_btc_scenarios`

    @admin.display(description="Period")
    def period(self, obj):
        if not obj.first_time:
            return "-"
        return f"{obj.first_time:%Y-%m-%d} to {obj.last_time:%Y-%m-%d}"

    @admin.display(description="Candles")
    def candle_count(self, obj):
        return len(obj.candles)

    def _count(self, obj, kind):
        return len((obj.windows or {}).get(kind, []))

    @admin.display(description="Trend windows")
    def trend_windows(self, obj):
        return self._count(obj, "trend")

    @admin.display(description="Range windows")
    def range_windows(self, obj):
        return self._count(obj, "range")

    @admin.display(description="Shock windows")
    def shock_windows(self, obj):
        return self._count(obj, "shock")

    @admin.display(description="Windows a try can draw from")
    def window_counts(self, obj):
        return ", ".join(f"{self._count(obj, k)} {label.lower()}" for k, label in Kind.choices)

    @admin.display(description="Chart")
    def preview(self, obj):
        return spark([r[4] for r in obj.candles[::24]], 160, 32)

    @admin.display(description="Whole period (close price)")
    def preview_large(self, obj):
        return spark([r[4] for r in obj.candles[::8]], 720, 140)


class TradeInline(AdminOnlyInlineMixin, admin.TabularInline):
    model = Trade
    extra = 0
    can_delete = False
    fields = ("number", "side", "risk_pct", "entry_price", "initial_stop", "stop", "stop_widened", "take_profit",
              "exit_price", "exit_reason", "pnl", "r_multiple", "reasoning")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ScenarioRun, site=admin_site)
class ScenarioRunAdmin(AdminOnlyModelAdmin):
    list_display = ("__str__", "attempt", "equity", "max_drawdown_pct", "finished_at")
    readonly_fields = ("attempt", "order", "kind", "source_time", "pool", "chart", "started_at", "finished_at",
                       "starting_equity", "equity", "max_drawdown_pct", "rule_breaks", "score_breakdown")
    fields = readonly_fields
    inlines = [TradeInline]

    def has_module_permission(self, request):
        return False  # reached from a trading test's page

    def has_add_permission(self, request):
        return False

    @admin.display(description="Chart as the candidate saw it (warm-up | replay)")
    def chart(self, obj):
        return spark([c[3] for c in shown_candles(obj, obj.total_bars)], 640, 120)

    @admin.display(description="Score breakdown")
    def score_breakdown(self, obj):
        return run_score(obj)


class AnswerInline(AdminOnlyInlineMixin, admin.TabularInline):
    model = Answer
    extra = 0
    can_delete = False
    fields = ("question", "question_text", "answer", "text", "points", "max_points")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Question")
    def question_text(self, obj):
        q = ALL_QUESTIONS.get(obj.question)
        return q["prompt"] if q else "-"

    @admin.display(description="Ticked")
    def answer(self, obj):
        q = ALL_QUESTIONS.get(obj.question)
        if not q or q["kind"] == "text":
            return "(written)"
        return format_html_join(
            "", "<div>{} {}</div>",
            (("✔" if i in q["correct"] else "✘", q["options"][i]) for i in obj.selected if i < len(q["options"])),
        )


@admin.register(TestAttempt, site=admin_site)
class TestAttemptAdmin(AdminOnlyModelAdmin):
    list_display = ("candidate", "position", "number", "score_total", "suggestion", "score_trading",
                    "score_review", "score_audit", "started_at", "finished_at", "retake_allowed")
    list_editable = ("retake_allowed",)
    list_filter = ("finished_at", "retake_allowed")
    search_fields = ("application__full_name", "application__email", "application__user__email")
    readonly_fields = ("application_link", "number", "started_at", "finished_at", "score_total", "suggestion",
                       "score_trading", "score_review", "score_audit", "scenarios")
    fields = (*readonly_fields, "retake_allowed")
    inlines = [AnswerInline]
    actions = ["allow_retake"]

    @admin.action(description="Allow a retake (new random data)")
    def allow_retake(self, request, queryset):
        done = queryset.filter(finished_at__isnull=False).update(retake_allowed=True)
        skipped = queryset.count() - done
        message = f"{done} candidate(s) can now take the test again."
        if skipped:
            message += f" {skipped} try/tries are still in progress and were skipped."
        self.message_user(request, message)

    def has_add_permission(self, request):
        return False

    @admin.display(description="Candidate", ordering="application__full_name")
    def candidate(self, obj):
        return obj.application.full_name or obj.application.email

    @admin.display(description="Position")
    def position(self, obj):
        return obj.application.position.title

    @admin.display(description="Suggestion")
    def suggestion(self, obj):
        if obj.score_total is None:
            return "in progress"
        if obj.score_total >= PASS_MARK:
            return format_html('<b style="color:#15803d">pass ({}+)</b>', PASS_MARK)
        return format_html('<b style="color:#b91c1c">below {}</b>', PASS_MARK)

    @admin.display(description="Application")
    def application_link(self, obj):
        url = reverse("admin:positions_application_change", args=[obj.application_id])
        return format_html('<a href="{}">{}</a>', url, obj.application)

    @admin.display(description="Part A scenarios (random for this try)")
    def scenarios(self, obj):
        rows = []
        for run in obj.runs.all():
            s = run_score(run)
            url = reverse("admin:tradingtest_scenariorun_change", args=[run.pk])
            when = f"{run.source_time:%Y-%m-%d %H:%M} UTC" if run.source_time else "-"
            rows.append((url, run.order, run.get_kind_display(), when, s["trades"], s["total_r"],
                         round(run.max_drawdown_pct, 2), len(run.rule_breaks), s["score"],
                         spark([c[3] for c in run.candles], 160, 32)))
        return format_html(
            "<table><tr><th>#</th><th>Kind</th><th>Real time (hidden)</th><th>Trades</th><th>Total R</th>"
            "<th>Max DD %</th><th>Rule breaks</th><th>Score</th><th></th></tr>{}</table>",
            format_html_join("", '<tr><td><a href="{}">{}</a></td><td>{}</td><td>{}</td><td>{}</td><td>{}</td>'
                                 "<td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>", rows),
        )
