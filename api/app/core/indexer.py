from datetime import datetime
from typing import Dict, List


def normalize_transaction_date(
    value: object,
    *,
    bank_name: str | None = None,
    statement_from: str | None = None,
    statement_to: str | None = None,
) -> str | None:
    """Return a bank transaction date in ISO format.

    Slash dates are ambiguous. Prefer HIMB's month-first format and otherwise
    use the candidate that falls inside the supplied statement period.
    """
    clean_date = str(value or "").split(" ", 1)[0].strip()
    if not clean_date:
        return None

    try:
        return datetime.strptime(clean_date, "%Y-%m-%d").date().isoformat()
    except ValueError:
        pass

    formats = ["%d/%m/%Y", "%d-%m-%Y"]
    normalized_bank = str(bank_name or "").casefold()
    if "himalayan" in normalized_bank or "himb" in normalized_bank:
        formats.insert(0, "%m/%d/%Y")
    elif "/" in clean_date:
        formats.append("%m/%d/%Y")

    candidates = []
    for date_format in formats:
        try:
            candidate = datetime.strptime(clean_date, date_format).date().isoformat()
            if candidate not in candidates:
                candidates.append(candidate)
        except ValueError:
            continue
    if not candidates:
        return None

    if statement_from and statement_to:
        in_period = [
            candidate
            for candidate in candidates
            if statement_from <= candidate <= statement_to
        ]
        if len(in_period) == 1:
            return in_period[0]
    return candidates[0]


def group_by_week(data_rows: List[dict], statement_year: int | str | None = None) -> Dict[str, List[dict]]:
    weekly_buckets = {}
    
    for row in data_rows:
        # 1. Grab the correct key from your Universal Schema
        raw_date = row.get("transaction_date", "")
        
        try:
            # 2. Normalize ISO dates and the DD/MM/YYYY format used by HIMB.
            normalized_date = normalize_transaction_date(raw_date)
            if normalized_date is None:
                raise ValueError("Unsupported transaction date")
            dt = datetime.strptime(normalized_date, "%Y-%m-%d")

            # 3. Generate the bucket key (e.g., "2026-W27")
            year, week, _ = dt.isocalendar()
            week_key = f"{year}-W{week:02d}"
            
        except (ValueError, AttributeError, IndexError):
            # If the date is completely missing or mangled (e.g., a blank row)
            week_key = "Unknown_Date"
            
        if week_key not in weekly_buckets:
            weekly_buckets[week_key] = []
            
        weekly_buckets[week_key].append(row)
        
    return weekly_buckets
