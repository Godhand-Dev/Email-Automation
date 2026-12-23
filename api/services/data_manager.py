import csv
import io
import re
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import load_workbook

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

EMAIL_HEADER_CANDIDATES = {
    "email",
    "e-mail",
    "email address",
    "mail",
    "recipient",
    "recipient email",
    "work email",
    "user email",
}
NAME_HEADER_CANDIDATES = {
    "name",
    "full name",
    "fullname",
    "first name",
    "firstname",
    "recipient name",
    "contact name",
    "display name",
}


def is_valid_email(email: str) -> bool:
    """Validates basic email structure."""
    return bool(EMAIL_REGEX.match((email or "").strip()))


def _clean_header(header: Any) -> str:
    return str(header or "").strip().lower()


def _clean_display_header(header: Any) -> str:
    return str(header or "").strip()


def _clean_value(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _detect_column(
    headers: List[str],
    candidates: set,
    exclude: Optional[str] = None,
) -> Optional[str]:
    """Finds the best matching column header from normalized header names."""
    for h in headers:
        if h == exclude:
            continue
        if h in candidates:
            return h
    for h in headers:
        if h == exclude:
            continue
        if any(c in h for c in candidates):
            return h
    return None


def _build_columns(raw_headers: List[Any]) -> Tuple[List[int], List[str], List[str]]:
    """
    Normalizes headers while preserving original column order and excluding blank headers.
    Disambiguates duplicate normalized headers so row dictionary keys stay 1:1 with columns.
    Returns: (kept_indices, normalized_columns, display_headers)
    """
    kept_indices: List[int] = []
    columns: List[str] = []
    display_headers: List[str] = []
    seen_counts: Dict[str, int] = {}

    for idx, raw in enumerate(raw_headers):
        display = _clean_display_header(raw)
        normalized = _clean_header(raw)
        if not normalized:
            continue

        count = seen_counts.get(normalized, 0) + 1
        seen_counts[normalized] = count
        if count > 1:
            normalized = f"{normalized} ({count})"
            display = f"{display} ({count})"

        kept_indices.append(idx)
        columns.append(normalized)
        display_headers.append(display)

    return kept_indices, columns, display_headers


def _extract_from_rows(
    headers: List[str],
    rows: List[Dict[str, str]],
) -> Tuple[List[Dict[str, Any]], int, List[str], Optional[str], Optional[str]]:
    """
    Validates, deduplicates, and normalizes rows into recipient dicts.
    Does NOT raise when no email column is auto-detected so users can map columns manually.
    Returns: (valid_recipients, invalid_count, merge_fields, detected_email_col, detected_name_col)
    """
    normalized_headers = [_clean_header(h) for h in headers if _clean_header(h)]
    if not normalized_headers:
        raise ValueError("The uploaded file has no header row.")

    email_col = _detect_column(normalized_headers, EMAIL_HEADER_CANDIDATES)
    name_col = _detect_column(normalized_headers, NAME_HEADER_CANDIDATES, exclude=email_col)

    if not email_col:
        return [], 0, normalized_headers, None, name_col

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

    return valid_recipients, invalid_count, merge_fields, email_col, name_col


def _build_response(
    raw_headers: List[Any],
    raw_data_rows: List[List[Any]],
) -> Dict[str, Any]:
    """Builds the standardized parse response containing columns, rows, hints, and extracted recipients."""
    kept_indices, columns, display_headers = _build_columns(raw_headers)
    if not columns:
        raise ValueError("The uploaded file has no header row.")

    rows: List[Dict[str, str]] = []
    for values in raw_data_rows:
        row_dict = {
            columns[pos]: (_clean_value(values[col_idx]) if col_idx < len(values) else "")
            for pos, col_idx in enumerate(kept_indices)
        }
        if not any(row_dict.values()):
            continue  # Skip completely blank rows
        rows.append(row_dict)

    recipients, invalid_count, merge_fields, email_col, name_col = _extract_from_rows(
        columns, rows
    )

    return {
        "columns": columns,
        "display_headers": display_headers,
        "rows": rows,
        "detected_email_column": email_col,
        "detected_name_column": name_col,
        "recipients": recipients,
        "valid_count": len(recipients),
        "invalid_count": invalid_count,
        "merge_fields": merge_fields,
    }


def parse_csv_bytes(content: bytes) -> Dict[str, Any]:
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

    reader = csv.reader(io.StringIO(decoded))
    all_rows = list(reader)
    if not all_rows or not any(_clean_header(h) for h in all_rows[0]):
        raise ValueError("The uploaded CSV file is missing column headers.")

    return _build_response(all_rows[0], all_rows[1:])


def parse_excel_bytes(content: bytes, filename: str) -> Dict[str, Any]:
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

        if not any(_clean_header(h) for h in all_rows[0]):
            raise ValueError("The uploaded Excel sheet is missing column headers.")

        return _build_response(list(all_rows[0]), [list(r) for r in all_rows[1:]])

    if lower_name.endswith(".xls"):
        try:
            import xlrd
            book = xlrd.open_workbook(file_contents=content)
        except Exception as exc:
            raise ValueError(f"Could not read legacy Excel (.xls) file: {exc}") from exc

        sheet = book.sheet_by_index(0)
        if sheet.nrows == 0:
            raise ValueError("The uploaded .xls sheet is empty.")

        raw_headers = [sheet.cell_value(0, c) for c in range(sheet.ncols)]
        if not any(_clean_header(h) for h in raw_headers):
            raise ValueError("The uploaded .xls sheet is missing column headers.")

        data_rows = [
            [sheet.cell_value(r, c) for c in range(sheet.ncols)]
            for r in range(1, sheet.nrows)
        ]
        return _build_response(raw_headers, data_rows)

    raise ValueError("Unsupported file format. Please upload a .csv, .xlsx, or .xls file.")


def parse_recipients_file(content: bytes, filename: str) -> Dict[str, Any]:
    """Entry point for parsing uploaded recipient spreadsheets."""
    lower = (filename or "").lower()
    if lower.endswith(".csv"):
        return parse_csv_bytes(content)
    if lower.endswith(".xlsx") or lower.endswith(".xls"):
        return parse_excel_bytes(content, filename)
    raise ValueError("Unsupported file format. Allowed formats: .csv, .xlsx, .xls.")
