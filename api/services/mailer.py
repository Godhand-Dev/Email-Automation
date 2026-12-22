import os
import re
import smtplib
import socket
import ssl
import time
from email.message import EmailMessage
from typing import Any, Dict, List, Optional, Sequence, Tuple


def _parse_ports(raw_ports: str) -> List[int]:
    ports: List[int] = []
    for item in raw_ports.split(","):
        item = item.strip()
        if item.isdigit():
            ports.append(int(item))
    return ports or [465, 587]


def get_smtp_config() -> Dict[str, Any]:
    return {
        "server": os.getenv("SMTP_SERVER", "smtp.gmail.com").strip(),
        "ports": _parse_ports(os.getenv("SMTP_PORTS", "465,587")),
        "sender_mail": os.getenv("SENDER_MAIL", "").strip(),
        "sender_password": os.getenv("SENDER_PASSWORD", "").strip(),
        "sender_name": os.getenv("SENDER_NAME", "").strip(),
        "retry_delay": float(os.getenv("RETRY_DELAY_SECONDS", "2")),
    }


def _open_smtp_connection(
    smtp_server: str,
    smtp_port: int,
    timeout: int = 15,
) -> smtplib.SMTP:
    """Opens a TLS/SSL SMTP connection without logging in yet."""
    context = ssl.create_default_context()
    if smtp_port == 465:
        return smtplib.SMTP_SSL(smtp_server, smtp_port, timeout=timeout, context=context)

    server = smtplib.SMTP(smtp_server, smtp_port, timeout=timeout)
    server.ehlo()
    server.starttls(context=context)
    server.ehlo()
    return server


def find_working_smtp_port(
    smtp_server: str,
    ports: Sequence[int] = (465, 587),
    timeout: int = 10,
) -> Tuple[Optional[int], List[str]]:
    """Tests each configured SMTP port and returns the first reachable one."""
    errors: List[str] = []
    for port in ports:
        try:
            with _open_smtp_connection(smtp_server, port, timeout=timeout):
                return port, errors
        except (
            smtplib.SMTPException,
            socket.gaierror,
            socket.timeout,
            ConnectionError,
            OSError,
        ) as err:
            errors.append(f"Port {port}: {err}")
    return None, errors


def _strip_html_to_text(html: str) -> str:
    text = re.sub(r"<style.*?</style>", "", html, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<script.*?</script>", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p>|</tr>|</div>|</h[1-6]>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() or "Please enable HTML to view this email."


def render_merge_fields(html_template: str, recipient: Dict[str, Any]) -> str:
    """Replaces {{name}} and any extra CSV merge fields like {{company}}."""
    raw_name = (recipient.get("name") or "").strip()
    display_name = raw_name.title() if raw_name else "Friend"

    rendered = re.sub(r"\{\{\s*name\s*\}\}", display_name, html_template, flags=re.IGNORECASE)
    rendered = re.sub(r"\{\{\s*email\s*\}\}", recipient.get("email", ""), rendered, flags=re.IGNORECASE)

    extra_fields = recipient.get("fields") or {}
    for key, val in extra_fields.items():
        pattern = r"\{\{\s*" + re.escape(str(key)) + r"\s*\}\}"
        rendered = re.sub(pattern, str(val), rendered, flags=re.IGNORECASE)

    return rendered


def build_email_message(
    sender_mail: str,
    sender_name: str,
    receiver_mail: str,
    subject: str,
    html_body: str,
) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = f"{sender_name} <{sender_mail}>" if sender_name else sender_mail
    msg["To"] = receiver_mail
    msg["Subject"] = subject
    msg.set_content(_strip_html_to_text(html_body))
    msg.add_alternative(html_body, subtype="html")
    return msg


def send_batch_emails(
    recipients: List[Dict[str, Any]],
    subject: str,
    html_template: str,
) -> Dict[str, Any]:
    """
    Sends HTML emails to a list of recipients, reusing a single SMTP session
    for speed while falling back between configured ports (465/587).
    """
    cfg = get_smtp_config()
    if not cfg["sender_mail"] or not cfg["sender_password"]:
        raise RuntimeError(
            "SMTP credentials (SENDER_MAIL / SENDER_PASSWORD) are not configured on the server."
        )

    active_port, port_errors = find_working_smtp_port(cfg["server"], cfg["ports"], timeout=10)
    if active_port is None:
        raise RuntimeError(
            f"Could not connect to SMTP server {cfg['server']} on ports {cfg['ports']}. "
            + " | ".join(port_errors)
        )

    sent: List[str] = []
    failed: List[Dict[str, str]] = []
    server: Optional[smtplib.SMTP] = None

    def connect() -> smtplib.SMTP:
        conn = _open_smtp_connection(cfg["server"], active_port, timeout=20)
        conn.login(cfg["sender_mail"], cfg["sender_password"])
        return conn

    try:
        server = connect()
    except smtplib.SMTPAuthenticationError as exc:
        raise RuntimeError(
            "SMTP authentication failed. Verify SENDER_MAIL and use a valid App Password for SENDER_PASSWORD."
        ) from exc
    except Exception as exc:
        raise RuntimeError(f"SMTP login failed on port {active_port}: {exc}") from exc

    try:
        for recipient in recipients:
            email = recipient["email"]
            personalized_html = render_merge_fields(html_template, recipient)
            msg = build_email_message(
                sender_mail=cfg["sender_mail"],
                sender_name=cfg["sender_name"],
                receiver_mail=email,
                subject=subject,
                html_body=personalized_html,
            )

            delivered = False
            last_error = ""

            for attempt in range(1, 3):  # Up to 2 attempts per recipient to stay within timeout
                try:
                    if server is None:
                        server = connect()
                    server.send_message(msg)
                    sent.append(email)
                    delivered = True
                    break
                except smtplib.SMTPAuthenticationError as exc:
                    # Fatal auth error: stop immediately
                    failed.append({"email": email, "error": "SMTP authentication failed."})
                    for remaining in recipients[recipients.index(recipient) + 1 :]:
                        failed.append({"email": remaining["email"], "error": "Aborted due to SMTP auth error."})
                    return {
                        "sent_count": len(sent),
                        "failed_count": len(failed),
                        "sent": sent,
                        "failed": failed,
                        "smtp_port": active_port,
                        "warning": str(exc),
                    }
                except (
                    smtplib.SMTPServerDisconnected,
                    smtplib.SMTPConnectError,
                    socket.timeout,
                    ConnectionError,
                    OSError,
                ) as net_err:
                    last_error = str(net_err)
                    server = None
                    if attempt < 2:
                        time.sleep(cfg["retry_delay"])
                except Exception as exc:
                    last_error = str(exc)
                    break

            if not delivered:
                failed.append({"email": email, "error": last_error or "Unknown delivery error."})
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass

    return {
        "sent_count": len(sent),
        "failed_count": len(failed),
        "sent": sent,
        "failed": failed,
        "smtp_port": active_port,
    }