import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional

import cohere


BASE_SYSTEM_PROMPT = """You are an expert HTML email developer. Create a responsive, accessible, table-based HTML email uniquely tailored to the given subject, content, and requested visual archetype.

Rules:
- Match layout, palette, and hierarchy to the email type (transactional, event, alert, newsletter, promo, etc.).
- Sparse content → generous whitespace; dense content → clear sections. Lists/numbers → structured rows or cards.
- Table layout only (role="presentation", cellpadding="0", cellspacing="0", border="0"), inline CSS, no JS/Flex/Grid.
- Fluid width: 100% / max-width 600px. Body text ≥15px, line-height 1.5–1.6, web-safe fonts, WCAG AA contrast.
- Hidden preheader that summarizes without repeating the subject.
- CTAs as bulletproof <td> table buttons. lang="en" and alt text on images.
- Keep every fact, name, date, figure, and URL exactly as given. Never invent details, links, or unsubscribe text.
- Minimal footer using only provided info.
- Return ONLY raw HTML from <!DOCTYPE html> to </html>. No markdown or commentary."""


TEMPLATE_ARCHETYPES: List[Dict[str, str]] = [
    {
        "id": "editorial",
        "name": "Modern Editorial",
        "description": "Asymmetric masthead, crisp hierarchy, generous whitespace",
        "style_prompt": (
            "Design archetype: Modern Editorial. Use a crisp top accent rule, strong typographic hierarchy, "
            "asymmetric header alignment, clean white canvas, subtle slate dividers, and refined whitespace."
        ),
    },
    {
        "id": "minimalist",
        "name": "Minimalist Executive",
        "description": "Clean monochrome card with a subtle accent bar",
        "style_prompt": (
            "Design archetype: Minimalist Executive. Ultra-clean light gray outer background, refined white "
            "single-column layout, thin left or top accent bar, restrained neutral palette, understated elegance."
        ),
    },
    {
        "id": "bold",
        "name": "Bold Vibrant",
        "description": "High-contrast hero banner with prominent CTA",
        "style_prompt": (
            "Design archetype: Bold Vibrant. Use a deep rich hero header band (navy/indigo or complementary strong color), "
            "high-contrast typography, energetic highlighted callout block, and a bold full-visibility CTA button."
        ),
    },
    {
        "id": "modular",
        "name": "Card Grid",
        "description": "Tinted backdrop with modular content sections",
        "style_prompt": (
            "Design archetype: Structured Card Grid. Soft tinted outer background with distinct rounded white "
            "content modules separated by subtle spacing and light borders, structured rows for key details."
        ),
    },
    {
        "id": "classic",
        "name": "Warm Classic",
        "description": "Serif headings, warm tones, dignified sign-off",
        "style_prompt": (
            "Design archetype: Warm Classic. Use Georgia/serif headings paired with clean sans-serif body text, "
            "warm ivory/cream outer backdrop, deep charcoal or burgundy/forest accent header, and a classic footer."
        ),
    },
]


def _strip_code_fences(raw_html: str) -> str:
    cleaned = raw_html.strip()
    cleaned = re.sub(r"^```(?:html|HTML)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    match = re.search(
        r"(<!DOCTYPE\s+html.*?</html\s*>|<html.*?</html\s*>)",
        cleaned,
        re.IGNORECASE | re.DOTALL,
    )
    if match:
        cleaned = match.group(1)
    return cleaned.strip()


