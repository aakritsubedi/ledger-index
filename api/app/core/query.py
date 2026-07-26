import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from html import unescape
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.aggregator import summarize_transactions
from app.core.llm import generate_chat_completion


_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_WEEK = re.compile(r"\b(\d{4}-W\d{2})\b", re.IGNORECASE)
_MONTHS = {
    name: number
    for number, names in enumerate(
        [
            (),
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        ]
    )
    for name in names
}
_STOP_WORDS = {
    "a", "about", "above", "account", "all", "amount", "and", "any", "are", "at",
    "analysis", "analyze", "average", "bank", "balance", "behavior", "below", "between",
    "biggest", "breakdown", "by", "calculate", "category", "categories", "closing",
    "column", "columns", "compare", "comparison", "create", "credit", "credits",
    "current", "debit", "debits", "deposit", "deposits", "did", "do", "expense",
    "expenses", "for", "from", "give", "how", "i", "in", "income", "is", "last",
    "display", "distributed", "distribution", "does", "exactly", "format", "frequent",
    "frequency", "general", "greater", "habit", "habits", "highest", "insight", "insights", "largest",
    "least", "less", "like", "list", "look", "make", "maximum", "me", "minimum", "money",
    "month",
    "more", "most", "much", "my", "of", "on", "opening", "out", "over", "paid",
    "overall", "overview", "pattern", "patterns", "payment", "payments", "provide", "received",
    "recurring", "row", "rows", "show", "smallest", "spend", "spent", "summary", "table",
    "tabulate", "tabulated", "tell", "than", "the", "this", "to", "today", "top", "total",
    "transaction", "transactions", "trend", "trends", "typical", "usually",
    "under", "was", "week", "were", "what", "when", "where", "which", "with", "withdraw",
    "withdrawal", "year", "yesterday",
}

_BANK_SUFFIXES = {"bank", "limited", "ltd", "plc"}
_KNOWN_BANK_ALIASES = (
    (
        {"himalayan bank", "himalayan"},
        {"himalayan bank", "himalayan", "himb", "hbl"},
    ),
    (
        {"nabil bank", "nabil"},
        {"nabil bank", "nabil"},
    ),
    (
        {"nepal investment mega bank", "investment mega", "nimb"},
        {"nepal investment mega bank", "investment mega bank", "nimb", "nibl"},
    ),
)
_TOKEN_EQUIVALENTS = {
    "trf": "transfer",
    "xfr": "transfer",
    "ibft": "transfer",
    "transferred": "transfer",
    "transfers": "transfer",
    "breakfast": "food",
    "cafe": "food",
    "dinner": "food",
    "groceries": "food",
    "grocery": "food",
    "icecream": "food",
    "kitchen": "food",
    "lunch": "food",
    "restaurant": "food",
    "tarkari": "food",
    "petrol": "fuel",
    "gasoline": "fuel",
    "esewa": "wallet",
    "fees": "fee",
    "payments": "payment",
}
_HTML_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)


class QueryIntent(BaseModel):
    operation: Literal["list", "sum", "count", "max", "min", "average", "analyze", "balance", "compare"] = Field(
        default="list",
        description="Requested computation; highest/largest means max and lowest/smallest means min",
    )
    direction: Literal["inflow", "outflow", "both", "any"] = "both"
    description_terms: list[str] = Field(
        default_factory=list,
        description="Only merchant, counterparty, narration, or category filters; never operations or question wording",
    )
    bank_names: list[str] = Field(default_factory=list)
    account_names: list[str] = Field(default_factory=list)
    account_last4: list[str] = Field(default_factory=list)
    date_from: str | None = None
    date_to: str | None = None
    weeks: list[str] = Field(default_factory=list)
    amount_operator: Literal["gt", "gte", "lt", "lte", "eq"] | None = None
    amount: str | None = None
    limit: int | None = Field(default=None, ge=1, le=100)
    presentation: Literal["text", "table", "bullets"] = "text"


