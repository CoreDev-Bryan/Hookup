"""
Files for users (admin → Files for users → Shared files).

    SharedFile    a file you upload (an NDA, a guide, a dataset ...). Stored privately: it is never on the
                  public /media/ address.
    FileAccess    one person allowed to download one file, during a period you choose
                  (available_from .. available_until; empty "until" = no end). Each access has its own
                  link, e.g. https://engivexlab.com/files/tony-hoge/NDA_k7x2m9qa4f
                  The link only works for that person (they must be logged in as them), only during the
                  period, and not after you untick "active". Downloads are counted.

How a download works: the link opens a page on the website, which asks the API
(downloads/views.py). The API checks the person and the period, then gives a one-time address that is valid
for DOWNLOAD_URL_SECONDS; the browser downloads the file from there.
"""

import secrets
import string
from pathlib import Path

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.deconstruct import deconstructible
from django.utils.text import slugify

from mailing.models import PrivateStorage

DOWNLOAD_URL_SECONDS = 120
_ALPHABET = string.ascii_lowercase + string.digits


@deconstructible
class SharedFileStorage(PrivateStorage):
    """Private folder PRIVATE_FILES_ROOT/shared_files; admin links download through the admin page."""

    def __init__(self, subfolder="shared_files"):
        super().__init__(subfolder)

    def url(self, name):
        return reverse("admin:downloads_sharedfile_download", args=[name])


def new_token() -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(10))


def person_slug(user) -> str:
    """The name part of a link (just for reading; the token is what counts)."""
    return slugify(user.get_full_name()) or slugify(user.email.split("@")[0]) or f"user-{user.pk}"


class SharedFile(models.Model):
    title = models.CharField(max_length=120, help_text="Shown to the person, e.g. \"Non-disclosure agreement\".")
    link_name = models.SlugField(
        max_length=40,
        blank=True,
        help_text='Start of the link\'s file part, e.g. "NDA" gives …/NDA_k7x2m9qa4f. Empty = from the title.',
    )
    file = models.FileField(upload_to="%Y/%m/", storage=SharedFileStorage(), max_length=255)
    description = models.TextField(blank=True, help_text="Optional note shown on the download page.")
    file_name = models.CharField(
        max_length=200, blank=True, help_text="Name of the downloaded file. Filled in from the upload; you can change it afterwards."
    )
    size = models.PositiveBigIntegerField(default=0, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "shared file"

    def __str__(self):
        return self.title

    @property
    def download_name(self) -> str:
        """File name the person gets (as uploaded, not the storage's renamed copy)."""
        return self.file_name or Path(self.file.name).name

    @property
    def link_prefix(self) -> str:
        return self.link_name or slugify(self.title).replace("-", "_")[:40] or "file"

    def save(self, *args, **kwargs):
        new_upload = self.file and not self.file._committed
        if new_upload and (not self.file_name or self.pk):  # remember the upload's own name
            self.file_name = Path(self.file.name).name[:200]
        if self.file:
            try:
                self.size = self.file.size
            except FileNotFoundError:
                pass
        super().save(*args, **kwargs)


class FileAccess(models.Model):
    class State(models.TextChoices):
        OPEN = "open", "Can download now"
        NOT_YET = "not_yet", "Not yet (starts later)"
        ENDED = "ended", "Period ended"
        OFF = "off", "Switched off"

    shared_file = models.ForeignKey(SharedFile, on_delete=models.CASCADE, related_name="accesses")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="file_accesses")
    available_from = models.DateTimeField(default=timezone.now)
    available_until = models.DateTimeField(null=True, blank=True, help_text="Empty = no end.")
    is_active = models.BooleanField("active", default=True, help_text="Untick to stop the link at once.")
    token = models.CharField(max_length=16, unique=True, default=new_token, editable=False)
    person = models.SlugField(max_length=80, editable=False, help_text="Name part of the link.")
    download_count = models.PositiveIntegerField(default=0, editable=False)
    last_downloaded_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["shared_file", "user__email"]
        verbose_name = "access"
        verbose_name_plural = "who can download it"
        constraints = [models.UniqueConstraint(fields=["shared_file", "user"], name="one_access_per_person")]

    def __str__(self):
        return f"{self.user} → {self.shared_file}"

    def save(self, *args, **kwargs):
        if not self.person and self.user_id:
            self.person = person_slug(self.user)
        super().save(*args, **kwargs)

    def state(self, now=None) -> str:
        now = now or timezone.now()
        if not self.is_active:
            return self.State.OFF
        if now < self.available_from:
            return self.State.NOT_YET
        if self.available_until and now >= self.available_until:
            return self.State.ENDED
        return self.State.OPEN

    @property
    def path(self) -> str:
        """The link's path on the website, e.g. /files/tony-hoge/NDA_k7x2m9qa4f"""
        return f"/files/{self.person}/{self.shared_file.link_prefix}_{self.token}"

    @property
    def link(self) -> str:
        return settings.FRONTEND_URL.rstrip("/") + self.path
