"""Admin pages for positions and applications. All database fields are editable (dates are read-only)."""

from django.contrib import admin
from django.utils.html import format_html

from config.admin_site import AdminOnlyModelAdmin, admin_site

from .models import Application, Position


@admin.register(Position, site=admin_site)
class PositionAdmin(AdminOnlyModelAdmin):
    list_display = ("title", "category", "employment_type", "pay", "location", "is_active", "sort_order")
    list_editable = ("is_active", "sort_order")  # change these straight from the list
    list_filter = ("category", "employment_type", "is_active")
    search_fields = ("title", "outline", "description")
    readonly_fields = ("created_at",)
    fieldsets = (
        (
            "Card (Careers page + landing page)",
            {"fields": ("title", "outline", "category", "highlights", "pay", "employment_type", "location", "countries")},
        ),
        (
            "Details popup (lists: one item per line)",
            {
                "fields": (
                    "description",
                    "responsibilities",
                    "requirements",
                    "why_apply",
                    "plugin_description",
                    "image",
                    "instruction_guideline",
                )
            },
        ),
        ("Qualification test (Google Form)", {"fields": ("test_instructions", "test_form_url")}),
        ("Visibility", {"fields": ("is_active", "sort_order", "created_at")}),
    )


class TestProgressFilter(admin.SimpleListFilter):
    title = "Google Form"
    parameter_name = "test"

    def lookups(self, request, model_admin):
        return (
            ("not_opened", "Not opened yet"),
            ("opened", "Opened, not submitted"),
            ("submitted", "Submitted"),
        )

    def queryset(self, request, queryset):
        if self.value() == "not_opened":
            return queryset.filter(test_opened_at__isnull=True, test_submitted=False)
        if self.value() == "opened":
            return queryset.filter(test_opened_at__isnull=False, test_submitted=False)
        if self.value() == "submitted":
            return queryset.filter(test_submitted=True)
        return queryset


@admin.register(Application, site=admin_site)
class ApplicationAdmin(AdminOnlyModelAdmin):
    """
    Hiring process: change `stage` (Apply -> Qualification test -> ID verification -> Training -> Project work)
    and `status` straight from the list. The applicant sees them on their dashboard.

    Google Form: "Form opened" is logged by the site when the applicant clicks "Start the test"
    (date, and how many times). Tick "Application submitted" once their answers are in your Google Form
    responses (then press Save at the bottom of the list); the date is filled in for you.
    Filter "Google Form" → "Opened, not submitted" lists people to remind.

    "Qualification failed", "First email sent", "Final email sent": your own checkboxes — tick them in the
    list, then Save. The website doesn't use them.
    """

    list_display = (
        "applicant",
        "position_applied",
        "stage",
        "status",
        "test_opened",
        "test_submitted",
        "qualification_failed",
        "first_email_sent",
        "final_email_sent",
        "id_verified",
    )
    list_editable = (
        "stage",
        "status",
        "test_submitted",
        "qualification_failed",
        "first_email_sent",
        "final_email_sent",
        "id_verified",
    )
    list_filter = (
        TestProgressFilter,
        "stage",
        "status",
        "qualification_failed",
        "first_email_sent",
        "final_email_sent",
        "id_verified",
        "position",
    )
    search_fields = ("full_name", "email", "user__email", "position__title")
    readonly_fields = ("created_at", "updated_at", "test_opened_at", "test_opened_count", "test_submitted_at")
    autocomplete_fields = ("user", "position")
    fieldsets = (
        ("Hiring process", {"fields": ("stage", "status", "id_verified", "admin_note")}),
        ("Emails", {"fields": ("first_email_sent", "final_email_sent")}),
        (
            "Google Form (qualification test)",
            {
                "fields": (
                    "test_opened_at",
                    "test_opened_count",
                    "test_submitted",
                    "test_submitted_at",
                    "qualification_failed",
                )
            },
        ),
        ("Applicant", {"fields": ("user", "position")}),
        ("Personal information", {"fields": ("full_name", "email", "phone", "location")}),
        ("Experience & skills", {"fields": ("related_experience", "resume")}),
        ("Additional information", {"fields": ("motivation", "availability", "agreed_terms")}),
        ("Dates", {"fields": ("created_at", "updated_at")}),
    )

    @admin.display(description="Form opened", ordering="test_opened_at")
    def test_opened(self, obj):
        if not obj.test_opened_at:
            return "-"
        times = f" ({obj.test_opened_count}×)" if obj.test_opened_count > 1 else ""
        return format_html("{}{}", obj.test_opened_at.strftime("%b %d, %Y"), times)

    @admin.display(description="Applicant", ordering="full_name")
    def applicant(self, obj):
        return format_html(
            # long addresses wrap, so the list stays one screen wide
            '<span style="display:inline-block;max-width:130px;overflow-wrap:anywhere">{}<br>'
            '<span style="color:#8a8fa3;font-size:12px">{}</span></span>',
            obj.full_name or "-",
            obj.email or obj.user.email,
        )

    @admin.display(description="Position", ordering="position__title")
    def position_applied(self, obj):
        return format_html(
            '{}<br><span style="color:#8a8fa3;font-size:12px">applied {}</span>',
            obj.position.title,
            obj.created_at.strftime("%b %d, %Y"),
        )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("user", "position")
