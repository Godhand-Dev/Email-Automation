import os
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from api.services.ai_template import generate_email_html
from api.services.data_manager import is_valid_email, parse_recipients_file
from api.services.mailer import send_batch_emails

load_dotenv()

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_RECIPIENTS_PER_REQUEST = int(os.getenv("MAX_RECIPIENTS_PER_REQUEST", "50"))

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
        "max_recipients_per_request": MAX_RECIPIENTS_PER_REQUEST,
    }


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
def send_emails_endpoint(payload: SendEmailsRequest):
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

    try:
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