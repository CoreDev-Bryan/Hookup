"""
Admin → Files for users.

Shared files   upload a file, then add people in "Who can download it": the person, from / until
               (empty "until" = no end) and "active". Save, and each person's personal link appears in the
               table (Copy button) — send it to them, e.g. in a support email. The link only works for that
               person, while logged in, during their period.
All accesses   every person × file in one list: filter by file or by "Can download now / Not yet / Ended",
               see downloads, switch links off in bulk.
"""

from datetime import timedelta

from django.contrib import admin, messages
from django.http import FileResponse, Http404
from django.template.defaultfilters import filesizeformat
from django.urls import path
from django.utils import timezone
from django.utils.html import format_html

from config.admin_site import AdminOnlyInlineMixin, AdminOnlyModelAdmin, admin_site

from .models import FileAccess, SharedFile

DEFAULT_DAYS = 14  # "available until" suggested for a new person (you can change or empty it)

STATE_COLORS = {"open": "#15803d", "not_yet": "#b45309", "ended": "#64748b", "off": "#b91c1c"}


def link_html(access):
    if not access or not access.pk:
        return "Save to get the link."
    return format_html(
        '<code style="font-size:12px">{}</code> '
        '<button type="button" class="button" style="padding:2px 8px;margin-left:4px" '
        "onclick=\"navigator.clipboard.writeText('{}');this.textContent='Copied';\">Copy</button>",
        access.link,
        access.link,
    )


def state_html(access):
    if not access or not access.pk:
        return "-"
    state = access.state()
    return format_html(
        '<b style="color:{}">{}</b>', STATE_COLORS[state], FileAccess.State(state).label
    )


class FileAccessInline(AdminOnlyInlineMixin, admin.TabularInline):
    model = FileAccess
    extra = 1
    autocomplete_fields = ("user",)
    fields = ("user", "available_from", "available_until", "is_active", "state_now", "personal_link", "downloads")
    readonly_fields = ("state_now", "personal_link", "downloads")

    def has_add_permission(self, request, obj=None):
        return admin_site.has_permission(request)

    def has_delete_permission(self, request, obj=None):
        return admin_site.has_permission(request)

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        form = formset.form
        form.base_fields["available_until"].initial = lambda: timezone.now() + timedelta(days=DEFAULT_DAYS)
        return formset

    @admin.display(description="Now")
    def state_now(self, obj):
        return state_html(obj)

    @admin.display(description="Personal link")
    def personal_link(self, obj):
        return link_html(obj)

    @admin.display(description="Downloads")
    def downloads(self, obj):
        if not obj or not obj.pk:
            return "-"
        if not obj.download_count:
            return "0"
        return f"{obj.download_count} (last {timezone.localtime(obj.last_downloaded_at):%b %d, %H:%M})"


@admin.register(SharedFile, site=admin_site)
class SharedFileAdmin(AdminOnlyModelAdmin):
    list_display = ("title", "download_name_col", "size_col", "people", "can_download_now", "created_at")
    search_fields = ("title", "description", "accesses__user__email")
    fields = ("title", "link_name", "file", "file_name", "description", "size_col", "created_at")
    readonly_fields = ("size_col", "created_at")
    inlines = [FileAccessInline]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("accesses")

    @admin.display(description="File")
    def download_name_col(self, obj):
        return obj.download_name

    @admin.display(description="Size")
    def size_col(self, obj):
        return filesizeformat(obj.size) if obj and obj.pk else "-"

    @admin.display(description="People")
    def people(self, obj):
        return len(obj.accesses.all())

    @admin.display(description="Can download now")
    def can_download_now(self, obj):
        now = timezone.now()
        return sum(1 for a in obj.accesses.all() if a.state(now) == FileAccess.State.OPEN)

    def get_urls(self):
        download = self.admin_site.admin_view(self.download_file)
        return [path("download/<path:name>", download, name="downloads_sharedfile_download"), *super().get_urls()]

    def download_file(self, request, name):
        """For admins (the file link on this page). Doesn't count as the person's download."""
        shared = SharedFile.objects.filter(file=name).first()
        if shared is None or not self.has_view_permission(request):
            raise Http404("No such file.")
        try:
            return FileResponse(shared.file.open("rb"), as_attachment=True, filename=shared.download_name)
        except FileNotFoundError as error:
            raise Http404("The file is missing on the server.") from error


class StateFilter(admin.SimpleListFilter):
    title = "now"
    parameter_name = "state"

    def lookups(self, request, model_admin):
        return FileAccess.State.choices

    def queryset(self, request, queryset):
        now = timezone.now()
        value = self.value()
        if value == "off":
            return queryset.filter(is_active=False)
        active = queryset.filter(is_active=True)
        if value == "not_yet":
            return active.filter(available_from__gt=now)
        if value == "ended":
            return active.filter(available_until__lte=now)
        if value == "open":
            return active.filter(available_from__lte=now).exclude(available_until__lte=now)
        return queryset


@admin.register(FileAccess, site=admin_site)
class FileAccessAdmin(AdminOnlyModelAdmin):
    list_display = ("user", "shared_file", "available_from", "available_until", "state_now", "download_count",
                    "last_downloaded_at", "is_active")
    list_editable = ("is_active",)
    list_filter = (StateFilter, "shared_file")
    search_fields = ("user__email", "user__first_name", "user__last_name", "shared_file__title", "token")
    autocomplete_fields = ("user", "shared_file")
    fields = ("shared_file", "user", "available_from", "available_until", "is_active", "state_now", "personal_link",
              "download_count", "last_downloaded_at", "created_at")
    readonly_fields = ("state_now", "personal_link", "download_count", "last_downloaded_at", "created_at")
    actions = ("switch_off", "extend_week")

    @admin.display(description="Now")
    def state_now(self, obj):
        return state_html(obj)

    @admin.display(description="Personal link")
    def personal_link(self, obj):
        return link_html(obj)

    @admin.action(description="Switch the selected links off")
    def switch_off(self, request, queryset):
        count = queryset.update(is_active=False)
        self.message_user(request, f"{count} link(s) switched off.", messages.SUCCESS)

    @admin.action(description="Extend by 7 days (from the end, or from now if it already ended)")
    def extend_week(self, request, queryset):
        now = timezone.now()
        for access in queryset:
            start = access.available_until if access.available_until and access.available_until > now else now
            access.available_until = start + timedelta(days=7)
            access.save(update_fields=["available_until"])
        self.message_user(request, f"{queryset.count()} access(es) extended by 7 days.", messages.SUCCESS)
