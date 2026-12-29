import base64
import binascii
import hashlib
import hmac
import os
import re
import secrets
from typing import Any, Dict, List, Optional

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

from api.services.ai_template import generate_email_html, generate_email_templates
from api.services.data_manager import is_valid_email, parse_recipients_file
from api.services.mailer import send_batch_emails

load_dotenv()

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_ATTACHMENT_BYTES = 3 * 1024 * 1024
MAX_ATTACHMENT_FILES = 5
ATTACHMENT_TYPES = {
    ".pdf": ("application/pdf", lambda data: data.startswith(b"%PDF-")),
    ".jpg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff")),
    ".jpeg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff")),
    ".png": ("image/png", lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
    ".gif": ("image/gif", lambda data: data.startswith((b"GIF87a", b"GIF89a"))),
    ".webp": ("image/webp", lambda data: data.startswith(b"RIFF") and data[8:12] == b"WEBP"),
}
MAX_RECIPIENTS_PER_REQUEST = int(os.getenv("MAX_RECIPIENTS_PER_REQUEST", "50"))

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:8000").strip().rstrip("/")
SESSION_SECRET = os.getenv("SESSION_SECRET", secrets.token_urlsafe(32))
APP_PASSWORD_SECRET = os.getenv("APP_PASSWORD_SECRET", SESSION_SECRET)

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = (
    os.getenv("SUPABASE_SECRET_KEY")
    or os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    or ""
).strip()

QSTASH_URL = os.getenv("QSTASH_URL", "https://qstash.upstash.io/v2/publish").strip().rstrip("/")
QSTASH_TOKEN = os.getenv("QSTASH_TOKEN", "").strip()
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", FRONTEND_URL).strip().rstrip("/")

app = FastAPI(title="Auto Emailer API", version="2.0.0")

app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    same_site="lax",
    https_only=FRONTEND_URL.startswith("https://"),
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_URL, "http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------
# Crypto Helpers (stdlib only — zero extra dependencies)
# ---------------------------------------------------------
def _hash_password(password: str, salt: Optional[str] = None) -> str:
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_hex.encode("utf-8"), 120_000)
    return f"{salt_hex}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, expected_hex = stored.split("$", 1)
    except ValueError:
        return False
    computed = _hash_password(password, salt_hex).split("$", 1)[1]
    return hmac.compare_digest(computed, expected_hex)


