"""
Admin page for users (testers and admins). All database fields are shown.

  is_admin   = can open these admin pages (and is an admin on the site)
  is_active  = uncheck to block an account without deleting it
  email_verified = ticked when the user clicked the link in the sign-up email (tick it by hand to skip that)
  Password   = stored hashed; use the "change password" link on a user's page.
  is_staff / is_superuser / groups / permissions are Django's own fields; the
  website doesn't use them (access is decided by is_admin).

"Hooked": your own checkbox — tick it straight in the Users list, then press Save at the bottom
(or on a user's page under "Emails"). Its filter is on the right. ("First email sent" / "Final email
sent" are on the Applications page, one per application.)

Support emails per user (admin → Emails to users): the list has "Emails" (how many support emails
the person got; click the number to see them) and "Last email", both sortable, plus the filter
"Emails received". Each user's page lists the emails they got. Counted from SupportEmail.received_by:
only emails sent to everyone in the list ("Save and send to all recipients"), not tests or the
sign-up verification email.
"""

from django.contrib import admin
from django.db.models import Count, Max
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from django.utils.html import format_html, format_html_join

from config.admin_site import AdminOnlyModelAdmin, admin_site

from .models import User


class UserAddForm(UserCreationForm):
    class Meta:
        model = User
        fields = ("email", "first_name", "last_name", "country", "is_admin", "email_verified")


class UserEditForm(UserChangeForm):
    class Meta:
        model = User
        fields = "__all__"


HISTORY_LIMIT = 20  # emails listed on a user's page


class EmailsReceivedFilter(admin.SimpleListFilter):
    title = "emails received"
    parameter_name = "emails"

    def lookups(self, request, model_admin):
        return (("0", "None yet"), ("1+", "At least one"), ("5+", "5 or more"))

    def queryset(self, request, queryset):
        if self.value() == "0":
            return queryset.filter(emails_received=0)
        if self.value() == "1+":
            return queryset.filter(emails_received__gte=1)
        if self.value() == "5+":
            return queryset.filter(emails_received__gte=5)
        return queryset


@admin.register(User, site=admin_site)
class UserAdmin(AdminOnlyModelAdmin, DjangoUserAdmin):
    form = UserEditForm
    add_form = UserAddForm

    list_display = (
        "email",
        "full_name",
        "country",
        "signed_up_from",
        "email_verified",
        "is_active",
        "hooked",
        "emails_received_link",
        "last_email",
        "joined",
    )
    list_editable = ("email_verified", "hooked")
    list_filter = (
        "is_admin",
        "email_verified",
        "is_active",
        "hooked",
        EmailsReceivedFilter,
        "country",
        "signup_country",
    )
    search_fields = ("email", "first_name", "last_name", "phone", "signup_ip")
    ordering = ("email",)
    readonly_fields = ("date_joined", "last_login", "emails_history", "signup_ip", "signup_country_note")

    fieldsets = (
        ("Login", {"fields": ("email", "password")}),
        ("Name and country", {"fields": ("first_name", "last_name", "country")}),
        ("Role and status", {"fields": ("is_admin", "email_verified", "is_active")}),
        ("Profile", {"fields": ("identity", "address", "phone", "linkedin_url", "website", "photo")}),
        ("Dates", {"fields": ("date_joined", "last_login")}),
        (
            "Signed up from",
            {
                "fields": ("signup_ip", "signup_country_note"),
                "description": "Recorded once, when the account was created. Country from the IP address "
                "(IP Geolocation by DB-IP); VPNs and travel can make it differ from the chosen country.",
            },
        ),
        ("Emails", {"fields": ("hooked", "emails_history")}),
        (
            "Django permissions (not used by the website)",
            {"classes": ("collapse",), "fields": ("is_staff", "is_superuser", "groups", "user_permissions")},
        ),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "first_name", "last_name", "country", "is_admin", "email_verified", "password1", "password2"),
            },
        ),
    )

    actions = ["write_email"]

    @admin.display(description="Signed up from", ordering="signup_country")
    def signed_up_from(self, obj):
        """IP country (+ IP on hover); ⚠ when it isn't the country the person chose."""
        if not obj.signup_ip:
            return "-"
        country = obj.signup_country or "?"
        if obj.signup_country and obj.country and obj.signup_country != obj.country:
            return format_html(
                '<span title="{} · chose {}" style="color:#b45309">⚠ {}</span>', obj.signup_ip, obj.country, country
            )
        return format_html('<span title="{}">{}</span>', obj.signup_ip, country)

    @admin.display(description="Sign-up country (from IP)")
    def signup_country_note(self, obj):
        if not obj or not obj.signup_ip:
            return "-"
        if not obj.signup_country:
            return "Unknown (local address, or the country database wasn't downloaded yet: manage.py update_geoip)"
        name = obj.get_signup_country_display()
        if obj.country and obj.country != obj.signup_country:
            return format_html("{} — <b style='color:#b45309'>not the chosen country ({})</b>", name, obj.get_country_display())
        return name

    @admin.action(description="Write an email to the selected users")
    def write_email(self, request, queryset):
        """Opens a new support email (Emails to users) with these users as recipients."""
        ids = ",".join(str(pk) for pk in queryset.values_list("pk", flat=True))
        url = reverse("admin:mailing_supportemail_add")
        return HttpResponseRedirect(f"{url}?audience=selected&recipients={ids}")

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(
                emails_received=Count("received_support_emails", distinct=True),
                last_email_at=Max("received_support_emails__sent_at"),
            )
        )

    @staticmethod
    def _emails_url(user):
        return f"{reverse('admin:mailing_supportemail_changelist')}?received_by__id__exact={user.pk}"

    @admin.display(description="Joined", ordering="date_joined")
    def joined(self, obj):
        return obj.date_joined.strftime("%b %d, %Y")

    @admin.display(description="Name", ordering="first_name")
    def full_name(self, obj):
        name = f"{obj.first_name} {obj.last_name}".strip() or "-"
        if obj.is_admin:  # admins get a small tag; everyone else is a tester
            return format_html('{}<br><span style="color:#4f35e6;font-size:11px;font-weight:bold">ADMIN</span>', name)
        return name

    @admin.display(description="Emails", ordering="emails_received")
    def emails_received_link(self, obj):
        if not obj.emails_received:
            return "0"
        return format_html('<a href="{}">{}</a>', self._emails_url(obj), obj.emails_received)

    @admin.display(description="Last email", ordering="last_email_at")
    def last_email(self, obj):
        return obj.last_email_at.strftime("%b %d, %Y") if obj.last_email_at else "-"

    @admin.display(description="Emails received")
    def emails_history(self, obj):
        if not obj or not obj.pk:
            return "-"
        emails = obj.received_support_emails.order_by("-sent_at")
        total = emails.count()
        if total == 0:
            return "No support emails yet."
        rows = format_html_join(
            "",
            '<tr><td style="padding:4px 16px 4px 0;white-space:nowrap">{}</td><td style="padding:4px 0"><a href="{}">{}</a></td></tr>',
            (
                (
                    e.sent_at.strftime("%b %d, %Y") if e.sent_at else "-",
                    reverse("admin:mailing_supportemail_change", args=[e.pk]),
                    e.subject,
                )
                for e in emails[:HISTORY_LIMIT]
            ),
        )
        more = format_html(' · <a href="{}">see all</a>', self._emails_url(obj)) if total > HISTORY_LIMIT else ""
        return format_html(
            '<strong>{} email{}</strong>{}<table style="margin-top:6px">{}</table>',
            total,
            "" if total == 1 else "s",
            more,
            rows,
        )