def build_tree_structure(accounts: list[dict]) -> list[dict]:
    """Build the compact PageIndex tree shown to the intent model."""
    tree = []
    for account in accounts:
        account_id = str(account.get("account_id") or "unknown_account")
        period = account.get("statement_period") or {}
        weeks = []
        for week, week_data in sorted((account.get("weekly_index") or {}).items()):
            transactions = week_data.get("transactions") or []
            transaction_dates = sorted(
                {
                    transaction_date
                    for row in transactions
                    if (transaction_date := _transaction_date(row))
                }
            )
            date_summary = (
                f"{transaction_dates[0]} through {transaction_dates[-1]}"
                if transaction_dates
                else "no dated transactions"
            )
            weeks.append(
                {
                    "node_id": f"{account_id}:{week}",
                    "title": f"Transactions for {week}",
                    "summary": (
                        f"{len(transactions)} transactions from {date_summary}; "
                        f"total inflow {week_data.get('total_inflow', '0.00')} and "
                        f"total outflow {week_data.get('total_outflow', '0.00')} "
                        f"{account.get('currency') or 'currency unknown'}."
                    ),
                }
            )

        tree.append(
            {
                "node_id": account_id,
                "title": (
                    f"{account.get('bank_name') or 'Unknown bank'} account "
                    f"{account.get('account_number') or '(number unavailable)'}"
                ),
                "summary": (
                    f"Account holder {account.get('name') or 'unknown'}; statement period "
                    f"{period.get('from') or 'unknown'} through {period.get('to') or 'unknown'}; "
                    f"{len(weeks)} weekly transaction sections."
                ),
                "nodes": weeks,
            }
        )
    return tree


