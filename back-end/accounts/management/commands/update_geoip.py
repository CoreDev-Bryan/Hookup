"""
Download (or refresh) the IP -> country database used for new users' "Signed up from" country.

    python manage.py update_geoip                  # this month's DB-IP "IP to Country Lite" (~8 MB)
    python manage.py update_geoip --file x.mmdb    # use a file you downloaded yourself (.mmdb or .mmdb.gz)
    python manage.py update_geoip --fill-only      # just fill in missing countries with the current file

Free database by DB-IP (https://db-ip.com, CC BY 4.0 — "IP Geolocation by DB-IP"), updated monthly;
run this once a month or so (e.g. from cron). No account or key needed.
After installing it, users who already have a sign-up IP but no country get their country filled in.
"""

import gzip
import shutil
import tempfile
from datetime import date
from pathlib import Path

import requests
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from accounts import geoip

URL = "https://download.db-ip.com/free/dbip-country-lite-{month}.mmdb.gz"
HEADERS = {"User-Agent": "engivexlab-geoip/1.0"}


def months_to_try(today: date) -> list[str]:
    """This month first; early in a month the new file may not be out yet, so then last month."""
    previous = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1)
    return [f"{today:%Y-%m}", f"{previous:%Y-%m}"]


class Command(BaseCommand):
    help = "Download the IP -> country database (DB-IP Lite) and fill in missing sign-up countries."

    def add_arguments(self, parser):
        parser.add_argument("--file", help="A .mmdb or .mmdb.gz file to install instead of downloading.")
        parser.add_argument("--fill-only", action="store_true", help="Don't download; only fill in countries.")

    def handle(self, *args, **opt):
        if not opt["fill_only"]:
            source = Path(opt["file"]) if opt["file"] else self.download()
            self.install(source)
        self.fill()

    def download(self) -> Path:
        target = Path(tempfile.mkdtemp(prefix="geoip-")) / "country.mmdb.gz"
        for month in months_to_try(date.today()):
            url = URL.format(month=month)
            try:
                with requests.get(url, headers=HEADERS, timeout=60, stream=True) as response:
                    if response.status_code == 404:
                        continue
                    response.raise_for_status()
                    with open(target, "wb") as out:
                        for chunk in response.iter_content(1 << 16):
                            out.write(chunk)
                self.stdout.write(f"Downloaded {url}")
                return target
            except requests.RequestException as error:
                raise CommandError(f"Could not download {url}: {error}") from error
        raise CommandError("No database file found for this or last month at download.db-ip.com.")

    def install(self, source: Path) -> None:
        if not source.exists():
            raise CommandError(f"{source} does not exist.")
        destination = geoip.database_path()
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = destination.with_suffix(".part")
        opener = gzip.open if source.suffix == ".gz" else open
        with opener(source, "rb") as src, open(partial, "wb") as out:
            shutil.copyfileobj(src, out)
        try:
            import maxminddb

            with maxminddb.open_database(str(partial)) as reader:
                kind = reader.metadata().database_type
        except Exception as error:
            partial.unlink(missing_ok=True)
            raise CommandError(f"That file is not a valid IP database: {error}") from error
        partial.replace(destination)  # swap in one step: sign-ups never see a half-written file
        size = destination.stat().st_size / 1_000_000
        self.stdout.write(self.style.SUCCESS(f"Installed {kind} ({size:.1f} MB) at {destination}"))

    def fill(self) -> None:
        users = get_user_model().objects.filter(signup_ip__isnull=False, signup_country="")
        filled = 0
        for user in users.only("pk", "signup_ip"):
            code = geoip.country_for(user.signup_ip)
            if code:
                type(user).objects.filter(pk=user.pk).update(signup_country=code)
                filled += 1
        self.stdout.write(f"Filled in the sign-up country of {filled} user(s).")