def _derive_stream(secret: str, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    key = secret.encode("utf-8")
    while len(out) < length:
        block = hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def _encrypt_app_password(plain: str) -> str:
    nonce = secrets.token_bytes(16)
    raw = plain.encode("utf-8")
    stream = _derive_stream(APP_PASSWORD_SECRET, nonce, len(raw))
    cipher = bytes(a ^ b for a, b in zip(raw, stream))
    mac = hmac.new(APP_PASSWORD_SECRET.encode("utf-8"), nonce + cipher, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(nonce + mac + cipher).decode("ascii")


def _decrypt_app_password(token: str) -> str:
    blob = base64.urlsafe_b64decode(token.encode("ascii"))
    nonce, mac, cipher = blob[:16], blob[16:48], blob[48:]
    expected_mac = hmac.new(APP_PASSWORD_SECRET.encode("utf-8"), nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(mac, expected_mac):
        raise ValueError("Stored app password integrity check failed.")
    stream = _derive_stream(APP_PASSWORD_SECRET, nonce, len(cipher))
    return bytes(a ^ b for a, b in zip(cipher, stream)).decode("utf-8")


# ---------------------------------------------------------
# Supabase REST Helper
# ---------------------------------------------------------
def _supabase_configured() -> bool:
    return bool(SUPABASE_URL and SUPABASE_KEY)


def _sb_headers(prefer: str = "return=representation") -> Dict[str, str]:
    headers = {
        "apikey": SUPABASE_KEY,
        "Content-Type": "application/json",
        "Prefer": prefer,
    }
    if not SUPABASE_KEY.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {SUPABASE_KEY}"
    return headers


def _sb_request(method: str, path: str, **kwargs) -> Any:
    if not _supabase_configured():
        raise HTTPException(
            status_code=503,
            detail="Supabase is not configured. Set SUPABASE_URL and SUPABASE_SECRET_KEY.",
        )
    url = f"{SUPABASE_URL}/rest/v1/{path.lstrip('/')}"
    with httpx.Client(timeout=15.0) as client:
        res = client.request(method, url, headers=kwargs.pop("headers", _sb_headers()), **kwargs)
    if res.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"Supabase error ({res.status_code}): {res.text}")
    return res.json() if res.text else None


# ---------------------------------------------------------
# Request Models
# ---------------------------------------------------------
class SignupRequest(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    email: str = Field(..., min_length=5, max_length=254)
    google_app_password: str = Field(..., min_length=8, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


class GenerateTemplateRequest(BaseModel):
    subject: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=5, max_length=15000)
    design_preferences: Optional[str] = Field(default="", max_length=15000)
    include_recipient_name: bool = False
    count: int = Field(default=5, ge=1, le=5)


class RecipientItem(BaseModel):
    email: str
    name: Optional[str] = ""
    fields: Optional[Dict[str, Any]] = None


class EmailAttachment(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    content_type: str = Field(..., min_length=1, max_length=100)
    data: str = Field(..., min_length=1, max_length=4 * 1024 * 1024)


class SendEmailsRequest(BaseModel):
    subject: str = Field(..., min_length=1, max_length=200)
    html_template: str = Field(..., min_length=10)
    recipients: List[RecipientItem] = Field(..., min_length=1)
    sender_mail: Optional[str] = ""
    sender_name: Optional[str] = ""
    sender_password: Optional[str] = ""
    smtp_server: Optional[str] = ""
    include_recipient_name: bool = False
    attachments: List[EmailAttachment] = Field(default_factory=list, max_length=MAX_ATTACHMENT_FILES)


def _dedupe_recipients(items: List[RecipientItem]):
    seen = set()
    clean: List[Dict[str, Any]] = []
    invalid: List[str] = []
    for item in items:
        email = (item.email or "").strip().lower()
        if not is_valid_email(email):
            invalid.append(item.email)
            continue
        if email in seen:
            continue
        seen.add(email)
        clean.append({
            "email": email,
            "name": (item.name or "").strip(),
            "fields": item.fields or {},
        })
    return clean, invalid


def _decode_email_attachments(items: List[EmailAttachment]) -> List[Dict[str, Any]]:
    attachments = []
    total_bytes = 0

    for item in items:
        filename = re.split(r"[\\/]", item.filename.strip())[-1]
        extension = os.path.splitext(filename)[1].lower()
        attachment_type = ATTACHMENT_TYPES.get(extension)
        if (
            not filename
            or filename in {".", ".."}
            or any(ord(char) < 32 or ord(char) == 127 for char in filename)
            or attachment_type is None
        ):
            raise HTTPException(status_code=400, detail="Attachments must be PDF, JPEG, PNG, GIF, or WebP files.")

        expected_type, signature_matches = attachment_type
        if item.content_type != expected_type:
            raise HTTPException(status_code=400, detail=f"Unsupported content type for {filename}.")

        try:
            content = base64.b64decode(item.data, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"Invalid attachment encoding for {filename}.") from exc

        if not content or not signature_matches(content):
            raise HTTPException(status_code=400, detail=f"File contents do not match the type of {filename}.")

        total_bytes += len(content)
        if total_bytes > MAX_ATTACHMENT_BYTES:
            raise HTTPException(status_code=413, detail="Attachments cannot exceed 3 MB total.")

        attachments.append({
            "filename": filename,
            "content_type": expected_type,
            "content": content,
        })

    return attachments


# ---------------------------------------------------------
# Health & Auth Endpoints
# ---------------------------------------------------------
@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "cohere_configured": bool(os.getenv("COHERE_API_KEY")),
        "smtp_configured": bool(os.getenv("SENDER_MAIL") and os.getenv("SENDER_PASSWORD")),
        "supabase_configured": _supabase_configured(),
        "qstash_configured": bool(QSTASH_TOKEN),
        "max_recipients_per_request": MAX_RECIPIENTS_PER_REQUEST,
    }


@app.post("/api/auth/signup")
def signup(request: Request, payload: SignupRequest):
    email = payload.email.strip().lower()
    if not is_valid_email(email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")

    existing = _sb_request("GET", "users", params={"email": f"eq.{email}", "select": "id"})
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    clean_app_pw = payload.google_app_password.replace(" ", "").strip()
    row = {
        "first_name": payload.first_name.strip(),
        "last_name": payload.last_name.strip(),
        "email": email,
        "password_hash": _hash_password(payload.password),
        "app_password_encrypted": _encrypt_app_password(clean_app_pw),
    }
    created = _sb_request("POST", "users", json=row)
    user = created[0]

    session_user = {
        "id": user["id"],
        "first_name": user["first_name"],
        "last_name": user["last_name"],
        "email": user["email"],
        "name": f"{user['first_name']} {user['last_name']}".strip(),
    }
    request.session["user"] = session_user
    return {
        "authenticated": True,
        "user": {**session_user, "app_password": clean_app_pw},
    }


@app.post("/api/auth/login")
def login(request: Request, payload: LoginRequest):
    email = payload.email.strip().lower()
    if not is_valid_email(email):
        raise HTTPException(status_code=400, detail="Please enter a valid Gmail/email address.")

    rows = _sb_request(
        "GET",
        "users",
        params={
            "email": f"eq.{email}",
            "select": "id,first_name,last_name,email,password_hash,app_password_encrypted",
        },
    )
    if not rows or not _verify_password(payload.password, rows[0]["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    user = rows[0]
    app_pw = _decrypt_app_password(user["app_password_encrypted"])
    session_user = {
        "id": user["id"],
        "first_name": user["first_name"],
        "last_name": user["last_name"],
        "email": user["email"],
        "name": f"{user['first_name']} {user['last_name']}".strip(),
    }
    request.session["user"] = session_user
    return {
        "authenticated": True,
        "user": {**session_user, "app_password": app_pw},
    }


@app.get("/api/auth/me")
def get_current_user(request: Request):
    session_user = request.session.get("user")
    if not session_user:
        return {"authenticated": False, "user": None}

    app_pw = ""
    if _supabase_configured() and session_user.get("id"):
        rows = _sb_request(
            "GET",
            "users",
            params={"id": f"eq.{session_user['id']}", "select": "app_password_encrypted"},
        )
        if rows:
            app_pw = _decrypt_app_password(rows[0]["app_password_encrypted"])

    return {
        "authenticated": True,
        "user": {**session_user, "app_password": app_pw},
    }


@app.post("/api/auth/logout")
def logout(request: Request):
    request.session.clear()
    return {"status": "logged_out"}


# ---------------------------------------------------------
# Parsing & Template Generation
# ---------------------------------------------------------
@app.post("/api/parse-recipients")
async def parse_recipients_endpoint(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file selected.")
    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File too large. Maximum size is 5 MB.")
    try:
        return parse_recipients_file(contents, file.filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to parse file: {exc}") from exc


@app.post("/api/generate-template")
def generate_template_endpoint(payload: GenerateTemplateRequest):
    try:
        html = generate_email_html(
            subject=payload.subject,
            content=payload.content,
            design_preferences=payload.design_preferences,
            include_recipient_name=payload.include_recipient_name,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Template generation failed: {exc}") from exc
    return {"html": html}


@app.post("/api/generate-templates")
def generate_templates_endpoint(payload: GenerateTemplateRequest):
    try:
        templates = generate_email_templates(
            subject=payload.subject,
            content=payload.content,
            design_preferences=payload.design_preferences,
            include_recipient_name=payload.include_recipient_name,
            count=payload.count,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Template generation failed: {exc}") from exc
    return {"templates": templates}


# ---------------------------------------------------------
# Sync Batch Endpoint (Strict 50-recipient cap)
# ---------------------------------------------------------
@app.post("/api/send-emails")
def send_emails_endpoint(request: Request, payload: SendEmailsRequest):
    attachments = _decode_email_attachments(payload.attachments)
    clean_recipients, invalid_emails = _dedupe_recipients(payload.recipients)
    if not clean_recipients:
        raise HTTPException(status_code=400, detail="No valid recipients provided.")

    if len(clean_recipients) > MAX_RECIPIENTS_PER_REQUEST:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Batch limit exceeded ({len(clean_recipients)} recipients). "
                f"Send at most {MAX_RECIPIENTS_PER_REQUEST} recipients per request."
            ),
        )

    session_user = request.session.get("user") or {}
    active_mail = (payload.sender_mail or session_user.get("email") or "").strip().lower()
    active_name = (payload.sender_name or session_user.get("name") or "").strip()
    active_pw = (payload.sender_password or "").strip()

    # Auto-fallback to stored Supabase App Password if logged in and blank
    if not active_pw and session_user.get("id") and _supabase_configured():
        rows = _sb_request(
            "GET",
            "users",
            params={"id": f"eq.{session_user['id']}", "select": "app_password_encrypted"},
        )
        if rows:
            active_pw = _decrypt_app_password(rows[0]["app_password_encrypted"])

    if active_mail and not is_valid_email(active_mail):
        raise HTTPException(status_code=400, detail="Invalid sender email address.")

    try:
        report = send_batch_emails(
            recipients=clean_recipients,
            subject=payload.subject.strip(),
            html_template=payload.html_template,
            sender_mail=active_mail or None,
            sender_password=active_pw or None,
            sender_name=active_name,
            smtp_server=(payload.smtp_server or "").strip() or None,
            include_recipient_name=payload.include_recipient_name,
            attachments=attachments,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Sending failed: {exc}") from exc

    report["invalid_skipped"] = invalid_emails
    return report


# ---------------------------------------------------------
# Async Queue Mode (Supabase + Upstash QStash + Polling)
# ---------------------------------------------------------
def _publish_qstash_chunk(job_id: str):
    if not QSTASH_TOKEN:
        return
    target = f"{PUBLIC_BASE_URL}/api/campaigns/{job_id}/process-chunk"
    with httpx.Client(timeout=10.0) as client:
        client.post(
            f"{QSTASH_URL}/{target}",
            headers={"Authorization": f"Bearer {QSTASH_TOKEN}"},
            json={"job_id": job_id},
        )


@app.post("/api/campaigns", status_code=202)
def create_async_campaign(request: Request, payload: SendEmailsRequest):
    if payload.attachments:
        raise HTTPException(
            status_code=400,
            detail="Attachments are not supported for queued campaigns yet. Use the regular send workflow.",
        )
    clean_recipients, invalid_emails = _dedupe_recipients(payload.recipients)
    if not clean_recipients:
        raise HTTPException(status_code=400, detail="No valid recipients provided.")

    session_user = request.session.get("user") or {}
    sender_email = (payload.sender_mail or session_user.get("email") or "").strip().lower()
    sender_name = (payload.sender_name or session_user.get("name") or "").strip()

    campaign_rows = _sb_request(
        "POST",
        "campaigns",
        json={
            "user_id": session_user.get("id"),
            "sender_email": sender_email,
            "sender_name": sender_name,
            "subject": payload.subject.strip(),
            "html_template": payload.html_template,
            "status": "queued",
            "total_recipients": len(clean_recipients),
        },
    )
    job_id = campaign_rows[0]["id"]

    recipient_rows = [
        {
            "campaign_id": job_id,
            "email": r["email"],
            "name": r["name"],
            "fields": r["fields"],
            "status": "pending",
        }
        for r in clean_recipients
    ]
    _sb_request("POST", "campaign_recipients", json=recipient_rows)

    _publish_qstash_chunk(job_id)

    return JSONResponse(
        status_code=202,
        content={
            "job_id": job_id,
            "status": "queued",
            "total_recipients": len(clean_recipients),
            "invalid_skipped": invalid_emails,
        },
    )


@app.get("/api/campaigns/{job_id}")
def get_campaign_status(job_id: str):
    rows = _sb_request(
        "GET",
        "campaigns",
        params={
            "id": f"eq.{job_id}",
            "select": "id,status,total_recipients,sent_count,failed_count,updated_at",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Campaign job not found.")

    failed_rows = _sb_request(
        "GET",
        "campaign_recipients",
        params={
            "campaign_id": f"eq.{job_id}",
            "status": "eq.failed",
            "select": "email,name,error_message",
        },
    )
    campaign = rows[0]
    campaign["failed"] = failed_rows
    return campaign


@app.post("/api/campaigns/{job_id}/process-chunk")
def process_campaign_chunk(job_id: str):
    campaigns = _sb_request("GET", "campaigns", params={"id": f"eq.{job_id}"})
    if not campaigns:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    campaign = campaigns[0]

    pending = _sb_request(
        "GET",
        "campaign_recipients",
        params={
            "campaign_id": f"eq.{job_id}",
            "status": "eq.pending",
            "limit": str(MAX_RECIPIENTS_PER_REQUEST),
        },
    )
    if not pending:
        return {"status": "done", "processed": 0}

    _sb_request("PATCH", f"campaigns?id=eq.{job_id}", json={"status": "processing"})

    app_pw = ""
    if campaign.get("user_id"):
        u_rows = _sb_request(
            "GET",
            "users",
            params={"id": f"eq.{campaign['user_id']}", "select": "app_password_encrypted"},
        )
        if u_rows:
            app_pw = _decrypt_app_password(u_rows[0]["app_password_encrypted"])

    report = send_batch_emails(
        recipients=[{"email": r["email"], "name": r["name"], "fields": r["fields"] or {}} for r in pending],
        subject=campaign["subject"],
        html_template=campaign["html_template"],
        sender_mail=campaign["sender_email"],
        sender_password=app_pw or None,
        sender_name=campaign.get("sender_name") or "",
    )

    for email in report.get("sent", []):
        _sb_request(
            "PATCH",
            f"campaign_recipients?campaign_id=eq.{job_id}&email=eq.{email}",
            json={"status": "sent", "error_message": None},
        )
    for item in report.get("failed", []):
        _sb_request(
            "PATCH",
            f"campaign_recipients?campaign_id=eq.{job_id}&email=eq.{item['email']}",
            json={"status": "failed", "error_message": item["error"]},
        )

    sent_total = campaign["sent_count"] + report.get("sent_count", 0)
    failed_total = campaign["failed_count"] + report.get("failed_count", 0)
    remaining = _sb_request(
        "GET",
        "campaign_recipients",
        params={"campaign_id": f"eq.{job_id}", "status": "eq.pending", "select": "id", "limit": "1"},
    )
    new_status = "processing" if remaining else (
        "completed_with_errors" if failed_total > 0 else "completed"
    )
    _sb_request(
        "PATCH",
        f"campaigns?id=eq.{job_id}",
        json={"status": new_status, "sent_count": sent_total, "failed_count": failed_total},
    )

    if remaining:
        _publish_qstash_chunk(job_id)

    return {"status": new_status, "processed": len(pending), "has_more": bool(remaining)}
