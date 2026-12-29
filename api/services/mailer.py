import base64
import html as html_lib
import os
import re
import smtplib
import socket
import ssl
import time
from email.message import EmailMessage
from typing import Any, Dict, List, Optional, Sequence, Tuple

import httpx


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


def render_merge_fields(
    html_template: str,
    recipient: Dict[str, Any],
    include_recipient_name: bool = False,
) -> str:
    """Safely handles {{name}}, {{email}}, and extra CSV merge fields."""
    safe_email = html_lib.escape(str(recipient.get("email", "")))

    if include_recipient_name:
        raw_name = (recipient.get("name") or "").strip()
        display_name = html_lib.escape(raw_name.title() if raw_name else "Friend")
        rendered = re.sub(
            r"\{\{\s*name\s*\}\}",
            lambda _: display_name,
            html_template,
            flags=re.IGNORECASE,
        )
    else:
        # Remove greetings like "Dear {{name}}," and any bare {{name}} token
        rendered = re.sub(
            r"\b(dear|hi|hello|greetings)\s+\{\{\s*name\s*\}\}\s*[,:!]?",
            "",
            html_template,
            flags=re.IGNORECASE,
        )
        rendered = re.sub(r"\{\{\s*name\s*\}\}", "", rendered, flags=re.IGNORECASE)

    rendered = re.sub(
        r"\{\{\s*email\s*\}\}",
        lambda _: safe_email,
        rendered,
        flags=re.IGNORECASE,
    )

    extra_fields = recipient.get("fields") or {}
    for key, val in extra_fields.items():
        pattern = r"\{\{\s*" + re.escape(str(key)) + r"\s*\}\}"
        safe_val = html_lib.escape(str(val))
        rendered = re.sub(pattern, lambda _, v=safe_val: v, rendered, flags=re.IGNORECASE)

    return rendered


def build_email_message(
    sender_mail: str,
    sender_name: str,
    receiver_mail: str,
    subject: str,
    html_body: str,
    attachments: Optional[Sequence[Dict[str, Any]]] = None,
) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = f"{sender_name} <{sender_mail}>" if sender_name else sender_mail
    msg["To"] = receiver_mail
    msg["Subject"] = subject
    msg.set_content(_strip_html_to_text(html_body))
    msg.add_alternative(html_body, subtype="html")
    for attachment in attachments or []:
        maintype, subtype = attachment["content_type"].split("/", 1)
        msg.add_attachment(
            attachment["content"],
            maintype=maintype,
            subtype=subtype,
            filename=attachment["filename"],
        )
    return msg


def send_batch_via_gmail_api(
    recipients: List[Dict[str, Any]],
    subject: str,
    html_template: str,
    sender_mail: str,
    access_token: str,
    sender_name: str = "",
    include_recipient_name: bool = False,
    attachments: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Sends HTML emails using the authenticated user's Google OAuth token."""
    sent: List[str] = []
    failed: List[Dict[str, str]] = []
    endpoint = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }

    with httpx.Client(timeout=20.0) as client:
        for recipient in recipients:
            email = recipient["email"]
            personalized_html = render_merge_fields(
                html_template,
                recipient,
                include_recipient_name=include_recipient_name,
            )
            msg = build_email_message(
                sender_mail=sender_mail,
                sender_name=sender_name,
                receiver_mail=email,
                subject=subject,
                html_body=personalized_html,
                attachments=attachments,
            )
            raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")

            try:
                res = client.post(endpoint, headers=headers, json={"raw": raw_b64})
                if res.status_code in (200, 202):
                    sent.append(email)
                else:
                    detail = res.json().get("error", {}).get("message", res.text)
                    failed.append({"email": email, "error": f"Gmail API ({res.status_code}): {detail}"})
            except Exception as exc:
                failed.append({"email": email, "error": str(exc)})

    return {
        "sent_count": len(sent),
        "failed_count": len(failed),
        "sent": sent,
        "failed": failed,
        "transport": "gmail_api",
    }


def send_batch_emails(
    recipients: List[Dict[str, Any]],
    subject: str,
    html_template: str,
    sender_mail: Optional[str] = None,
    sender_password: Optional[str] = None,
    sender_name: Optional[str] = None,
    smtp_server: Optional[str] = None,
    include_recipient_name: bool = False,
    attachments: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Sends HTML emails via SMTP using per-request manual credentials or server defaults."""
    cfg = get_smtp_config()
    active_mail = (sender_mail or cfg["sender_mail"]).strip()
    active_password = (sender_password or cfg["sender_password"]).strip()
    active_name = (sender_name if sender_name is not None else cfg["sender_name"]).strip()
    active_server = (smtp_server or cfg["server"]).strip()

    if not active_mail or not active_password:
        raise RuntimeError(
            "Sender email and SMTP password/App Password are required. "
            "Sign in with Google or enter them manually."
        )

    active_port, port_errors = find_working_smtp_port(active_server, cfg["ports"], timeout=10)
    if active_port is None:
        raise RuntimeError(
            f"Could not connect to SMTP server {active_server} on ports {cfg['ports']}. "
            + " | ".join(port_errors)
        )

    sent: List[str] = []
    failed: List[Dict[str, str]] = []
    server: Optional[smtplib.SMTP] = None

    def connect() -> smtplib.SMTP:
        conn = _open_smtp_connection(active_server, active_port, timeout=20)
        conn.login(active_mail, active_password)
        return conn

    try:
        server = connect()
    except smtplib.SMTPAuthenticationError as exc:
        raise RuntimeError(
            "SMTP authentication failed. Verify your sender email and use a valid App Password."
        ) from exc
    except Exception as exc:
        raise RuntimeError(f"SMTP login failed on port {active_port}: {exc}") from exc

    try:
        for idx, recipient in enumerate(recipients):
            email = recipient["email"]
            personalized_html = render_merge_fields(
                html_template,
                recipient,
                include_recipient_name=include_recipient_name,
            )
            msg = build_email_message(
                sender_mail=active_mail,
                sender_name=active_name,
                receiver_mail=email,
                subject=subject,
                html_body=personalized_html,
                attachments=attachments,
            )

            delivered = False
            last_error = ""

            for attempt in range(1, 3):
                try:
                    if server is None:
                        server = connect()
                    server.send_message(msg)
                    sent.append(email)
                    delivered = True
                    break
                except smtplib.SMTPAuthenticationError as exc:
                    failed.append({"email": email, "error": "SMTP authentication failed."})
                    for remaining in recipients[idx + 1 :]:
                        failed.append({
                            "email": remaining["email"],
                            "error": "Aborted due to SMTP auth error.",
                        })
                    return {
                        "sent_count": len(sent),
                        "failed_count": len(failed),
                        "sent": sent,
                        "failed": failed,
                        "smtp_port": active_port,
                        "transport": "smtp",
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
        "transport": "smtp",
    }