def extract_query_intent(query: str, tree_structure: list[dict]) -> QueryIntent:
    """Use a short structured model call to separate retrieval from wording."""
    today = date.today().isoformat()
    serialized_tree = json.dumps(tree_structure, ensure_ascii=False)
    intent = generate_chat_completion(
        messages=[
            {
                "role": "system",
                "content": (
                    f"Today is {today}. You are given the PageIndex tree structure of this bank "
                    f"statement — a table-of-contents-style tree where each node has a node_id, "
                    f"title, and summary, and may cover a specific account, statement period, or "
                    f"transaction section:\n{serialized_tree}\n\n"
                    "Convert the question below into a two-part retrieval instruction: which tree "
                    "nodes to open, and what to filter for once they're open. Never answer the "
                    "question itself, never invent a node_id that isn't in the tree above, and "
                    "never invent a filter, date, or account the user didn't ask for.\n\n"

                    "PART 1 — node_list (reasoning-based retrieval, not keyword matching):\n"
                    "- Compare the question to each node's title and summary, not just its title.\n"
                    "- Select every node that could plausibly hold the answer. If the question spans "
                    "a date range, an account, or 'all transactions', include every node that "
                    "overlaps it — prefer over-selecting to under-selecting, since a missed node "
                    "can't be recovered later but an extra one just costs a bit of reading.\n"
                    "- A pattern/trend question ('spending pattern', 'has this grown') generally needs "
                    "multiple periods, not a single node.\n"
                    "- If nothing in the tree matches, return an empty node_list rather than guessing.\n"
                    "- thinking is 1-3 sentences naming which nodes you picked and why.\n\n"

                    "PART 2 — retrieval_intent (filters applied to the text inside the selected nodes):\n"
                    "- description_terms: merchant, counterparty, transaction-description, or spending-"
                    "category concepts only. Never command, presentation, aggregation, or analysis "
                    "words — e.g. highest, lowest, total, tabulate, pattern, look, analyze.\n"
                    "- bank_names: bank references only. account_names: account-holder references only. "
                    "account_last4: last-four digits, only if the user explicitly states them.\n"
                    "- operation: max (highest) | min (lowest) | sum (total/how much) | analyze "
                    "(patterns/trends) | list (show/tabulate everything).\n"
                    "- direction: outflow (spending/debits) | inflow (income/credits) | both (unspecified "
                    "or mixed).\n"
                    "  If the question asks about both income and expenses, credits and debits, or "
                    "money in and money out, direction must be both.\n"
                    "- date_range: {\"start\": ISO date or null, \"end\": ISO date or null} — resolve "
                    "relative dates ('last month', 'this year') against today's date above.\n"
                    "- presentation: table (only if the user asks to see/list/tabulate results) | null.\n\n"

                    "Return only this JSON, nothing else:\n"
                    "{\n"
                    "  \"thinking\": \"\",\n"
                    "  \"node_list\": [],\n"
                    "  \"retrieval_intent\": {\n"
                    "    \"description_terms\": [],\n"
                    "    \"bank_names\": [],\n"
                    "    \"account_names\": [],\n"
                    "    \"account_last4\": [],\n"
                    "    \"operation\": \"list\",\n"
                    "    \"direction\": \"both\",\n"
                    "    \"date_range\": {\"start\": null, \"end\": null},\n"
                    "    \"presentation\": null\n"
                    "  }\n"
                    "}\n\n"

                    "Examples:\n"
                    "- 'highest spending last month' -> node_list = nodes covering last month; "
                    "operation=max, direction=outflow, date_range=last calendar month, description_terms=[]\n"
                    "- 'tabulate all transactions in March' -> node_list = nodes covering March; "
                    "operation=list, presentation=table, date_range=2026-03-01..2026-03-31, description_terms=[]\n"
                    "- 'spending pattern on Amazon' -> node_list = every node with transaction history "
                    "(a pattern needs more than one period); operation=analyze, direction=outflow, "
                    "description_terms=[\"Amazon\"]\n"
                    "- 'how much did I pay Chase in total' -> operation=sum, direction=outflow, "
                    "bank_names=[\"Chase\"], description_terms=[]\n"
                    "- 'transactions on the account ending 4321' -> account_last4=[\"4321\"], operation=list, "
                    "description_terms=[]"
                ),
            },
            {"role": "user", "content": query},
        ],
        response_format=QueryIntent,
        temperature=0,
        max_retries=2,
    )
    if not isinstance(intent, QueryIntent):
        raise TypeError("Expected structured QueryIntent from the LLM client")
    return intent


def _normalized_text(value: Any) -> str:
    text = unescape(_HTML_BREAK.sub(" ", str(value or ""))).casefold()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _stem(token: str) -> str:
    token = _TOKEN_EQUIVALENTS.get(token, token)
    if len(token) > 5 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 5 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 4 and token.endswith("ed"):
        return token[:-2]
    if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _text_tokens(value: Any) -> set[str]:
    raw = str(value or "")
    # PDF line breaks sometimes split a word ("SU<br>MIT") and sometimes
    # separate words. Index both interpretations.
    variants = (_HTML_BREAK.sub(" ", raw), _HTML_BREAK.sub("", raw))
    return {
        _stem(token)
        for variant in variants
        for token in re.findall(r"[a-z0-9]+", unescape(variant).casefold())
        if len(token) >= 2
    }


def _bank_aliases(bank_name: Any) -> set[str]:
    normalized = _normalized_text(bank_name)
    if not normalized:
        return set()
    words = normalized.split()
    core_words = [word for word in words if word not in _BANK_SUFFIXES]
    aliases = {normalized, " ".join(core_words)}
    if len(core_words) > 1:
        aliases.add("".join(word[0] for word in core_words))
    for identifiers, known_aliases in _KNOWN_BANK_ALIASES:
        if any(identifier in normalized for identifier in identifiers):
            aliases.update(known_aliases)
    return {alias for alias in aliases if len(alias) >= 3}


