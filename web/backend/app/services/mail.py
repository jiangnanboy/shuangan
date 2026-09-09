"""Optional SMTP outbound mail for password-reset links.

The console works without any mail server: when ``SHUANG_CONSOLE_SMTP_HOST`` is
not configured ``send_mail`` raises ``MailUnavailable`` and callers fall back to
the admin-generated-link flow (members page). With SMTP configured, reset links
are emailed to the user directly.
"""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

from app.core.config import Settings


class MailUnavailable(RuntimeError):
    """Raised when outbound mail is not configured / cannot be delivered."""


def reset_email_text(reset_url: str, expires_hours: int) -> str:
    return (
        "你好，\n\n"
        "有人请求重置你的 ShuangAn Console 密码。请在 "
        f"{expires_hours} 小时内打开以下链接设置新密码：\n\n"
        f"{reset_url}\n\n"
        "如果这不是你的操作，请忽略本邮件，你的密码不会改变。\n"
    )


def send_mail(settings: Settings, *, to: str, subject: str, text: str) -> None:
    """Send one plain-text e-mail; raises :class:`MailUnavailable` otherwise."""
    if not settings.smtp_configured:
        raise MailUnavailable("SMTP is not configured")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from_email
    msg["To"] = to
    msg.set_content(text)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_use_tls:
                server.starttls()
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(msg)
    except Exception as exc:  # network / auth / DNS errors
        raise MailUnavailable(f"SMTP delivery failed: {exc}") from exc
