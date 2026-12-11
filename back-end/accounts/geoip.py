"""
Where a new user signed up from: their IP address and the country of that IP.

    client_ip(request)        the visitor's IP. Behind nginx it comes from X-Real-IP, which nginx itself
                              sets to the connecting address (deploy/nginx.conf → `include proxy_params`),
                              so visitors can't fake it. Without nginx (runserver) it's REMOTE_ADDR.
    country_for(ip)           two-letter country code ("US"), or "" when unknown (private/local IPs,
                              or the country database isn't downloaded yet)
    record_signup(user, request)  stores both on the user (User.signup_ip / signup_country)

The country comes from a local database file, so no outside service is asked at sign-up:
DB-IP "IP to Country Lite" (free, updated monthly, CC BY 4.0 — "IP Geolocation by DB-IP",
https://db-ip.com). Download / refresh it with `python manage.py update_geoip` (it also fills in the
country for users who signed up before the file was there). File: settings.GEOIP_DATABASE.
"""

from __future__ import annotations

import ipaddress
import logging
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

_reader = None
_reader_key = None  # (path, modified time): reopen the file after update_geoip replaced it


def database_path() -> Path:
    return Path(settings.GEOIP_DATABASE)


def _open_reader():
    global _reader, _reader_key
    path = database_path()
    try:
        key = (str(path), path.stat().st_mtime)
    except FileNotFoundError:
        return None
    if key != _reader_key:
        try:
            import maxminddb

            _reader, _reader_key = maxminddb.open_database(str(path)), key
        except Exception:  # broken / half-downloaded file: no country rather than a failed sign-up
            logger.exception("Could not open the IP country database %s", path)
            _reader, _reader_key = None, key
    return _reader


def _valid_ip(value: str) -> str:
    try:
        return str(ipaddress.ip_address((value or "").strip()))
    except ValueError:
        return ""


def client_ip(request) -> str:
    """The visitor's IP address ("" if it can't be told)."""
    meta = request.META
    if settings.TRUST_X_REAL_IP:
        ip = _valid_ip(meta.get("HTTP_X_REAL_IP", ""))
        if ip:
            return ip
    return _valid_ip(meta.get("REMOTE_ADDR", ""))


def country_for(ip: str) -> str:
    """Two-letter country code for a public IP address, "" when unknown."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ""
    if not address.is_global:  # 127.0.0.1, 192.168.x.x, ... (e.g. testing on your own PC)
        return ""
    reader = _open_reader()
    if reader is None:
        return ""
    try:
        record = reader.get(str(address)) or {}
    except Exception:
        logger.exception("IP country lookup failed for %s", ip)
        return ""
    code = ((record.get("country") or {}).get("iso_code") or "").upper()
    return code if len(code) == 2 else ""


def record_signup(user, request) -> None:
    """Remember where this new account was created (called once, when the user joins)."""
    ip = client_ip(request)
    user.signup_ip = ip or None
    user.signup_country = country_for(ip) if ip else ""
    user.save(update_fields=["signup_ip", "signup_country"])