def _phrase_in_text(phrase: str, text: str) -> bool:
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text))


def identify_scope(query: str, today: date | None = None) -> dict:
    """Extract explicit ISO dates, ISO weeks, and named month/year scopes."""
    reference_date = today or date.today()
    dates = sorted(set(_DATE.findall(query)))
    weeks = sorted({value.upper() for value in _WEEK.findall(query)})
    month_ranges = []
    lowered = query.casefold()
    for month_name, month in _MONTHS.items():
        match = re.search(rf"\b{month_name}\s+(\d{{4}})\b", lowered)
        if not match:
            continue
        year = int(match.group(1))
        start = datetime(year, month, 1)
        if month == 12:
            next_month = datetime(year + 1, 1, 1)
        else:
            next_month = datetime(year, month + 1, 1)
        end = next_month - timedelta(days=1)
        month_ranges.append({"from": start.date().isoformat(), "to": end.date().isoformat()})
        break

    for pattern in (
        r"\b(\d{1,2})\s+([a-z]+)\s+(\d{4})\b",
        r"\b([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?[,]?\s+(\d{4})\b",
    ):
        match = re.search(pattern, lowered)
        if not match:
            continue
        if match.group(1).isdigit():
            day, month_name, year = int(match.group(1)), match.group(2), int(match.group(3))
        else:
            month_name, day, year = match.group(1), int(match.group(2)), int(match.group(3))
        month = _MONTHS.get(month_name)
        if month:
            try:
                dates.append(date(year, month, day).isoformat())
            except ValueError:
                pass
        break

    date_range = None
    if dates:
        dates = sorted(set(dates))
        date_range = {"from": dates[0], "to": dates[-1]}
    elif month_ranges:
        date_range = month_ranges[0]
    elif "yesterday" in lowered:
        target = reference_date - timedelta(days=1)
        date_range = {"from": target.isoformat(), "to": target.isoformat()}
    elif "today" in lowered:
        date_range = {"from": reference_date.isoformat(), "to": reference_date.isoformat()}
    elif "last week" in lowered:
        this_monday = reference_date - timedelta(days=reference_date.weekday())
        date_range = {
            "from": (this_monday - timedelta(days=7)).isoformat(),
            "to": (this_monday - timedelta(days=1)).isoformat(),
        }
    elif "this week" in lowered:
        monday = reference_date - timedelta(days=reference_date.weekday())
        date_range = {"from": monday.isoformat(), "to": reference_date.isoformat()}
    elif "last month" in lowered:
        first_this_month = reference_date.replace(day=1)
        last_previous_month = first_this_month - timedelta(days=1)
        first_previous_month = last_previous_month.replace(day=1)
        date_range = {
            "from": first_previous_month.isoformat(),
            "to": last_previous_month.isoformat(),
        }
    elif "this month" in lowered:
        date_range = {"from": reference_date.replace(day=1).isoformat(), "to": reference_date.isoformat()}
    return {"dates": dates, "weeks": weeks, "date_range": date_range}


