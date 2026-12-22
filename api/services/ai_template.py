import os
import re
from typing import Optional

import cohere


SYSTEM_PROMPT = """You are an expert HTML email designer and developer.
Generate a complete, valid, mobile-friendly HTML email template using table-based layouts and inline CSS so it renders cleanly across Gmail, Outlook, Apple Mail, and mobile email clients.

Strict output rules:
1. Return ONLY raw HTML starting with <!DOCTYPE html> and ending with </html>.
2. Do NOT wrap the output in markdown code fences (```html or ```) and do NOT add any explanations before or after the HTML.
3. Use inline CSS styles on elements (avoid external stylesheets, JavaScript, or complex CSS Grid/Flexbox that breaks in email clients).
4. Include a responsive max-width container (600px) centered on a subtle page background.
5. Keep typography legible, hierarchy clear, spacing balanced, and color contrast accessible.
6. If the email content includes a greeting or refers to the recipient personally, use the exact placeholder {{name}} (e.g., "Dear {{name}},") so the mailer can personalize each email automatically.
7. Include every key detail from the user's content accurately—do not invent fake dates, venues, or contact information.
8. Include a clean footer matching the subject/sender tone."""


def _strip_code_fences(raw_html: str) -> str:
    """Removes markdown code fences and trims any leading/trailing commentary."""
    cleaned = raw_html.strip()

    # Remove ```html ... ``` or ``` ... ```
    cleaned = re.sub(r"^```(?:html|HTML)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    # Extract from <!DOCTYPE html> or <html ...> to </html> if extra prose snuck in
    match = re.search(r"(<!DOCTYPE\s+html.*?</html\s*>|<html.*?</html\s*>)", cleaned, re.IGNORECASE | re.DOTALL)
    if match:
        cleaned = match.group(1)

    return cleaned.strip()


def generate_email_html(
    subject: str,
    content: str,
    design_preferences: Optional[str] = None,
) -> str:
    """Calls Cohere AI v2 Chat API to produce a clean HTML email template."""
    api_key = os.getenv("COHERE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "COHERE_API_KEY is not configured on the server. Add it to your environment variables."
        )

    model = os.getenv("COHERE_MODEL", "command-a-03-2025").strip() or "command-a-03-2025"

    style_direction = (design_preferences or "").strip()
    if not style_direction:
        style_direction = (
            "Clean, modern, minimalist layout with a crisp white content card, subtle light gray "
            "outer background, balanced whitespace, refined accent color, and clear typography."
        )

    user_prompt = (
        f"Subject Line: {subject.strip()}\n\n"
        f"Design Pattern / Style Instructions:\n{style_direction}\n\n"
        f"Core Email Content:\n{content.strip()}\n\n"
        "Generate the complete HTML email template now."
    )

    client = cohere.ClientV2(api_key=api_key)

    try:
        response = client.chat(
            model=model,
            temperature=0.6,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        )
    except cohere.core.api_error.ApiError as exc:
        status_code = getattr(exc, "status_code", None)
        if status_code == 429:
            raise RuntimeError("Cohere API rate limit reached. Please wait a moment and try again.") from exc
        raise RuntimeError(f"Cohere API error ({status_code or 'unknown'}): {exc}") from exc
    except Exception as exc:
        raise RuntimeError(f"Failed to contact Cohere AI: {exc}") from exc

    # Extract text content safely from Cohere v2 response
    parts = getattr(getattr(response, "message", None), "content", None) or []
    raw_text = "".join(getattr(part, "text", "") for part in parts if getattr(part, "text", None))

    html = _strip_code_fences(raw_text)
    if not html or "<html" not in html.lower():
        raise RuntimeError("Cohere returned an empty or invalid HTML response. Please try regenerating.")

    return html