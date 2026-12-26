import os
import secrets
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

from api.services.ai_template import generate_email_html
from api.services.data_manager import is_valid_email, parse_recipients_file
from api.services.mailer import send_batch_emails, send_batch_via_gmail_api

load_dotenv()

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_RECIPIENTS_PER_REQUEST = int(os.getenv("MAX_RECIPIENTS_PER_REQUEST", "50"))

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
GOOGLE_REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8000/api/auth/callback").strip()
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:8000").strip().rstrip("/")
SESSION_SECRET = os.getenv("SESSION_SECRET", secrets.token_urlsafe(32))

app = FastAPI(title="Auto Emailer API", version="1.1.0")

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


class GenerateTemplateRequest(BaseModel):
    subject: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=5, max_length=15000)
    design_preferences: Optional[str] = Field(default="", max_length=2000)


class RecipientItem(BaseModel):
    email: str
    name: Optional[str] = ""
    fields: Optional[Dict[str, Any]] = None


class SendEmailsRequest(BaseModel):
    subject: str = Field(..., min_length=1, max_length=200)
    html_template: str = Field(..., min_length=10)
    recipients: List[RecipientItem] = Field(..., min_length=1)
    # Manual sender fields (used when not sending via logged-in Google account)
    use_google_auth: bool = True
    sender_mail: Optional[str] = ""
    sender_name: Optional[str] = ""
    sender_password: Optional[str] = ""
    smtp_server: Optional[str] = ""


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "cohere_configured": bool(os.getenv("COHERE_API_KEY")),
        "smtp_configured": bool(os.getenv("SENDER_MAIL") and os.getenv("SENDER_PASSWORD")),
        "google_oauth_configured": bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET),
        "max_recipients_per_request": MAX_RECIPIENTS_PER_REQUEST,
    }


@app.get("/api/auth/google")
def google_login(request: Request):
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        return RedirectResponse(
            f"{FRONTEND_URL}/login.html?error=Google+OAuth+is+not+configured+on+the+server."
        )

    state = secrets.token_urlsafe(24)
    request.session["oauth_state"] = state

    params = {
        "client_id": GOOGLE_CLIENT_ID,
        "redirect_uri": GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile https://www.googleapis.com/auth/gmail.send",
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    return RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}")


@app.get("/api/auth/callback")
async def google_callback(request: Request, code: Optional[str] = None, state: Optional[str] = None):
    expected_state = request.session.pop("oauth_state", None)
    if not code or not state or state != expected_state:
        return RedirectResponse(f"{FRONTEND_URL}/login.html?error=Invalid+or+expired+login+state.")

    async with httpx.AsyncClient(timeout=15.0) as client:
        token_res = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": GOOGLE_CLIENT_ID,
                "client_secret": GOOGLE_CLIENT_SECRET,
                "redirect_uri": GOOGLE_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
        )
        if token_res.status_code != 200:
            return RedirectResponse(f"{FRONTEND_URL}/login.html?error=Failed+to+exchange+Google+token.")

        tokens = token_res.json()
        access_token = tokens.get("access_token")

        userinfo_res = await client.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if userinfo_res.status_code != 200:
            return RedirectResponse(f"{FRONTEND_URL}/login.html?error=Could+not+load+Google+profile.")

        profile = userinfo_res.json()

    request.session["user"] = {
        "email": profile.get("email", ""),
        "name": profile.get("name", ""),
        "picture": profile.get("picture", ""),
    }
    request.session["google_access_token"] = access_token

    return RedirectResponse(f"{FRONTEND_URL}/index.html")


@app.get("/api/auth/me")
def get_current_user(request: Request):
    user = request.session.get("user")
    if not user:
        return {"authenticated": False, "user": None}
    return {"authenticated": True, "user": user}


@app.post("/api/auth/logout")
def logout(request: Request):
    request.session.clear()
    return {"status": "logged_out"}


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
        result = parse_recipients_file(contents, file.filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to parse file: {exc}") from exc

    return result


@app.post("/api/generate-template")
def generate_template_endpoint(payload: GenerateTemplateRequest):
    try:
        html = generate_email_html(
            subject=payload.subject,
            content=payload.content,
            design_preferences=payload.design_preferences,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Template generation failed: {exc}") from exc

    return {"html": html}


@app.post("/api/send-emails")
def send_emails_endpoint(request: Request, payload: SendEmailsRequest):
    seen = set()
    clean_recipients: List[Dict[str, Any]] = []
    invalid_emails: List[str] = []

    for item in payload.recipients:
        email = (item.email or "").strip().lower()
        if not is_valid_email(email):
            invalid_emails.append(item.email)
            continue
        if email in seen:
            continue
        seen.add(email)
        clean_recipients.append({
            "email": email,
            "name": (item.name or "").strip(),
            "fields": item.fields or {},
        })

    if not clean_recipients:
        raise HTTPException(status_code=400, detail="No valid recipients provided.")

    if len(clean_recipients) > MAX_RECIPIENTS_PER_REQUEST:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Batch limit exceeded ({len(clean_recipients)} recipients). "
                f"To avoid Vercel serverless timeouts, send at most {MAX_RECIPIENTS_PER_REQUEST} emails per request."
            ),
        )

    session_user = request.session.get("user")
    access_token = request.session.get("google_access_token")

    try:
        if payload.use_google_auth and session_user and access_token:
            report = send_batch_via_gmail_api(
                recipients=clean_recipients,
                subject=payload.subject.strip(),
                html_template=payload.html_template,
                sender_mail=session_user["email"],
                access_token=access_token,
                sender_name=(payload.sender_name or session_user.get("name") or "").strip(),
            )
        else:
            manual_mail = (payload.sender_mail or "").strip().lower()
            if manual_mail and not is_valid_email(manual_mail):
                raise HTTPException(status_code=400, detail="Invalid manual sender email address.")
            report = send_batch_emails(
                recipients=clean_recipients,
                subject=payload.subject.strip(),
                html_template=payload.html_template,
                sender_mail=manual_mail or None,
                sender_password=(payload.sender_password or "").strip() or None,
                sender_name=(payload.sender_name or "").strip(),
                smtp_server=(payload.smtp_server or "").strip() or None,
            )
    except HTTPException:
        raise
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Sending failed: {exc}") from exc

    report["invalid_skipped"] = invalid_emails
    return report
