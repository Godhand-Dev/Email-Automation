import csv
import io
import re
from typing import Any, Dict, List, Tuple

from openpyxl import load_workbook

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

EMAIL_HEADER_CANDIDATES = {"email", "e-mail", "email address", "mail", "recipient"}
NAME_HEADER_CANDIDATES = {"name", "full name", "fullname", "first name", "firstname", "recipient name"}


def is_valid_email(email: str) -> bool:
    """Validates basic email structure."""
    return bool(EMAIL_REGEX.match((email or "").strip()))


def _clean_header(header: Any) -> str:
    return str(header or "").strip().lower()


def _clean_value(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _detect_column(headers: List[str], candidates: set) -> str | None:
    """Finds the best matching column header from normalized header names."""
    for h in headers:
        if h in candidates:
            return h
    for h in headers:
        if any(c in h for c in candidates):
            return h
    return None


def _extract_from_rows(
    headers: List[str],
    rows: List[Dict[str, str]],
) -> Tuple[List[Dict[str, Any]], int, List[str]]:
    """
    Validates, deduplicates, and normalizes rows into recipient dicts.
    Returns: (valid_recipients, invalid_count, merge_fields)
    """
    normalized_headers = [_clean_header(h) for h in headers if _clean_header(h)]
    if not normalized_headers:
        raise ValueError("The uploaded file has no header row.")

    email_col = _detect_column(normalized_headers, EMAIL_HEADER_CANDIDATES)
    if not email_col:
        raise ValueError(
            "No email column detected. Please include a column named 'email' or 'Email Address'."
        )

    name_col = _detect_column(normalized_headers, NAME_HEADER_CANDIDATES)
    merge_fields = [h for h in normalized_headers if h not in {email_col, name_col}]

    seen_emails = set()
    valid_recipients: List[Dict[str, Any]] = []
    invalid_count = 0

    for raw_row in rows:
        email = _clean_value(raw_row.get(email_col, "")).lower()
        name = _clean_value(raw_row.get(name_col, "")) if name_col else ""

        if not email or not is_valid_email(email):
            invalid_count += 1
            continue

        if email in seen_emails:
            continue

        seen_emails.add(email)
        fields = {
            k: _clean_value(v)
            for k, v in raw_row.items()
            if k in merge_fields and _clean_value(v)
        }
        valid_recipients.append({
            "email": email,
            "name": name,
            "fields": fields,
        })

    return valid_recipients, invalid_count, merge_fields


def parse_csv_bytes(content: bytes) -> Tuple[List[Dict[str, Any]], int, List[str]]:
    """Parses UTF-8 / UTF-8-SIG (Excel CSV) or Latin-1 CSV bytes."""
    decoded = None
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            decoded = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue

    if decoded is None:
        raise ValueError("Unable to decode CSV file. Please save it as UTF-8.")

    sample = decoded[:4096]
    if not sample.strip():
        raise ValueError("The uploaded CSV file is empty.")

    reader = csv.DictReader(io.StringIO(decoded))
    if not reader.fieldnames:
        raise ValueError("The uploaded CSV file is missing column headers.")

    headers = [_clean_header(h) for h in reader.fieldnames]
    rows: List[Dict[str, str]] = []
    for row in reader:
        if not any(_clean_value(v) for v in row.values()):
            continue  # Skip blank rows
        rows.append({_clean_header(k): _clean_value(v) for k, v in row.items() if k})

    return _extract_from_rows(headers, rows)


def parse_excel_bytes(content: bytes, filename: str) -> Tuple[List[Dict[str, Any]], int, List[str]]:
    """Parses .xlsx via openpyxl and legacy .xls via xlrd."""
    lower_name = filename.lower()

    if lower_name.endswith(".xlsx"):
        try:
            wb = load_workbook(filename=io.BytesIO(content), read_only=True, data_only=True)
        except Exception as exc:
            raise ValueError(f"Could not read Excel (.xlsx) file: {exc}") from exc

        ws = wb.active
        all_rows = list(ws.iter_rows(values_only=True))
        wb.close()

        if not all_rows:
            raise ValueError("The uploaded Excel sheet is empty.")

        headers = [_clean_header(h) for h in all_rows[0]]
        rows: List[Dict[str, str]] = []
        for values in all_rows[1:]:
            if not any(_clean_value(v) for v in values):
                continue
            row_dict = {
                headers[i]: _clean_value(values[i])
                for i in range(min(len(headers), len(values)))
                if headers[i]
            }
            rows.append(row_dict)

        return _extract_from_rows(headers, rows)

    if lower_name.endswith(".xls"):
        try:
            import xlrd
            book = xlrd.open_workbook(file_contents=content)
        except Exception as exc:
            raise ValueError(f"Could not read legacy Excel (.xls) file: {exc}") from exc

        sheet = book.sheet_by_index(0)
        if sheet.nrows == 0:
            raise ValueError("The uploaded .xls sheet is empty.")

        headers = [_clean_header(sheet.cell_value(0, c)) for c in range(sheet.ncols)]
        rows = []
        for r in range(1, sheet.nrows):
            row_vals = [sheet.cell_value(r, c) for c in range(sheet.ncols)]
            if not any(_clean_value(v) for v in row_vals):
                continue
            rows.append({headers[c]: _clean_value(row_vals[c]) for c in range(sheet.ncols) if headers[c]})

        return _extract_from_rows(headers, rows)

    raise ValueError("Unsupported file format. Please upload a .csv, .xlsx, or .xls file.")


def parse_recipients_file(content: bytes, filename: str) -> Dict[str, Any]:
    """Entry point for parsing uploaded recipient spreadsheets."""
    lower = (filename or "").lower()
    if lower.endswith(".csv"):
        recipients, invalid_count, merge_fields = parse_csv_bytes(content)
    elif lower.endswith(".xlsx") or lower.endswith(".xls"):
        recipients, invalid_count, merge_fields = parse_excel_bytes(content, filename)
    else:
        raise ValueError("Unsupported file format. Allowed formats: .csv, .xlsx, .xls.")

    return {
        "recipients": recipients,
        "valid_count": len(recipients),
        "invalid_count": invalid_count,
        "merge_fields": merge_fields,
    }