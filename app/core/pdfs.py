import re
import pymupdf4llm
from pathlib import Path
from dataclasses import dataclass

from app.core.profiler import BankProfile

@dataclass(frozen=True)
class MarkdownTable:
    headers: list[str]
    rows: list[list[str]]


_TABLE_SEPARATOR_CELL = re.compile(r"^:?-{3,}:?$")
_HTML_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)


def _split_table_row(line: str) -> list[str]:
    """Split the simple GFM tables produced by pymupdf4llm."""
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return [cell.strip() for cell in row.split("|")]


def _is_table_separator(line: str) -> bool:
    cells = _split_table_row(line)
    return bool(cells) and all(_TABLE_SEPARATOR_CELL.fullmatch(cell) for cell in cells)


def _iter_markdown_tables(markdown: str):
    """Yield (start, end, table) for each complete GFM table in markdown."""
    lines = markdown.splitlines()
    i = 0
    while i + 1 < len(lines):
        if "|" not in lines[i] or not _is_table_separator(lines[i + 1]):
            i += 1
            continue

        headers = _split_table_row(lines[i])
        rows = []
        end = i + 2
        while end < len(lines) and lines[end].lstrip().startswith("|"):
            values = _split_table_row(lines[end])
            if len(values) == len(headers):
                rows.append(values)
            end += 1
        yield i, end, MarkdownTable(headers=headers, rows=rows)
        i = end


def _looks_like_label(value: str) -> bool:
    value = _HTML_BREAK.sub(" ", value).strip()
    if not value:
        return False
    words = value.rstrip(":").split()
    return value.endswith(":") or (
        len(words) <= 5
        and not any(char.isdigit() for char in value)
        and len(value) <= 40
    )


def _normalize_header(value: str) -> str:
    """Normalize visual header differences without knowing a bank's wording."""
    value = _HTML_BREAK.sub(" ", value).casefold()
    return re.sub(r"[^\w]+", " ", value).strip()


def normalize_key_value_tables(markdown: str) -> str:
    """Render layout-derived key/value grids as fields, not data tables.

    PDF extractors often mistake two aligned pairs such as ``Account: value``
    and ``Date: value`` for a four-column table. Such a grid has labels in every
    even column, unlike a real transaction table.
    """
    lines = markdown.splitlines()
    replacements = []
    for start, end, table in _iter_markdown_tables(markdown):
        all_rows = [table.headers, *table.rows]
        width = len(table.headers)
        if width < 2 or width % 2 or not all_rows:
            continue

        label_cells = [row[index] for row in all_rows for index in range(0, width, 2)]
        populated_labels = [cell for cell in label_cells if cell.strip()]
        colon_ratio = sum(cell.rstrip().endswith(":") for cell in populated_labels) / len(
            populated_labels
        )
        if (
            len(populated_labels) < 2
            or colon_ratio < 0.4
            or not all(_looks_like_label(cell) for cell in populated_labels)
        ):
            continue

        fields = []
        for row in all_rows:
            for index in range(0, width, 2):
                label = row[index].strip().rstrip(":").strip()
                value = row[index + 1].strip()
                if label and value:
                    fields.append(f"- **{label}:** {value}")
        replacements.append((start, end, fields))

    for start, end, replacement in reversed(replacements):
        lines[start:end] = replacement
    result = "\n".join(lines)
    if markdown.endswith("\n"):
        result += "\n"
    return result


def to_markdown(file_path: str):
    md_text = pymupdf4llm.to_markdown(str(file_path))

    return normalize_key_value_tables(md_text)

def write_markdown(filepath: str, markdown_content: str):
    md_path_str = str(Path(filepath).with_suffix(".md"))
    with open(f"{md_path_str}", "w", encoding="utf-8") as file:
        file.write(markdown_content)

    return True

def cleanup_markdown(full_markdown: str, bank_profile: BankProfile) -> str:
    cleaned_markdown = full_markdown

    # 1. Remove the junk header and footer
    for noise_pattern in bank_profile.headers_and_footers:
        cleaned_markdown = re.sub(
            re.escape(noise_pattern), "", cleaned_markdown, flags=re.IGNORECASE
        )

    # Keep repeated page-level tables intact. Removing only their header and
    # separator leaves orphaned pipe rows, which is invalid Markdown. The
    # schema translator safely identifies and merges matching tables instead.
    return cleaned_markdown

def translate_to_universal_schema(clean_markdown: str, bank_profile: BankProfile) -> list[dict]:
    """
    Parses a clean Markdown table and maps its columns to the Universal Schema.
    """
    column_mapping = {
        _normalize_header(mapping.bank_column_name): mapping.mapped_to
        for mapping in bank_profile.column_mappings
    }

    # A statement can contain summary tables before the transaction table and
    # can repeat the transaction table on every page. Select tables by their
    # mapped headers rather than by their position in the document.
    candidates = []
    for _, _, table in _iter_markdown_tables(clean_markdown):
        matched = sum(
            _normalize_header(header) in column_mapping for header in table.headers
        )
        candidates.append((matched, table))
    if not candidates:
        return []

    best_score = max(score for score, _ in candidates)
    # One coincidental header match is not enough to classify a table as the
    # transaction ledger. Real ledgers normally map at least two columns.
    if best_score < 2:
        return []

    minimum_score = max(2, best_score - 1)
    data_rows = []
    for score, table in candidates:
        # Allow a page to omit one column while rejecting unrelated tables.
        if score < minimum_score or score / len(table.headers) < 0.5:
            continue
        mapped_headers = [
            column_mapping.get(
                _normalize_header(header),
                re.sub(r"[^a-z0-9]+", "_", header.lower()).strip("_"),
            )
            for header in table.headers
        ]
        for row_values in table.rows:
            row_dict = {
                key: value
                for key, value in zip(mapped_headers, row_values)
                if key != "ignore"
            }
            data_rows.append(row_dict)

    return data_rows
