import os
import secrets
import time
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from fastapi import Cookie, FastAPI, File, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from api.services.ai_template import generate_email_html
from api.services.data_manager import is_valid_email, parse_recipients_file
from api.services.mailer import send_batch_emails
from api.services.oauth_mailer import (
    build_auth_url,
    decode_session,
    encode_session,
    exchange_code_for_tokens,
    fetch_google_profile,
    is_oauth_configured,
    send_batch_via_gmail_api,
)

load_dotenv()

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_RECIPIENTS_PER_REQUEST = int(os.getenv("MAX_RECIPIENTS_PER_REQUEST", "50"))
OAUTH_COOKIE_NAME = "gmail_oauth_session"
OAUTH_STATE_COOKIE = "gmail_oauth_state"
IS_PROD = os.getenv("VERCEL_ENV") == "production" or os.getenv("ENV") == "production"

app = FastAPI(title="Auto Emailer API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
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


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "cohere_configured": bool(os.getenv("COHERE_API_KEY")),
        "smtp_configured": bool(os.getenv("SENDER_MAIL") and os.getenv("SENDER_PASSWORD")),
        "oauth_configured": is_oauth_configured(),
        "max_recipients_per_request": MAX_RECIPIENTS_PER_REQUEST,
    }


@app.get("/api/auth/google/login")
def google_login():
    if not is_oauth_configured():
        raise HTTPException(status_code=503, detail="Google OAuth is not configured on the server.")
    state = secrets.token_urlsafe(24)
    resp = RedirectResponse(url=build_auth_url(state), status_code=302)
    resp.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=state,
        httponly=True,
        secure=IS_PROD,
        samesite="lax",
        max_age=300,
    )
    return resp


@app.get("/api/auth/google/callback")
def google_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    stored_state: Optional[str] = Cookie(default=None, alias=OAUTH_STATE_COOKIE),
):
    if error or not code:
        return RedirectResponse(url="/?oauth=denied", status_code=302)
    if not state or not stored_state or state != stored_state:
        return RedirectResponse(url="/?oauth=invalid_state", status_code=302)

    try:
        tokens = exchange_code_for_tokens(code)
        access_token = tokens.get("access_token")
        if not access_token:
            raise RuntimeError("No access token returned by Google.")
        profile = fetch_google_profile(access_token)
        expires_in = int(tokens.get("expires_in", 3600))

        session_cookie = encode_session({
            "access_token": access_token,
            "email": profile.get("email", ""),
            "name": profile.get("name", ""),
            "exp": int(time.time()) + expires_in - 60,
        })
    except Exception:
        return RedirectResponse(url="/?oauth=failed", status_code=302)

    resp = RedirectResponse(url="/?oauth=connected", status_code=302)
    resp.delete_cookie(OAUTH_STATE_COOKIE)
    resp.set_cookie(
        key=OAUTH_COOKIE_NAME,
        value=session_cookie,
        httponly=True,
        secure=IS_PROD,
        samesite="lax",
        max_age=max(60, expires_in - 60),
    )
    return resp


@app.get("/api/auth/me")
def auth_me(session_cookie: Optional[str] = Cookie(default=None, alias=OAUTH_COOKIE_NAME)):
    session = decode_session(session_cookie)
    if not session:
        return {"connected": False, "oauth_configured": is_oauth_configured()}
    return {
        "connected": True,
        "oauth_configured": True,
        "email": session.get("email", ""),
        "name": session.get("name", ""),
    }


@app.post("/api/auth/logout")
def auth_logout(response: Response):
    response.delete_cookie(OAUTH_COOKIE_NAME)
    return {"connected": False}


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
def send_emails_endpoint(
    payload: SendEmailsRequest,
    session_cookie: Optional[str] = Cookie(default=None, alias=OAUTH_COOKIE_NAME),
):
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

    oauth_session = decode_session(session_cookie)
    try:
        if oauth_session and oauth_session.get("access_token"):
            report = send_batch_via_gmail_api(
                access_token=oauth_session["access_token"],
                sender_mail=oauth_session.get("email", ""),
                sender_name=oauth_session.get("name", ""),
                recipients=clean_recipients,
                subject=payload.subject.strip(),
                html_template=payload.html_template,
            )
        else:
            report = send_batch_emails(
                recipients=clean_recipients,
                subject=payload.subject.strip(),
                html_template=payload.html_template,
            )
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Sending failed: {exc}") from exc

    report["invalid_skipped"] = invalid_emails
    return report
