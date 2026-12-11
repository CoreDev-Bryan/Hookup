"""
API for files shared with users (models.py explains the idea).

    GET  /api/files/                       my files (login required)
    GET  /api/files/<token>/               one file: title, size, period, whether it can be downloaded now
    POST /api/files/<token>/download/      a one-time download address (valid DOWNLOAD_URL_SECONDS)
    GET  /api/files/get/<signed>/          the file itself (no login: the signed address is the permission)

A token that belongs to someone else answers 403, an unknown one 404, outside the period 403 with the reason.
"""

from django.core import signing
from django.db.models import F
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import DOWNLOAD_URL_SECONDS, FileAccess

SALT = "downloads.file"


def _info(access: FileAccess) -> dict:
    f = access.shared_file
    return {
        "token": access.token,
        "path": access.path,
        "title": f.title,
        "description": f.description,
        "file_name": f.download_name,
        "size": f.size,
        "state": access.state(),
        "available_from": access.available_from,
        "available_until": access.available_until,
        "download_count": access.download_count,
    }


def _mine(request, token) -> FileAccess:
    access = get_object_or_404(FileAccess.objects.select_related("shared_file"), token=token)
    if access.user_id != request.user.pk:
        raise _Refused("This link belongs to another account. Log in with the account it was sent to.", "other_user")
    return access


class _Refused(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


REASONS = {
    FileAccess.State.NOT_YET: "This file can't be downloaded yet.",
    FileAccess.State.ENDED: "The download period for this file has ended.",
    FileAccess.State.OFF: "This link has been switched off.",
}


class MyFilesView(APIView):
    def get(self, request):
        accesses = FileAccess.objects.filter(user=request.user, is_active=True).select_related("shared_file")
        return Response([_info(a) for a in accesses])


class FileInfoView(APIView):
    def get(self, request, token):
        try:
            return Response(_info(_mine(request, token)))
        except _Refused as refused:
            return Response({"detail": str(refused), "code": refused.code}, status=status.HTTP_403_FORBIDDEN)


class StartDownloadView(APIView):
    def post(self, request, token):
        try:
            access = _mine(request, token)
        except _Refused as refused:
            return Response({"detail": str(refused), "code": refused.code}, status=status.HTTP_403_FORBIDDEN)
        state = access.state()
        if state != FileAccess.State.OPEN:
            return Response({"detail": REASONS[state], "code": state}, status=status.HTTP_403_FORBIDDEN)
        signed = signing.dumps({"a": access.pk, "u": request.user.pk}, salt=SALT, compress=True)
        return Response(
            {"url": reverse("file-get", args=[signed]), "expires_in": DOWNLOAD_URL_SECONDS, "file_name": access.shared_file.download_name}
        )


class GetFileView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, signed):
        try:
            data = signing.loads(signed, salt=SALT, max_age=DOWNLOAD_URL_SECONDS)
        except signing.BadSignature as error:  # also SignatureExpired
            raise Http404("This download address has expired. Open the link again.") from error
        access = FileAccess.objects.select_related("shared_file").filter(pk=data.get("a"), user_id=data.get("u")).first()
        if access is None or access.state() != FileAccess.State.OPEN:  # e.g. switched off meanwhile
            raise Http404("This file is not available.")
        try:
            handle = access.shared_file.file.open("rb")
        except FileNotFoundError as error:
            raise Http404("The file is missing on the server.") from error
        FileAccess.objects.filter(pk=access.pk).update(
            download_count=F("download_count") + 1, last_downloaded_at=timezone.now()
        )
        response = FileResponse(handle, as_attachment=True, filename=access.shared_file.download_name)
        response["Cache-Control"] = "private, no-store"
        return response
