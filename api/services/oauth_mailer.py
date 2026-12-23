import base64
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from api.services.mailer import build_email_message, render_merge_fields

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"

SCOPES = "openid email profile https://www.googleapis.com/auth/gmail.send"


def get_oauth_config() -> Dict[str, str]:
    return {
        "client_id": os.getenv("GOOGLE_CLIENT_ID", "").strip(),
        "client_secret": os.getenv("GOOGLE_CLIENT_SECRET", "").strip(),
        "redirect_uri": os.getenv("GOOGLE_REDIRECT_URI", "").strip(),
        "session_secret": (
            os.getenv("OAUTH_SESSION_SECRET", "").strip()
            or os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
        ),
    }


def is_oauth_configured() -> bool:
    cfg = get_oauth_config()
    return bool(cfg["client_id"] and cfg["client_secret"] and cfg["redirect_uri"])


def _sign(data_b64: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), data_b64.encode("utf-8"), hashlib.sha256).hexdigest()


def encode_session(payload: Dict[str, Any]) -> str:
    secret = get_oauth_config()["session_secret"]
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii")
    return f"{b64}.{_sign(b64, secret)}"


def decode_session(cookie_val: Optional[str]) -> Optional[Dict[str, Any]]:
    if not cookie_val or "." not in cookie_val:
        return None
    secret = get_oauth_config()["session_secret"]
    if not secret:
        return None
    try:
        b64, sig = cookie_val.rsplit(".", 1)
        if not hmac.compare_digest(_sign(b64, secret), sig):
            return None
        data = json.loads(base64.urlsafe_b64decode(b64.encode("ascii")).decode("utf-8"))
        if data.get("exp", 0) < time.time():
            return None
        return data
    except Exception:
        return None


def build_auth_url(state: str) -> str:
    cfg = get_oauth_config()
    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect_uri"],
        "response_type": "code",
        "scope": SCOPES,
        "access_type": "online",
        "prompt": "select_account",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"


def exchange_code_for_tokens(code: str) -> Dict[str, Any]:
    cfg = get_oauth_config()
    body = urllib.parse.urlencode({
        "code": code,
        "client_id": cfg["client_id"],
        "client_secret": cfg["client_secret"],
        "redirect_uri": cfg["redirect_uri"],
        "grant_type": "authorization_code",
    }).encode("utf-8")
    req = urllib.request.Request(
        GOOGLE_TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_google_profile(access_token: str) -> Dict[str, Any]:
    req = urllib.request.Request(
        GOOGLE_USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def send_batch_via_gmail_api(
    access_token: str,
    sender_mail: str,
    sender_name: str,
    recipients: List[Dict[str, Any]],
    subject: str,
    html_template: str,
) -> Dict[str, Any]:
    sent: List[str] = []
    failed: List[Dict[str, str]] = []

    for recipient in recipients:
        email = recipient["email"]
        personalized_html = render_merge_fields(html_template, recipient)
        msg = build_email_message(
            sender_mail=sender_mail,
            sender_name=sender_name,
            receiver_mail=email,
            subject=subject,
            html_body=personalized_html,
        )
        raw_message = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
        payload = json.dumps({"raw": raw_message}).encode("utf-8")

        req = urllib.request.Request(
            GMAIL_SEND_URL,
            data=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20):
                sent.append(email)
        except urllib.error.HTTPError as err:
            err_body = err.read().decode("utf-8", errors="ignore")
            failed.append({"email": email, "error": f"Gmail API {err.code}: {err_body[:160]}"})
            if err.code == 401:
                for remaining in recipients[recipients.index(recipient) + 1 :]:
                    failed.append({"email": remaining["email"], "error": "Aborted: Gmail session expired."})
                break
        except Exception as exc:
            failed.append({"email": email, "error": str(exc)})

    return {
        "sent_count": len(sent),
        "failed_count": len(failed),
        "sent": sent,
        "failed": failed,
        "smtp_port": "Gmail API (OAuth)",
        "sender_mail": sender_mail,
    }
