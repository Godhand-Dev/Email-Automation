import os
import re
from typing import Optional

import cohere


SYSTEM_PROMPT = """You are an expert HTML email developer. Build a responsive, accessible, cross-client HTML email whose layout, colors, and typography are uniquely tailored to the subject and content—never reuse a generic card layout by default.

Design Rules:
- Vary structure, header treatment, palette, and font pairing to match the email's actual context (e.g., editorial digest, minimal letter, structured receipt, bold launch, urgent alert, event invite).
- Ensure WCAG AA contrast. Use web-safe fonts, >=15px body text, and 1.5–1.6 line-height.
- Follow any user design preferences over your inferred defaults.
- Include only components supported by the content (no dummy buttons, filler sections, or broken image/social links).

Technical Rules:
- Table-based layout (`role="presentation"`, `cellpadding="0"`, `cellspacing="0"`, `border="0"`), inline CSS only, no JS/Grid/Flexbox.
- Fluid container: `width: 100%; max-width: 600px;` with mobile-friendly padding.
- Include a hidden preheader summarizing the email without repeating the subject.
- Build CTAs as bulletproof `<td>`-styled table buttons.
- Include `lang="en"` and `alt` text on any images.

Content Rules:
- Keep every fact, date, figure, name, and URL exactly as given. Never invent details, URLs, addresses, or unsubscribe links.
- Use `{{name}}` only for personal greetings; do not invent other variables.
- End with a minimal, tone-appropriate footer using only provided details.

Output:
Return ONLY raw HTML starting with `<!DOCTYPE html>` and ending with `</html>`. No markdown fences, notes, or commentary."""


def _strip_code_fences(raw_html: str) -> str:
    """Removes markdown code fences and trims any leading/trailing commentary."""
    cleaned = raw_html.strip()

    # Remove ```html ... ``` or ``` ... ```
    cleaned = re.sub(r"^```(?:html|HTML)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    # Extract from <!DOCTYPE html> or <html ...> to </html> if extra prose snuck in
    match = re.search(
        r"(<!DOCTYPE\s+html.*?</html\s*>|<html.*?</html\s*>)",
        cleaned,
        re.IGNORECASE | re.DOTALL,
    )
    if match:
        cleaned = match.group(1)

    return cleaned.strip()


def generate_email_html(
    subject: str,
    content: str,
    design_preferences: Optional[str] = None,
) -> str:
    """Calls Cohere AI v2 Chat API to produce a dynamic, context-aware HTML email template."""
    api_key = os.getenv("COHERE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "COHERE_API_KEY is not configured on the server. Add it to your environment variables."
        )

    model = os.getenv("COHERE_MODEL", "command-a-03-2025").strip() or "command-a-03-2025"

    prefs = (design_preferences or "").strip()
    user_prompt = f"Subject: {subject.strip()}\n"
    if prefs:
        user_prompt += f"Design preferences: {prefs}\n"
    user_prompt += f"\nContent:\n{content.strip()}"

    client = cohere.ClientV2(api_key=api_key)

    try:
        response = client.chat(
            model=model,
            temperature=0.75,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        )
    except cohere.core.api_error.ApiError as exc:
        status_code = getattr(exc, "status_code", None)
        if status_code == 429:
            raise RuntimeError(
                "Cohere API rate limit reached. Please wait a moment and try again."
            ) from exc
        raise RuntimeError(f"Cohere API error ({status_code or 'unknown'}): {exc}") from exc
    except Exception as exc:
        raise RuntimeError(f"Failed to contact Cohere AI: {exc}") from exc

    # Extract text content safely from Cohere v2 response
    parts = getattr(getattr(response, "message", None), "content", None) or []
    raw_text = "".join(
        getattr(part, "text", "") for part in parts if getattr(part, "text", None)
    )

    html = _strip_code_fences(raw_text)
    if not html or "<html" not in html.lower():
        raise RuntimeError(
            "Cohere returned an empty or invalid HTML response. Please try regenerating."
        )

    return html
