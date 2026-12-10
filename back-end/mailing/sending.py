"""
Sending support emails (mailing/models.py → SupportEmail).

    send_test(email, user)   one copy to `user` (the admin), marked [TEST]; the email stays a draft
    start_sending(email)     sends to every recipient — in the background, so the admin page doesn't
                             wait; the email's status / counters update when it's done

Each recipient gets a personal copy with {name} filled in, the logo layout (templates/emails/
support_email.html + .txt), Reply-To = settings.SUPPORT_EMAIL and the email's attachments.

Email structure with attachments (so every mail app shows the logo inline AND the files as downloads):
    multipart/mixed
      multipart/related      text + HTML (multipart/alternative) and the logo
      file 1, file 2, ...
"""

import logging
import mimetypes
import threading

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.core.mail.message import SafeMIMEMultipart
from django.db import close_old_connections
from django.template.loader import render_to_string
from django.utils import timezone

from config.mail import attach_logo, email_context

from .formatting import render_message
from .models import SupportEmail

logger = logging.getLogger(__name__)


class MessageWithFiles(EmailMultiAlternatives):
    """An email whose logo stays inside the HTML part and whose files are attached around it.
    `files`: [(file name, bytes, content type)]. MailgunBackend reads `files` too."""

    def __init__(self, *args, files=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.files = list(files)

    def _create_message(self, msg):
        msg = super()._create_message(msg)  # text + HTML, wrapped with the logo (mixed_subtype "related")
        if not self.files:
            return msg
        outer = SafeMIMEMultipart(_subtype="mixed", encoding=self.encoding or settings.DEFAULT_CHARSET)
        outer.attach(msg)
        for filename, content, mimetype in self.files:
            if mimetype.startswith("text/") and isinstance(content, bytes):
                try:
                    content = content.decode()  # Django builds text parts from str
                except UnicodeDecodeError:
                    mimetype = "application/octet-stream"  # not UTF-8 text: send the bytes as they are
            outer.attach(self._create_attachment(filename, content, mimetype))
        return outer


def load_files(email: SupportEmail) -> list[tuple[str, bytes, str]]:
    """The email's attachments, read once (the same bytes go to every recipient)."""
    files = []
    for attachment in email.attachments.all():
        with attachment.file.open("rb") as handle:
            content = handle.read()
        name = attachment.display_name
        files.append((name, content, mimetypes.guess_type(name)[0] or "application/octet-stream"))
    return files


def build_message(email: SupportEmail, user, subject_prefix: str = "", files=None) -> EmailMultiAlternatives:
    name = user.first_name or "there"
    message_html, message_text = render_message(email.message, name)
    context = {**email_context(), "message_html": message_html, "message_text": message_text}
    msg = MessageWithFiles(
        subject=subject_prefix + email.subject.replace("{name}", name),
        body=render_to_string("emails/support_email.txt", context),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[user.email],
        reply_to=[settings.SUPPORT_EMAIL],
        files=load_files(email) if files is None else files,
    )
    msg.attach_alternative(render_to_string("emails/support_email.html", context), "text/html")
    attach_logo(msg)
    return msg


def send_test(email: SupportEmail, user) -> None:
    """Raises if the mail server refuses, so the admin page can show the reason."""
    build_message(email, user, subject_prefix="[TEST] ").send()


def start_sending(email: SupportEmail) -> int:
    """Mark as sending and send to all recipients. Returns how many people it goes to."""
    count = email.recipient_users().count()
    SupportEmail.objects.filter(pk=email.pk).update(status=SupportEmail.Status.SENDING)
    if settings.MAILING_SEND_NOW:
        _send_all(email.pk)
    else:
        threading.Thread(target=_send_all, args=(email.pk,), daemon=True).start()
    return count


def _send_all(email_id: int) -> None:
    try:
        email = SupportEmail.objects.get(pk=email_id)
        sent, failed = 0, []
        connection = get_connection()
        files = load_files(email)
        for user in email.recipient_users().iterator():
            try:
                connection.send_messages([build_message(email, user, files=files)])
                email.received_by.add(user)
                sent += 1
            except Exception:  # one bad address must not stop the others
                logger.exception("Support email %s: could not send to %s", email_id, user.email)
                failed.append(user.email)
        SupportEmail.objects.filter(pk=email_id).update(
            status=SupportEmail.Status.PARTLY if failed else SupportEmail.Status.SENT,
            sent_at=timezone.now(),
            sent_count=sent,
            failed_count=len(failed),
            failed_addresses="\n".join(failed),
        )
    finally:
        close_old_connections()