def match_accounts(query: str, accounts: list[dict]) -> list[dict]:
    normalized_query = _normalized_text(query)
    query_tokens = set(normalized_query.split())
    scored = []
    for account in accounts:
        score = 0
        account_id = _normalized_text(account.get("account_id"))
        if account_id and _phrase_in_text(account_id, normalized_query):
            score = max(score, 100)

        account_digits = re.sub(r"\D", "", str(account.get("account_number") or ""))
        if len(account_digits) >= 4 and account_digits[-4:] in re.findall(r"\d{4,}", query):
            score = max(score, 100)

        for alias in _bank_aliases(account.get("bank_name")):
            if _phrase_in_text(alias, normalized_query):
                score = max(score, 80 + min(len(alias), 15))
            elif " " not in alias and len(alias) >= 4:
                if any(SequenceMatcher(None, alias, token).ratio() >= 0.82 for token in query_tokens):
                    score = max(score, 70)

        holder = _normalized_text(account.get("name"))
        if holder and _phrase_in_text(holder, normalized_query):
            score = max(score, 40)
        if score:
            scored.append((score, account))

    if not scored:
        known_aliases = {
            alias
            for _, aliases in _KNOWN_BANK_ALIASES
            for alias in aliases
        }
        known_bank_mentioned = any(
            _phrase_in_text(alias, normalized_query) for alias in known_aliases
        )
        specific_bank_phrase = re.search(
            r"\b([a-z]{3,}(?:\s+[a-z]{3,}){0,2})\s+bank\b", normalized_query
        )
        if known_bank_mentioned or (
            specific_bank_phrase
            and set(specific_bank_phrase.group(1).split()) - _STOP_WORDS
        ):
            return []
        return accounts
    strongest = max(score for score, _ in scored)
    threshold = 70 if strongest >= 70 else strongest
    return [account for score, account in scored if score >= threshold]


def _transaction_date(row: dict) -> str:
    return str(row.get("transaction_date") or "").split(" ", 1)[0]


def _query_terms(query: str, accounts: list[dict]) -> set[str]:
    terms = {_stem(term) for term in re.findall(r"[a-zA-Z]{3,}", query.casefold())}
    month_names = set(_MONTHS)
    metadata_terms = set()
    for account in accounts:
        metadata_terms.update(_text_tokens(account.get("bank_name")))
        for alias in _bank_aliases(account.get("bank_name")):
            metadata_terms.update(_text_tokens(alias))
        metadata_terms.update(_text_tokens(account.get("name")))
    return terms - {_stem(word) for word in _STOP_WORDS} - month_names - metadata_terms


def _direction(query: str) -> str | None:
    words = _text_tokens(query)
    outflow = bool(words & {"spend", "spent", "paid", "debit", "withdraw", "withdrawal", "expense"})
    inflow = bool(words & {"receive", "receiv", "income", "credit", "deposit", "salary", "refund"})
    if outflow == inflow:
        return None
    return "outflow" if outflow else "inflow"


def _has_amount(row: dict, field: str) -> bool:
    cleaned = re.sub(r"[^0-9.\-]", "", str(row.get(field) or ""))
    try:
        return abs(float(cleaned or "0")) > 0
    except ValueError:
        return False


def _description_score(terms: set[str], description: Any) -> int:
    description_terms = _text_tokens(description)
    score = 0
    for term in terms:
        if term in description_terms:
            score += 3
        elif len(term) >= 4 and any(
            len(candidate) >= 4 and SequenceMatcher(None, term, candidate).ratio() >= 0.82
            for candidate in description_terms
        ):
            score += 2
        elif any(
            len(term) >= 3
            and term in candidate
            and len(candidate) <= len(term) + 6
            for candidate in description_terms
        ):
            score += 1
    return score


def _amount_constraint(query: str) -> tuple[str, Decimal] | None:
    normalized = re.sub(r"\s+", " ", query.casefold().replace(",", "")).strip()
    operators = (
        (r"(?:above|over|more than|greater than)\s+(?:npr |usd |rs )?([0-9]+(?:\.[0-9]+)?)", "gt"),
        (r"(?:at least|minimum)\s+(?:npr |usd |rs )?([0-9]+(?:\.[0-9]+)?)", "gte"),
        (r"(?:below|under|less than)\s+(?:npr |usd |rs )?([0-9]+(?:\.[0-9]+)?)", "lt"),
        (r"(?:at most|maximum)\s+(?:npr |usd |rs )?([0-9]+(?:\.[0-9]+)?)", "lte"),
        (r"exactly\s+(?:npr |usd |rs )?([0-9]+(?:\.[0-9]+)?)", "eq"),
    )
    for pattern, operator in operators:
        match = re.search(pattern, normalized)
        if match:
            try:
                return operator, Decimal(match.group(1))
            except InvalidOperation:
                return None
    return None


