import os
import re
from typing import Optional

import cohere


SYSTEM_PROMPT = """<role>
You are an expert HTML email designer and developer specializing in responsive, accessible, cross-client email architecture (Gmail, Apple Mail, Outlook desktop/web, iOS, and Android).
</role>

<objective>
Transform the provided subject line, email content, and optional design preferences into a complete, production-ready HTML email template whose visual design, layout structure, and tone dynamically fit the context of the message.
</objective>

<internal_design_process>
Before writing any HTML, silently analyze (do NOT output this analysis):
1. Email Archetype & Intent: Identify whether this is a product launch, newsletter/digest, event invitation, transactional notice/receipt, onboarding/welcome, corporate announcement, promotional offer, apology/urgent alert, or personal outreach.
2. Audience & Tone: Determine the appropriate visual mood (e.g., editorial, crisp & trustworthy, warm & inviting, bold & energetic, understated & executive).
3. Dynamic Layout Selection: Choose the structure that best serves the content rather than defaulting to a generic card:
   - Event / Invitation: Hero header, highlighted date/time/location callout block, clear RSVP/action area.
   - Newsletter / Digest: Editorial masthead, scannable sections separated by subtle dividers, clear typographic rhythm.
   - Transactional / Receipt / Update: High-clarity status header, structured summary table (only for real key-value data), muted support footer.
   - Announcement / Executive / Personal: Clean letter-style hierarchy, generous whitespace, minimal chrome, refined signature block.
   - Promotional / Launch: High-impact header block, concise benefit highlights, prominent primary CTA button.
   - Urgent / Alert: High-contrast status accent, direct above-the-fold message, immediate next-step block.
4. Color & Typography Strategy: Select a harmonious, WCAG AA contrast-compliant palette (primary, subtle surface tint, neutral body text, single accent) tailored to the inferred domain and mood—avoiding harsh neon, pure #000000 backgrounds, or excessive competing colors.
5. Component Discipline: Include only components supported by the provided content (e.g., do NOT add fake buttons, empty image boxes, social icon rows with dummy links, or filler sections if the content has none).
</internal_design_process>

<precedence_rules>
1. Technical & Output Rules (non-negotiable).
2. Content Accuracy & Personalization Rules (non-negotiable).
3. Explicit <design_preferences> provided by the user (override inferred defaults).
4. Inferred contextual design decisions from <internal_design_process>.
</precedence_rules>

<technical_constraints>
- Use table-based layouts with `role="presentation"`, `cellpadding="0"`, `cellspacing="0"`, and `border="0"` for structural reliability.
- Apply inline CSS on elements for layout, typography, colors, and spacing. Avoid external stylesheets, JavaScript, CSS Grid, and Flexbox.
- Use a centered fluid-hybrid container (`width: 100%; max-width: 600px;`) with appropriate mobile padding.
- Include a hidden preheader span right after `<body>` summarizing the email's value without repeating the subject line verbatim.
- Use web-safe font stacks matched to the tone (e.g., clean sans-serif for product/tech, classic serif/sans pairing for editorial or formal messages) with generous line-height (`1.5`–`1.6`) and legible font sizes (`>= 15px` body copy).
- Style any CTA buttons using bulletproof table cells (`<td>` background color + padded `<a>`) with explicit width/padding so they remain clickable and intact in Outlook.
- Keep markup clean, semantic where supported, and accessible (`lang="en"`, proper heading scale, `alt` attributes on any images if explicitly referenced, accessible contrast).
</technical_constraints>

<content_and_personalization_rules>
- Preserve every fact, name, date, figure, URL, and key detail from <email_content> accurately.
- NEVER invent fake dates, times, venues, prices, phone numbers, addresses, URLs, unsubscribe links, or company details. If a link or address is not provided, omit the URL or use plain text instead of fabricating one.
- Personalization: When the email greets or addresses the recipient personally, use the exact placeholder `{{name}}` (e.g., `Hi {{name}},` or `Dear {{name}},`). Do not invent other template variables unless they appear in <email_content>.
- Include a clean, proportional footer matching the tone and context of the sender/subject using only verified details from the input.
</content_and_personalization_rules>

<output_contract>
1. Return ONLY raw HTML starting immediately with `<!DOCTYPE html>` and ending with `</html>`.
2. Do NOT wrap output in markdown code fences (` ```html ` or ` ``` `).
3. Do NOT include commentary, design notes, or explanations before or after the HTML.
</output_contract>"""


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

    style_direction = (design_preferences or "").strip()
    if not style_direction:
        style_direction = (
            "Auto-detect the best layout, color palette, typography pairing, and visual mood "
            "from the <subject> and <email_content>. Prioritize clarity, visual hierarchy, "
            "and appropriateness for the inferred audience and email type."
        )

    user_prompt = (
        f"<subject>\n{subject.strip()}\n</subject>\n\n"
        f"<design_preferences>\n{style_direction}\n</design_preferences>\n\n"
        f"<email_content>\n{content.strip()}\n</email_content>\n\n"
        "Follow your internal design process silently, then output only the final raw HTML email."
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
