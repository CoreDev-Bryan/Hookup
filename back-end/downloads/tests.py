import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import FileAccess, SharedFile

User = get_user_model()
PRIVATE = tempfile.mkdtemp(prefix="engivexlab-shared-")


@override_settings(PRIVATE_FILES_ROOT=PRIVATE, FRONTEND_URL="https://engivexlab.com")
class SharedFileTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(PRIVATE, ignore_errors=True)

    def setUp(self):
        self.tony = User.objects.create_user("tony@example.com", "Str0ng-pass-123", first_name="Tony", last_name="Hoge")
        self.bob = User.objects.create_user("bob@example.com", "Str0ng-pass-123")
        self.nda = SharedFile.objects.create(
            title="Non-disclosure agreement", link_name="NDA",
            file=SimpleUploadedFile("engivexlab NDA.pdf", b"%PDF nda"),
        )
        self.access = FileAccess.objects.create(shared_file=self.nda, user=self.tony)
        self.client = APIClient()
        self.client.force_authenticate(self.tony)
        self.base = f"/api/files/{self.access.token}/"

    def download(self, client=None):
        res = (client or self.client).post(self.base + "download/")
        if res.status_code != 200:
            return res
        return APIClient().get(res.data["url"])  # the browser follows the one-time address (no login header)

    def test_personal_link(self):
        self.assertEqual(len(self.access.token), 10)
        self.assertEqual(self.access.link, f"https://engivexlab.com/files/tony-hoge/NDA_{self.access.token}")
        self.assertEqual(self.nda.size, 8)

    def test_owner_downloads_and_it_is_counted(self):
        info = self.client.get(self.base).data
        self.assertEqual((info["title"], info["file_name"], info["state"]), ("Non-disclosure agreement", "engivexlab NDA.pdf", "open"))
        res = self.download()
        self.assertEqual(res.status_code, 200)
        self.assertEqual(b"".join(res.streaming_content), b"%PDF nda")
        self.assertIn("attachment", res["Content-Disposition"])
        self.access.refresh_from_db()
        self.assertEqual(self.access.download_count, 1)
        self.assertIsNotNone(self.access.last_downloaded_at)
        self.assertEqual([f["title"] for f in self.client.get("/api/files/").data], ["Non-disclosure agreement"])

    def test_other_people_and_visitors_cannot(self):
        other = APIClient()
        other.force_authenticate(self.bob)
        self.assertEqual(other.get(self.base).status_code, 403)
        self.assertEqual(other.post(self.base + "download/").data["code"], "other_user")
        self.assertEqual(APIClient().get(self.base).status_code, 401)  # not logged in
        self.assertEqual(self.client.get("/api/files/aaaaaaaaaa/").status_code, 404)
        self.assertEqual(other.get("/api/files/").data, [])

    def test_only_during_the_period_and_while_active(self):
        now = timezone.now()
        FileAccess.objects.filter(pk=self.access.pk).update(available_from=now + timedelta(days=1))
        self.assertEqual(self.download().data["code"], "not_yet")
        FileAccess.objects.filter(pk=self.access.pk).update(available_from=now - timedelta(days=2), available_until=now - timedelta(minutes=1))
        self.assertEqual(self.download().data["code"], "ended")
        FileAccess.objects.filter(pk=self.access.pk).update(available_until=None, is_active=False)
        self.assertEqual(self.download().data["code"], "off")

    def test_download_address_expires_and_respects_switch_off(self):
        url = self.client.post(self.base + "download/").data["url"]
        self.assertEqual(APIClient().get(url + "x").status_code, 404)  # tampered
        FileAccess.objects.filter(pk=self.access.pk).update(is_active=False)
        self.assertEqual(APIClient().get(url).status_code, 404)  # switched off after the address was given
        with self.settings():
            from unittest import mock

            FileAccess.objects.filter(pk=self.access.pk).update(is_active=True)
            later = timezone.now() + timedelta(minutes=5)
            with mock.patch("django.core.signing.time.time", return_value=later.timestamp()):
                self.assertEqual(APIClient().get(url).status_code, 404)  # older than 2 minutes

    def test_file_is_private(self):
        self.assertTrue(self.nda.file.path.startswith(PRIVATE))
        self.assertTrue(self.nda.file.url.startswith("/hookup/downloads/sharedfile/download/"))


@override_settings(PRIVATE_FILES_ROOT=PRIVATE)
class AdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("boss@example.com", "Admin-pass-123", is_admin=True)
        self.tony = User.objects.create_user("tony@example.com", "Str0ng-pass-123", first_name="Tony")
        self.client.force_login(self.admin)

    def test_upload_and_give_access_on_one_page(self):
        until = (timezone.now() + timedelta(days=3)).strftime("%Y-%m-%d")
        res = self.client.post(
            "/hookup/downloads/sharedfile/add/",
            {
                "title": "NDA", "link_name": "NDA", "description": "",
                "file": SimpleUploadedFile("nda.pdf", b"%PDF"),
                "accesses-TOTAL_FORMS": "1", "accesses-INITIAL_FORMS": "0",
                "accesses-MIN_NUM_FORMS": "0", "accesses-MAX_NUM_FORMS": "1000",
                "accesses-0-user": self.tony.pk,
                "accesses-0-available_from_0": "2020-01-01", "accesses-0-available_from_1": "00:00:00",
                "accesses-0-available_until_0": until, "accesses-0-available_until_1": "12:00:00",
                "accesses-0-is_active": "on",
            },
        )
        self.assertEqual(res.status_code, 302, res.content[:3000])
        access = FileAccess.objects.get()
        self.assertEqual((access.user, access.state()), (self.tony, "open"))
        page = self.client.get(f"/hookup/downloads/sharedfile/{access.shared_file_id}/change/").content.decode()
        self.assertIn(access.path, page)
        self.assertIn("Can download now", page)
        listing = self.client.get("/hookup/downloads/fileaccess/?state=open").content.decode()
        self.assertIn("tony@example.com", listing)
        res = self.client.post("/hookup/downloads/fileaccess/", {"action": "switch_off", "_selected_action": [access.pk]})
        self.assertEqual(res.status_code, 302)
        self.assertFalse(FileAccess.objects.get().is_active)