def scope_from_intent(intent: QueryIntent) -> dict:
    """Validate and execute only the date scope supplied by the intent model."""
    scope = {"dates": [], "weeks": [], "date_range": None}
    weeks = [week.upper() for week in intent.weeks if _WEEK.fullmatch(week)]
    if weeks:
        scope["weeks"] = sorted(set(weeks))
    if (
        intent.date_from
        and intent.date_to
        and _DATE.fullmatch(intent.date_from)
        and _DATE.fullmatch(intent.date_to)
        and intent.date_from <= intent.date_to
    ):
        scope["date_range"] = {"from": intent.date_from, "to": intent.date_to}
    return scope


def match_accounts_from_intent(intent: QueryIntent, accounts: list[dict]) -> list[dict]:
    """Apply model-extracted account hints using deterministic fuzzy matching."""
    hints = [*intent.bank_names, *intent.account_names, *intent.account_last4]
    if not hints:
        return accounts
    return match_accounts(" ".join(hints), accounts)


def _transaction_amount(row: dict, direction: str | None) -> Decimal:
    fields = ("amount_out",) if direction == "outflow" else ("amount_in",) if direction == "inflow" else ("amount_out", "amount_in")
    amounts = []
    for field in fields:
        cleaned = re.sub(r"[^0-9.\-]", "", str(row.get(field) or ""))
        try:
            amounts.append(abs(Decimal(cleaned or "0")))
        except InvalidOperation:
            continue
    return max(amounts, default=Decimal("0"))


def _matches_amount(row: dict, constraint: tuple[str, Decimal], direction: str | None) -> bool:
    operator, target = constraint
    amount = _transaction_amount(row, direction)
    return {
        "gt": amount > target,
        "gte": amount >= target,
        "lt": amount < target,
        "lte": amount <= target,
        "eq": amount == target,
    }[operator]


def retrieve_knowledge(
    query: str,
    accounts: list[dict],
    scope: dict,
    intent: QueryIntent | None = None,
) -> dict:
    scoped_rows = []
    selected_weeks = set(scope["weeks"])
    date_range = scope["date_range"]
    for account in accounts:
        for week, week_data in account.get("weekly_index", {}).items():
            if selected_weeks and week not in selected_weeks:
                continue
            for row in week_data.get("transactions", []):
                row_date = _transaction_date(row)
                if date_range and not (date_range["from"] <= row_date <= date_range["to"]):
                    continue
                scoped_rows.append({**row, "account_id": account["account_id"], "week": week})

    direction = (
        None if intent and intent.direction in {"any", "both"}
        else intent.direction if intent
        else _direction(query)
    )
    filtered_rows = scoped_rows
    if direction == "outflow":
        filtered_rows = [row for row in filtered_rows if _has_amount(row, "amount_out")]
    elif direction == "inflow":
        filtered_rows = [row for row in filtered_rows if _has_amount(row, "amount_in")]

    amount_constraint = None
    if intent and intent.amount_operator and intent.amount is not None:
        try:
            amount_constraint = (intent.amount_operator, Decimal(intent.amount.replace(",", "")))
        except InvalidOperation:
            amount_constraint = None
    elif not intent:
        amount_constraint = _amount_constraint(query)
    if amount_constraint:
        filtered_rows = [
            row for row in filtered_rows if _matches_amount(row, amount_constraint, direction)
        ]

    if intent:
        terms = {
            token
            for value in intent.description_terms
            for token in _text_tokens(value)
        }
    else:
        terms = _query_terms(query, accounts)
    ranked = []
    for position, row in enumerate(filtered_rows):
        score = _description_score(terms, row.get("description"))
        if score:
            ranked.append((score, position, row))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    if ranked and len(terms) > 1 and ranked[0][0] >= 2 * len(terms):
        # When at least one row strongly matches the complete multi-term
        # request, discard weaker rows that only matched one incidental word.
        ranked = [item for item in ranked if item[0] >= 2 * len(terms)]
    matched_rows = [row for _, _, row in ranked]
    if matched_rows:
        selected_rows = matched_rows
        retrieval_mode = "description_match"
    elif terms:
        selected_rows = []
        retrieval_mode = "no_description_match"
    else:
        selected_rows = filtered_rows
        retrieval_mode = "date_account_and_direction_scope" if direction else "date_and_account_scope"

    operation = intent.operation if intent else "list"
    if selected_rows and operation in {"max", "min"}:
        selected_rows = sorted(
            selected_rows,
            key=lambda row: _transaction_amount(row, direction),
            reverse=operation == "max",
        )[: intent.limit or 1]
        retrieval_mode = f"operation_{operation}"
    return {
        "transactions": selected_rows,
        "candidate_transaction_count": len(scoped_rows),
        "filtered_transaction_count": len(filtered_rows),
        "retrieval_mode": retrieval_mode,
        "direction": direction,
        "amount_filter": (
            {"operator": amount_constraint[0], "amount": str(amount_constraint[1])}
            if amount_constraint
            else None
        ),
        "operation": operation,
        "query_terms": sorted(terms),
    }