def _strip_name_placeholders(html: str) -> str:
    """Removes {{name}} tokens and cleans up dangling greeting punctuation."""
    cleaned = re.sub(
        r"\b(dear|hi|hello|greetings)\s+\{\{\s*name\s*\}\}\s*[,:!]?",
        "",
        html,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\{\{\s*name\s*\}\}", "", cleaned, flags=re.IGNORECASE)
    return cleaned


def analyze_content(subject: str, content: str) -> Dict[str, Any]:
    text = f"{subject}\n{content}".lower()

    is_transactional = any(k in text for k in (
        "order", "receipt", "invoice", "payment", "shipped", "tracking",
        "confirmation", "purchase", "refund",
    ))
    is_event = any(k in text for k in (
        "invite", "invitation", "rsvp", "event", "webinar", "conference",
        "register", "meetup", "workshop",
    ))
    is_alert = any(k in text for k in (
        "urgent", "alert", "security", "password", "verify",
        "action required", "suspicious", "login", "account locked",
    ))
    is_newsletter = any(k in text for k in (
        "digest", "newsletter", "weekly", "roundup", "update",
        "what's new", "this week",
    ))
    is_promotional = any(k in text for k in (
        "sale", "discount", "offer", "launch", "new product",
        "limited time", "shop now", "get started", "free trial",
    ))

    has_cta = any(k in text for k in (
        "click", "learn more", "shop now", "get started", "claim",
        "download", "register", "rsvp", "buy now", "try free",
    ))
    has_list = bool(re.search(r"(^|\n)\s*[-*•]\s", content, re.M)) or bool(
        re.search(r"(^|\n)\s*\d+[.)]\s", content, re.M)
    )
    has_numbers = bool(re.search(r"\d", content))
    word_count = len(content.split())

    email_type = (
        "transactional" if is_transactional else
        "event" if is_event else
        "alert" if is_alert else
        "newsletter" if is_newsletter else
        "promotional" if is_promotional else
        "general"
    )

    return {
        "type": email_type,
        "has_cta": has_cta,
        "has_list": has_list,
        "has_numbers": has_numbers,
        "length": word_count,
    }


def _ensure_preheader(html: str, content: str) -> str:
    lower = html.lower()
    if "preheader" in lower or "display:none" in lower or "max-height:0" in lower:
        return html

    summary = (content[:110] + "…") if len(content) > 110 else content
    summary = re.sub(r"\s+", " ", summary).strip()
    preheader = (
        '<div style="display:none;font-size:1px;color:#ffffff;line-height:1px;'
        'max-height:0;max-width:0;opacity:0;overflow:hidden;">'
        f"{summary}"
        "</div>"
    )

    body_match = re.search(r"<body[^>]*>", html, re.IGNORECASE)
    if body_match:
        insert_at = body_match.end()
        return html[:insert_at] + preheader + html[insert_at:]
    return preheader + html


def _strip_invented_unsub(html: str) -> str:
    patterns = [
        r'<a[^>]*>\s*(unsubscribe|manage preferences|update preferences|opt[- ]?out)\s*</a>',
        r'unsubscribe\s+from\s+this\s+list',
        r'click\s+here\s+to\s+unsubscribe',
    ]
    cleaned = html
    for pat in patterns:
        cleaned = re.sub(pat, "", cleaned, flags=re.IGNORECASE)
    return cleaned


def _build_system_prompt(include_recipient_name: bool) -> str:
    if include_recipient_name:
        personalization_rule = (
            "- Include a natural personalized greeting at the top of the email body using exactly `{{name}}` "
            "(for example: 'Dear {{name}},' or 'Hi {{name}},'). Do not invent any other name placeholder."
        )
    else:
        personalization_rule = (
            "- Do NOT include the recipient's name or any `{{name}}` placeholder anywhere in the email. "
            "Start directly with the message content without addressing the recipient by name."
        )
    return f"{BASE_SYSTEM_PROMPT}\n{personalization_rule}"


def generate_email_html(
    subject: str,
    content: str,
    design_preferences: Optional[str] = None,
    brand_colors: Optional[List[str]] = None,
    tone: Optional[str] = None,
    include_recipient_name: bool = False,
    style_variant: Optional[str] = None,
) -> str:
    api_key = os.getenv("COHERE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "COHERE_API_KEY is not configured on the server. Add it to your environment variables."
        )

    model = os.getenv("COHERE_MODEL", "command-a-03-2025").strip() or "command-a-03-2025"
    analysis = analyze_content(subject, content)

    clean_content = content.strip()
    if not include_recipient_name:
        clean_content = re.sub(r"\{\{\s*name\s*\}\}", "", clean_content, flags=re.IGNORECASE).strip()

    prefs = (design_preferences or "").strip()
    user_prompt = (
        f"Subject: {subject.strip()}\n"
        f"Email type hint: {analysis['type']}\n"
        f"Content characteristics: CTA={analysis['has_cta']}, "
        f"lists={analysis['has_list']}, numeric data={analysis['has_numbers']}, "
        f"~{analysis['length']} words\n"
    )
    if style_variant:
        user_prompt += f"{style_variant}\n"
    if prefs:
        user_prompt += f"Additional user design preferences: {prefs}\n"
    if brand_colors:
        user_prompt += f"Brand colors (primary first): {', '.join(brand_colors)}\n"
    if tone:
        user_prompt += f"Tone: {tone.strip()}\n"
    user_prompt += f"\nContent:\n{clean_content}"

    temperature = 0.55 if analysis["type"] in ("transactional", "alert") else 0.78
    client = cohere.ClientV2(api_key=api_key)

    try:
        response = client.chat(
            model=model,
            temperature=temperature,
            messages=[
                {"role": "system", "content": _build_system_prompt(include_recipient_name)},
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

    parts = getattr(getattr(response, "message", None), "content", None) or []
    raw_text = "".join(
        getattr(part, "text", "") for part in parts if getattr(part, "text", None)
    )

    html = _strip_code_fences(raw_text)
    if not html or "<html" not in html.lower():
        raise RuntimeError(
            "Cohere returned an empty or invalid HTML response. Please try regenerating."
        )

    html = _ensure_preheader(html, clean_content)
    html = _strip_invented_unsub(html)
    if not include_recipient_name:
        html = _strip_name_placeholders(html)
    return html


def generate_email_templates(
    subject: str,
    content: str,
    design_preferences: Optional[str] = None,
    brand_colors: Optional[List[str]] = None,
    tone: Optional[str] = None,
    include_recipient_name: bool = False,
    count: int = 5,
) -> List[Dict[str, str]]:
    """Generates up to 5 distinct HTML email templates in parallel."""
    selected_archetypes = TEMPLATE_ARCHETYPES[: max(1, min(count, len(TEMPLATE_ARCHETYPES)))]
    results: Dict[int, Dict[str, str]] = {}
    errors: List[str] = []

    def _worker(idx: int, archetype: Dict[str, str]) -> Dict[str, str]:
        html = generate_email_html(
            subject=subject,
            content=content,
            design_preferences=design_preferences,
            brand_colors=brand_colors,
            tone=tone,
            include_recipient_name=include_recipient_name,
            style_variant=archetype["style_prompt"],
        )
        return {
            "index": idx,
            "id": archetype["id"],
            "name": archetype["name"],
            "description": archetype["description"],
            "html": html,
        }

    with ThreadPoolExecutor(max_workers=len(selected_archetypes)) as executor:
        futures = {
            executor.submit(_worker, idx, archetype): idx
            for idx, archetype in enumerate(selected_archetypes)
        }
        for future in as_completed(futures):
            try:
                item = future.result()
                results[item["index"]] = {
                    "id": item["id"],
                    "name": item["name"],
                    "description": item["description"],
                    "html": item["html"],
                }
            except Exception as exc:
                errors.append(str(exc))

    ordered = [results[i] for i in sorted(results.keys())]
    if len(ordered) != len(selected_archetypes):
        detail = errors[0] if errors else "One or more template generations failed."
        raise RuntimeError(
            f"Could not generate all {len(selected_archetypes)} email templates: {detail}"
        )
    return ordered
