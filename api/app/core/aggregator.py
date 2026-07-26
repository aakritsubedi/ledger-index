import hashlib
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.indexer import group_by_week, normalize_transaction_date


_BALANCE_ROW = re.compile(r"^\s*(opening|closing)\s+balance\s*$", re.IGNORECASE)


def _normalized(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def _normalized_bank(value: Any) -> str:
    words = re.findall(r"[a-z0-9]+", _normalized(value))
    while words and words[-1] in {"bank", "limited", "ltd"}:
        words.pop()
    return " ".join(words)


def _decimal(value: Any) -> Decimal:
    text = str(value or "").strip()
    if not text or text in {"-", "—"}:
        return Decimal("0")
    negative = text.startswith("(") and text.endswith(")")
    cleaned = re.sub(r"[^0-9.\-]", "", text)
    try:
        amount = Decimal(cleaned or "0")
        return -amount if negative else amount
    except InvalidOperation:
        return Decimal("0")


def _money(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.01")), "f")


def _date(value: Any) -> str | None:
    return normalize_transaction_date(value)


def _mask_account_number(value: str | None) -> str | None:
    if not value:
        return None
    compact = re.sub(r"\s+", "", value)
    return f"••••{compact[-4:]}" if len(compact) > 4 else f"••••{compact}"


def _account_identity(document: dict) -> tuple[str, str]:
    metadata = document.get("metadata") or {}
    bank = _normalized_bank(metadata.get("bank_name"))
    number = re.sub(r"[^a-zA-Z0-9]", "", str(metadata.get("account_number") or "")).casefold()
    if bank and number:
        raw_identity = f"{bank}|{number}"
    else:
        raw_identity = f"document|{document['id']}"
    digest = hashlib.sha256(raw_identity.encode("utf-8")).hexdigest()[:16]
    return raw_identity, f"acct_{digest}"


def _transaction_key(transaction: dict) -> tuple[str, ...]:
    return (
        _date(transaction.get("transaction_date")) or "",
        _normalized(transaction.get("description")),
        _money(_decimal(transaction.get("amount_in"))),
        _money(_decimal(transaction.get("amount_out"))),
        _money(_decimal(transaction.get("running_balance"))),
    )


def summarize_transactions(transactions: list[dict]) -> dict:
    # Some banks render debit amounts with a minus sign while others use an
    # unsigned value in a dedicated debit column. Direction comes from the
    # column, so totals must use magnitudes consistently.
    inflow = sum((abs(_decimal(row.get("amount_in"))) for row in transactions), Decimal("0"))
    outflow = sum((abs(_decimal(row.get("amount_out"))) for row in transactions), Decimal("0"))
    return {
        "total_inflow": _money(inflow),
        "total_outflow": _money(outflow),
        "transaction_count": len(transactions),
    }


def weekly_index(transactions: list[dict]) -> dict:
    result = {}
    for week, rows in sorted(group_by_week(transactions).items()):
        if week == "Unknown_Date":
            continue
        result[week] = {**summarize_transactions(rows), "transactions": rows}
    return result


def build_batch_result(batch_id: str, documents: list[dict], status: str) -> dict:
    """Merge completed document results into account and global weekly indexes."""
    grouped: dict[str, list[dict]] = defaultdict(list)
    account_ids: dict[str, str] = {}
    result_warnings: list[str] = []

    for document in documents:
        if document.get("status") != "completed":
            continue
        identity, account_id = _account_identity(document)
        grouped[identity].append(document)
        account_ids[identity] = account_id

    accounts = []
    all_by_currency: dict[str, list[dict]] = defaultdict(list)
    global_weeks: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))

    for identity, account_documents in grouped.items():
        account_id = account_ids[identity]
        ordered = sorted(
            account_documents,
            key=lambda item: (
                _date((item.get("metadata") or {}).get("statement_from")) or "9999-12-31"
            ),
        )
        metadata = next((item.get("metadata") for item in ordered if item.get("metadata")), {}) or {}
        warnings = []
        if not metadata.get("account_number") or not metadata.get("bank_name"):
            warning = f"{account_id}: missing bank name or account number; document was not merged"
            warnings.append(warning)
            result_warnings.append(warning)

        seen = set()
        transactions = []
        for document in ordered:
            for transaction in document.get("transactions") or []:
                if _BALANCE_ROW.match(str(transaction.get("description") or "")):
                    continue
                key = _transaction_key(transaction)
                if key not in seen:
                    seen.add(key)
                    normalized_row = dict(transaction)
                    if _date(normalized_row.get("transaction_date")):
                        normalized_row["transaction_date"] = _date(normalized_row["transaction_date"])
                    transactions.append(normalized_row)
        transactions.sort(key=lambda row: _date(row.get("transaction_date")) or "")

        dates = [date for row in transactions if (date := _date(row.get("transaction_date")))]
        statement_froms = [
            value for item in ordered if (value := _date((item.get("metadata") or {}).get("statement_from")))
        ]
        statement_tos = [
            value for item in ordered if (value := _date((item.get("metadata") or {}).get("statement_to")))
        ]
        period_from = min(statement_froms or dates, default=None)
        period_to = max(statement_tos or dates, default=None)
        explicit_opening_balance = next(
            (
                (item.get("metadata") or {}).get("opening_balance")
                for item in ordered
                if (item.get("metadata") or {}).get("opening_balance") not in (None, "")
            ),
            None,
        )
        explicit_closing_balance = next(
            (
                (item.get("metadata") or {}).get("closing_balance")
                for item in reversed(ordered)
                if (item.get("metadata") or {}).get("closing_balance") not in (None, "")
            ),
            None,
        )
        dated_balances = [
            row
            for row in transactions
            if _date(row.get("transaction_date"))
            and row.get("running_balance") not in (None, "")
        ]
        opening_balance = explicit_opening_balance
        closing_balance = explicit_closing_balance
        if opening_balance is None and dated_balances:
            opening_balance = _money(_decimal(dated_balances[0]["running_balance"]))
        if closing_balance is None and dated_balances:
            closing_balance = _money(_decimal(dated_balances[-1]["running_balance"]))
        currency = str(metadata.get("currency") or "UNKNOWN").upper()
        account_weekly_index = weekly_index(transactions)
        totals = summarize_transactions(transactions)
        account = {
            "account_id": account_id,
            "name": metadata.get("account_holder"),
            "account_number": _mask_account_number(metadata.get("account_number")),
            "bank_name": metadata.get("bank_name"),
            "currency": None if currency == "UNKNOWN" else currency,
            "statement_period": {"from": period_from, "to": period_to},
            "opening_balance": opening_balance,
            "closing_balance": closing_balance,
            **totals,
            "covered_weeks": sorted(account_weekly_index),
            "source_documents": [item["id"] for item in ordered],
            "warnings": warnings,
            "weekly_index": account_weekly_index,
        }
        accounts.append(account)
        all_by_currency[currency].extend(transactions)
        for week, week_data in account_weekly_index.items():
            global_weeks[week][account_id].extend(week_data["transactions"])

    combined_index = {}
    for week, week_accounts in sorted(global_weeks.items()):
        account_entries = []
        totals_by_currency: dict[str, list[dict]] = defaultdict(list)
        for account_id, rows in sorted(week_accounts.items()):
            account = next(item for item in accounts if item["account_id"] == account_id)
            currency = account["currency"] or "UNKNOWN"
            totals_by_currency[currency].extend(rows)
            account_entries.append({"account_id": account_id, **summarize_transactions(rows), "transactions": rows})
        combined_index[week] = {
            "accounts": account_entries,
            "summary_by_currency": {
                currency: summarize_transactions(rows)
                for currency, rows in sorted(totals_by_currency.items())
            },
        }

    return {
        "batch_id": batch_id,
        "status": status,
        "total_accounts": len(accounts),
        "covered_weeks": sorted(combined_index),
        "summary_by_currency": {
            currency: summarize_transactions(rows)
            for currency, rows in sorted(all_by_currency.items())
        },
        "warnings": result_warnings,
        "accounts": sorted(accounts, key=lambda item: item["account_id"]),
        "weekly_index": combined_index,
    }
