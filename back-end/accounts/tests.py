import re
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

User = get_user_model()
PASSWORD = "Str0ng-pass-123"


class UserModelTests(TestCase):
    def test_new_user_is_tester_by_default(self):
        user = User.objects.create_user("Tina@Example.com", PASSWORD)
        self.assertEqual(user.email, "tina@example.com")
        self.assertTrue(user.is_tester)
        self.assertEqual(User.objects.testers().count(), 1)

    def test_superuser_is_admin(self):
        su = User.objects.create_superuser("root@example.com", PASSWORD)
        self.assertTrue(su.is_admin)
        self.assertEqual(list(User.objects.admins()), [su])


class AuthApiTests(TestCase):
    def setUp(self):
        cache.clear()  # reset rate limits
        self.client = APIClient()

    def signup(self, **overrides):
        data = {"first_name": "Tina", "last_name": "Test", "email": "tina@example.com", "country": "CA", "password": PASSWORD}
        data.update(overrides)
        return self.client.post("/api/auth/signup/", data, format="json")

    def link_from_email(self):
        """uid and token from the link in the last email sent."""
        body = mail.outbox[-1].body
        query = re.search(r"/verify-email\?uid=([\w-]+)&token=([\w-]+)", body)
        return {"uid": query.group(1), "token": query.group(2)}

    def login(self, email="tina@example.com", password=PASSWORD):
        return self.client.post("/api/auth/login/", {"email": email, "password": password}, format="json")

    def test_signup_sends_verification_email_and_no_token(self):
        res = self.signup()
        self.assertEqual(res.status_code, 201)
        self.assertNotIn("token", res.data)
        self.assertEqual(res.data["email"], "tina@example.com")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["tina@example.com"])
        self.assertIn("http://localhost:5173/verify-email?uid=", mail.outbox[0].body)
        self.assertFalse(User.objects.get(email="tina@example.com").email_verified)

    def test_signup_saves_country_and_requires_it(self):
        self.signup()
        self.assertEqual(User.objects.get(email="tina@example.com").country, "CA")
        for bad in ({"country": ""}, {"country": "ZZ"}):
            res = self.signup(email="other@example.com", **bad)
            self.assertEqual(res.status_code, 400)
            self.assertIn("country", res.data)
        res = self.client.post(
            "/api/auth/signup/",
            {"first_name": "A", "last_name": "B", "email": "x@example.com", "password": PASSWORD},
            format="json",
        )
        self.assertEqual(str(res.data["country"][0]), "Please choose your country / region.")

    def test_unverified_user_cannot_log_in(self):
        self.signup()
        res = self.login()
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.data["code"], "email_not_verified")
        self.assertNotIn("token", res.data)

    def test_verify_link_logs_in_and_works_once(self):
        self.signup()
        link = self.link_from_email()
        res = self.client.post("/api/auth/verify-email/", link, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertIn("token", res.data)
        self.assertTrue(res.data["user"]["email_verified"])
        self.assertEqual(self.login(email="TINA@example.com").status_code, 200)
        again = self.client.post("/api/auth/verify-email/", link, format="json")
        self.assertEqual(again.status_code, 400)
        self.assertEqual(again.data["code"], "invalid_link")

    def test_mail_server_down_does_not_break_signup(self):
        with mock.patch("accounts.emails._send", side_effect=TimeoutError("no route")):
            res = self.signup()
            self.assertEqual(res.status_code, 201)
            self.assertFalse(res.data["verification_sent"])
            resend = self.client.post("/api/auth/resend-verification/", {"email": "tina@example.com"})
            self.assertEqual(resend.status_code, 503)
        self.assertTrue(User.objects.filter(email="tina@example.com").exists())

    def test_bad_link(self):
        res = self.client.post("/api/auth/verify-email/", {"uid": "xx", "token": "nope"}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_resend_verification(self):
        self.signup()
        mail.outbox.clear()
        self.assertEqual(self.client.post("/api/auth/resend-verification/", {"email": "tina@example.com"}).status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        # unknown address: same answer, no email (doesn't reveal which emails have accounts)
        self.assertEqual(self.client.post("/api/auth/resend-verification/", {"email": "nobody@example.com"}).status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        # the new link works
        self.assertEqual(self.client.post("/api/auth/verify-email/", self.link_from_email(), format="json").status_code, 200)

    def test_signup_duplicate_email(self):
        self.signup()
        res = self.signup()
        self.assertEqual(res.status_code, 400)
        self.assertIn("email", res.data)

    def test_signup_weak_password(self):
        res = self.signup(password="123")
        self.assertEqual(res.status_code, 400)

    def test_wrong_password(self):
        User.objects.create_user("tina@example.com", PASSWORD, email_verified=True)
        self.assertEqual(self.login(password="wrong").status_code, 400)

    def verified_token(self):
        User.objects.create_user("tina@example.com", PASSWORD, first_name="Tina", email_verified=True)
        return self.login().data["token"]

    def test_profile_requires_login_and_updates(self):
        self.assertEqual(self.client.get("/api/profile/").status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.verified_token()}")
        res = self.client.patch("/api/profile/", {"phone": "+1 555 0100", "email": "x@y.com", "country": "BR"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["country"], "BR")
        self.assertEqual(self.client.patch("/api/profile/", {"country": "ZZ"}, format="json").status_code, 400)
        self.assertEqual(res.data["phone"], "+1 555 0100")
        self.assertEqual(res.data["email"], "tina@example.com")  # email is read-only

    def test_logout_invalidates_token(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.verified_token()}")
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/profile/").status_code, 401)

    @override_settings(GOOGLE_CLIENT_ID="test-client")
    def test_google_login_creates_user(self):
        fake = {"email": "g@example.com", "email_verified": True, "given_name": "Gina", "family_name": "G"}
        with mock.patch("accounts.social.google_id_token.verify_oauth2_token", return_value=fake):
            res = self.client.post("/api/auth/google/", {"credential": "abc"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["user"]["first_name"], "Gina")
        self.assertTrue(res.data["user"]["email_verified"])  # Google already verified the address

    def test_google_login_not_configured(self):
        res = self.client.post("/api/auth/google/", {"credential": "abc"}, format="json")
        self.assertEqual(res.status_code, 400)


class AdminPagesTests(TestCase):
    """/hookup/ is only for users with is_admin = True."""

    def setUp(self):
        self.admin = User.objects.create_user(email="boss@example.com", password="Admin-pass-123", is_admin=True)
        self.tester = User.objects.create_user(email="tester@example.com", password="Tester-pass-123")

    def test_admin_can_open_every_table(self):
        self.client.force_login(self.admin)
        for url in [
            "/hookup/",
            "/hookup/accounts/user/",
            "/hookup/accounts/user/add/",
            f"/hookup/accounts/user/{self.tester.pk}/change/",
            "/hookup/positions/position/",
            "/hookup/positions/position/add/",
            "/hookup/positions/application/",
            "/hookup/testimonials/testimonial/",
            "/hookup/testimonials/testimonial/add/",
            "/hookup/faqs/faq/",
            "/hookup/faqs/faq/add/",
            "/hookup/positions/application/add/",
            "/hookup/portal/project/",
            "/hookup/portal/project/add/",
            "/hookup/portal/task/",
            "/hookup/portal/task/add/",
            "/hookup/portal/trainingmodule/",
            "/hookup/portal/trainingcompletion/",
            "/hookup/contact/contactmessage/",
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_tester_is_sent_to_login(self):
        self.client.force_login(self.tester)
        self.assertEqual(self.client.get("/hookup/").status_code, 302)

    def test_login_form_checks_is_admin(self):
        ok = self.client.post("/hookup/login/", {"username": "boss@example.com", "password": "Admin-pass-123"})
        self.assertEqual(ok.status_code, 302)
        self.client.logout()
        bad = self.client.post("/hookup/login/", {"username": "tester@example.com", "password": "Tester-pass-123"})
        self.assertContains(bad, "not an admin")

    def test_admin_can_add_a_user(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            "/hookup/accounts/user/add/",
            {
                "email": "new@example.com",
                "first_name": "New",
                "last_name": "Person",
                "password1": "Some-strong-pass-9",
                "password2": "Some-strong-pass-9",
            },
        )
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context.get("errors"))
        self.assertTrue(User.objects.get(email="new@example.com").check_password("Some-strong-pass-9"))


@override_settings(
    EMAIL_BACKEND="config.mailgun_backend.MailgunBackend",
    MAILGUN_API_KEY="key-test",
    MAILGUN_DOMAIN="mg.example.com",
    MAILGUN_API_URL="https://api.mailgun.net",
)
class MailgunBackendTests(TestCase):
    def _send(self, status_code=200):
        from django.core.mail import send_mail

        response = mock.Mock(status_code=status_code, text="error text")
        with mock.patch("config.mailgun_backend.requests.post", return_value=response) as post:
            send_mail("Hi", "plain", "engivexlab <no-reply@mg.example.com>", ["a@b.com"], html_message="<b>hi</b>")
        return post

    def test_posts_to_mailgun_api(self):
        post = self._send()
        url = post.call_args.args[0]
        kwargs = post.call_args.kwargs
        self.assertEqual(url, "https://api.mailgun.net/v3/mg.example.com/messages")
        self.assertEqual(kwargs["auth"], ("api", "key-test"))
        self.assertEqual(kwargs["data"]["to"], ["a@b.com"])
        self.assertEqual(kwargs["data"]["text"], "plain")
        self.assertEqual(kwargs["data"]["html"], "<b>hi</b>")

    def test_inline_logo_is_sent_as_inline_file(self):
        from django.core.mail import EmailMultiAlternatives

        from config.mail import attach_logo

        msg = EmailMultiAlternatives("Hi", "plain", "a@mg.example.com", ["a@b.com"])
        msg.attach_alternative('<img src="cid:logo.png">', "text/html")
        attach_logo(msg)
        response = mock.Mock(status_code=200, text="")
        with mock.patch("config.mailgun_backend.requests.post", return_value=response) as post:
            msg.send()
        files = post.call_args.kwargs["files"]
        self.assertEqual(files[0][0], "inline")
        self.assertEqual(files[0][1][0], "logo.png")
        self.assertTrue(files[0][1][1].startswith(b"\x89PNG"))

    def test_api_error_raises(self):
        with self.assertRaises(RuntimeError):
            self._send(status_code=401)


class CountryListTests(TestCase):
    def test_front_end_list_matches(self):
        """front-end/src/config/countries.ts must list the same codes and names as accounts/countries.py."""
        from pathlib import Path

        from django.conf import settings

        from .countries import COUNTRIES

        ts = (Path(settings.BASE_DIR).parent / "front-end" / "src" / "config" / "countries.ts").read_text("utf-8")
        front = re.findall(r"""\[['"]([A-Z]{2})['"], (?:'([^']*)'|"([^"]*)")\]""", ts)
        self.assertEqual([(c, a or b) for c, a, b in front], COUNTRIES)


class HookedTests(TestCase):
    """Users page: "Hooked" checkbox, ticked by hand in the list. (The email checkboxes live on Applications.)"""

    def test_tick_in_list_and_filter(self):
        admin = User.objects.create_user("boss@example.com", PASSWORD, is_admin=True)
        tina = User.objects.create_user("tina@example.com", PASSWORD, email_verified=True)
        self.client.force_login(admin)
        page = self.client.get("/hookup/accounts/user/?q=tina").content.decode()
        self.assertIn('name="form-0-hooked"', page)
        self.assertNotIn("first_email_sent", page)
        self.assertNotIn("final_email_sent", page)
        res = self.client.post(
            "/hookup/accounts/user/?q=tina",
            {
                "form-TOTAL_FORMS": "1",
                "form-INITIAL_FORMS": "1",
                "form-0-id": str(tina.pk),
                "form-0-email_verified": "on",
                "form-0-hooked": "on",
                "_save": "Save",
            },
        )
        self.assertEqual(res.status_code, 302)
        tina.refresh_from_db()
        self.assertEqual((tina.hooked, tina.email_verified), (True, True))
        self.assertIn("tina@example.com", self.client.get("/hookup/accounts/user/?hooked__exact=1").content.decode())


class FakeCountryDB:
    """Stands in for the DB-IP file (the real one is downloaded on the server by update_geoip)."""

    TABLE = {"8.8.8.8": "US", "81.2.69.160": "GB", "2001:4860:4860::8888": "US"}

    def get(self, ip):
        code = self.TABLE.get(ip)
        return {"country": {"iso_code": code}} if code else None


class SignupLocationTests(TestCase):
    """IP address + country of new users (accounts/geoip.py)."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        patcher = mock.patch("accounts.geoip._open_reader", return_value=FakeCountryDB())
        patcher.start()
        self.addCleanup(patcher.stop)

    def signup(self, ip, country="CA", email="tina@example.com", **headers):
        data = {"first_name": "Tina", "last_name": "T", "email": email, "country": country, "password": PASSWORD}
        return self.client.post("/api/auth/signup/", data, format="json", HTTP_X_REAL_IP=ip, **headers)

    def test_signup_stores_ip_and_its_country(self):
        self.signup("81.2.69.160", country="GB")
        user = User.objects.get()
        self.assertEqual((user.signup_ip, user.signup_country), ("81.2.69.160", "GB"))

    def test_ipv6_and_unknown_and_local_addresses(self):
        self.signup("2001:4860:4860::8888", email="a@example.com")
        self.signup("203.0.113.9", email="b@example.com")  # not in the database
        self.signup("192.168.1.20", email="c@example.com")  # private network: no lookup
        got = dict(User.objects.values_list("email", "signup_country"))
        self.assertEqual(got, {"a@example.com": "US", "b@example.com": "", "c@example.com": ""})
        self.assertEqual(User.objects.get(email="c@example.com").signup_ip, "192.168.1.20")

    def test_forwarded_for_header_cannot_fake_the_ip(self):
        # nginx sets X-Real-IP to the real connecting address; X-Forwarded-For can be typed by anyone
        self.signup("81.2.69.160", HTTP_X_FORWARDED_FOR="8.8.8.8")
        self.assertEqual(User.objects.get().signup_ip, "81.2.69.160")

    @override_settings(TRUST_X_REAL_IP=False)
    def test_without_nginx_the_connection_address_is_used(self):
        self.signup("8.8.8.8")
        self.assertEqual(User.objects.get().signup_ip, "127.0.0.1")  # the test client's address

    def test_missing_database_still_signs_up(self):
        with mock.patch("accounts.geoip._open_reader", return_value=None):
            res = self.signup("8.8.8.8")
        self.assertEqual(res.status_code, 201)
        self.assertEqual((User.objects.get().signup_ip, User.objects.get().signup_country), ("8.8.8.8", ""))

    @override_settings(GOOGLE_CLIENT_ID="test-client")
    def test_first_google_login_counts_as_joining_later_logins_dont_change_it(self):
        fake = {"email": "g@example.com", "email_verified": True, "given_name": "Gina", "family_name": "G"}
        with mock.patch("accounts.social.google_id_token.verify_oauth2_token", return_value=fake):
            self.client.post("/api/auth/google/", {"credential": "abc"}, format="json", HTTP_X_REAL_IP="8.8.8.8")
            self.client.post("/api/auth/google/", {"credential": "abc"}, format="json", HTTP_X_REAL_IP="81.2.69.160")
        user = User.objects.get()
        self.assertEqual((user.signup_ip, user.signup_country), ("8.8.8.8", "US"))

    def test_admin_users_page_flags_a_different_country(self):
        self.signup("8.8.8.8", country="CA")  # chose Canada, joined from a US address
        admin = User.objects.create_user("boss@example.com", PASSWORD, is_admin=True)
        self.client.force_login(admin)
        page = self.client.get("/hookup/accounts/user/").content.decode()
        self.assertIn("⚠ US", page)
        user = User.objects.get(email="tina@example.com")
        page = self.client.get(f"/hookup/accounts/user/{user.pk}/change/").content.decode()
        self.assertIn("8.8.8.8", page)
        self.assertIn("not the chosen country (Canada)", page)
        self.assertIn("United States", page)

    def test_update_geoip_fills_in_countries_of_earlier_users(self):
        from io import StringIO

        from django.core.management import call_command

        User.objects.create_user("old@example.com", PASSWORD, signup_ip="81.2.69.160")
        out = StringIO()
        call_command("update_geoip", "--fill-only", stdout=out)
        self.assertEqual(User.objects.get().signup_country, "GB")
        self.assertIn("1 user(s)", out.getvalue())

    def test_update_geoip_refuses_a_broken_file(self):
        import tempfile

        from django.core.management import call_command
        from django.core.management.base import CommandError

        with tempfile.TemporaryDirectory() as folder, self.settings(GEOIP_DATABASE=f"{folder}/c.mmdb"):
            bad = f"{folder}/download.mmdb"
            with open(bad, "wb") as handle:
                handle.write(b"not a database")
            with self.assertRaisesMessage(CommandError, "not a valid IP database"):
                call_command("update_geoip", "--file", bad, stdout=mock.MagicMock())
            self.assertFalse(Path(folder, "c.mmdb").exists())  # nothing replaced