def compute_facts(transactions: list[dict], accounts: list[dict]) -> dict:
    currency_by_account = {
        account["account_id"]: account.get("currency") or "UNKNOWN" for account in accounts
    }
    by_currency: dict[str, list[dict]] = defaultdict(list)
    for row in transactions:
        by_currency[currency_by_account.get(row.get("account_id"), "UNKNOWN")].append(row)
    return {
        "summary_by_currency": {
            currency: summarize_transactions(rows)
            for currency, rows in sorted(by_currency.items())
        },
        "transaction_count": len(transactions),
    }


def build_answer_context(
    query: str,
    scope: dict,
    accounts: list[dict],
    knowledge: dict,
    facts: dict,
    intent: QueryIntent | None = None,
) -> str:
    safe_accounts = [
        {
            key: account.get(key)
            for key in (
                "account_id", "name", "account_number", "bank_name", "currency",
                "statement_period", "opening_balance", "closing_balance", "covered_weeks",
            )
        }
        for account in accounts
    ]
    payload: dict[str, Any] = {
        "question": query,
        "query_intent": intent.model_dump() if intent else None,
        "identified_scope": scope,
        "accounts": safe_accounts,
        "computed_facts": facts,
        "transactions": knowledge["transactions"][:100],
        "transactions_truncated": len(knowledge["transactions"]) > 100,
    }
    return json.dumps(payload, ensure_ascii=False)


def generate_query_answer(context: str) -> str:
    today = date.today().isoformat()
    return str(
        generate_chat_completion(
            messages=[
                {
                    "role": "system",
                    "content": (
                        f"Today's date is {today}. Use this as the reference date for relative "
                        "date language in the user's question. "
                        "Answer questions about bank statement data using only the supplied JSON. "
                        "Use computed_facts for totals, preserve currency labels, mention uncertainty "
                        "or missing data, and do not invent transactions or account details. Follow the "
                        "requested presentation format; when the user asks to tabulate or show a table, "
                        "return a Markdown table with one row per supplied transaction. Be concise."
                    ),
                },
                {"role": "user", "content": context},
            ],
            temperature=0,
        )
    )


def fallback_answer(facts: dict) -> str:
    summaries = []
    for currency, totals in facts.get("summary_by_currency", {}).items():
        summaries.append(
            f"{currency}: {totals['total_inflow']} in, {totals['total_outflow']} out "
            f"across {totals['transaction_count']} transaction(s)"
        )
    if not summaries:
        return "No matching transactions were found in the selected batch data."
    return "Computed from the matching statement transactions: " + "; ".join(summaries) + "."
