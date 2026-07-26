import uuid
import json
from typing import Optional

from app.core.indexer import normalize_transaction_date
from app.core.profiler import BankProfile

from app.db import get_db

def insert_document(batch_id: str, filename: str, file_path: str) -> str:
    """
    Insert a new document record and return its unique ID
    """
    doc_id = str(uuid.uuid4())

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
        """
            INSERT INTO documents (id, upload_batch_id, filename, file_path, status)
            VALUES (?, ?, ?, ?, ?)
            """,
            (doc_id, batch_id, filename, file_path, "PENDING")
        )
        conn.commit()

    return doc_id


def insert_batch(batch_id: str, total_documents: int) -> None:
    with get_db() as conn:
        conn.execute(
            "INSERT INTO upload_batches (id, status, total_documents) VALUES (?, ?, ?)",
            (batch_id, "processing", total_documents),
        )
        conn.commit()

def get_pending_documents(batch_id: str) -> list:
    """Returns a list of tuples (id, file_path) for pending docs."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, file_path, filename FROM documents WHERE upload_batch_id = ? AND status = ?', 
            (batch_id, 'PENDING')
        )

        return [(row["id"], row["file_path"], row["filename"]) for row in cursor.fetchall()]
        
def update_document_status(doc_id: str, status: str):
    """Updates the status of a specific document."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE documents SET status = ? WHERE id = ?', (status, doc_id))
        conn.commit()


def save_document_error(doc_id: str, error: str) -> None:
    with get_db() as conn:
        conn.execute(
            """
            UPDATE documents
            SET status = 'failed', processing_error = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (error, doc_id),
        )
        conn.commit()


def save_bank_profile(doc_id: str, profile: BankProfile) -> None:
    """Persist a document's complete bank profile as JSON."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE documents
            SET bank_profile_json = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (profile.model_dump_json(), doc_id),
        )
        if cursor.rowcount != 1:
            raise ValueError(f"Document not found: {doc_id}")
        conn.commit()


def get_bank_profile(doc_id: str) -> Optional[BankProfile]:
    """Load a document's bank profile, or return None if it has none yet."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT bank_profile_json FROM documents WHERE id = ?",
            (doc_id,),
        )
        row = cursor.fetchone()

    if row is None:
        raise ValueError(f"Document not found: {doc_id}")
    if not row["bank_profile_json"]:
        return None
    return BankProfile.model_validate_json(row["bank_profile_json"])


def _with_ledger_balance_fallbacks(
    metadata: dict, transactions: list[dict]
) -> dict:
    """Fill absent statement balances from the earliest/latest ledger rows."""
    result = dict(metadata)

    def is_provided(value: object) -> bool:
        return value is not None and str(value).strip() != ""

    needs_opening = not is_provided(result.get("opening_balance"))
    needs_closing = not is_provided(result.get("closing_balance"))
    if not needs_opening and not needs_closing:
        return result

    dated_balances = []
    for position, transaction in enumerate(transactions):
        running_balance = transaction.get("running_balance")
        if not is_provided(running_balance):
            continue
        transaction_date = normalize_transaction_date(
            transaction.get("transaction_date"),
            bank_name=result.get("bank_name"),
            statement_from=result.get("statement_from"),
            statement_to=result.get("statement_to"),
        )
        if transaction_date:
            dated_balances.append((transaction_date, position, running_balance))

    if not dated_balances:
        return result

    dated_balances.sort(key=lambda item: (item[0], item[1]))
    if needs_opening:
        result["opening_balance"] = dated_balances[0][2]
    if needs_closing:
        result["closing_balance"] = dated_balances[-1][2]
    return result


def save_document_result(
    doc_id: str, metadata: dict, transactions: list[dict], weekly_index: dict
) -> None:
    metadata = _with_ledger_balance_fallbacks(metadata, transactions)
    with get_db() as conn:
        cursor = conn.execute(
            """
            UPDATE documents
            SET metadata_json = ?, transactions_json = ?, weekly_index_json = ?,
                processing_error = NULL, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                json.dumps(metadata),
                json.dumps(transactions),
                json.dumps(weekly_index),
                doc_id,
            ),
        )
        if cursor.rowcount != 1:
            raise ValueError(f"Document not found: {doc_id}")
        conn.commit()


def _loads(value: Optional[str], default):
    return json.loads(value) if value else default


def get_batch_documents(batch_id: str) -> list[dict]:
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, filename, status, metadata_json, transactions_json,
                   weekly_index_json, processing_error
            FROM documents WHERE upload_batch_id = ? ORDER BY created_at, id
            """,
            (batch_id,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "filename": row["filename"],
            "status": row["status"].lower(),
            "metadata": _loads(row["metadata_json"], {}),
            "transactions": _loads(row["transactions_json"], []),
            "weekly_index": _loads(row["weekly_index_json"], {}),
            "error": row["processing_error"],
        }
        for row in rows
    ]


def save_batch_result(batch_id: str, status: str, result: dict) -> None:
    with get_db() as conn:
        cursor = conn.execute(
            """
            UPDATE upload_batches
            SET status = ?, result_json = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (status, json.dumps(result), batch_id),
        )
        if cursor.rowcount != 1:
            raise ValueError(f"Batch not found: {batch_id}")
        conn.commit()


def get_batch(batch_id: str) -> Optional[dict]:
    with get_db() as conn:
        batch = conn.execute(
            "SELECT * FROM upload_batches WHERE id = ?", (batch_id,)
        ).fetchone()
    if batch is None:
        return None
    documents = get_batch_documents(batch_id)
    counts = {"pending": 0, "processing": 0, "completed": 0, "failed": 0}
    for document in documents:
        counts[document["status"]] = counts.get(document["status"], 0) + 1
    return {
        "batch_id": batch["id"],
        "status": batch["status"],
        "total_documents": batch["total_documents"],
        "document_counts": counts,
        "failures": [
            {"document_id": item["id"], "filename": item["filename"], "error": item["error"]}
            for item in documents
            if item["status"] == "failed"
        ],
        "created_at": batch["created_at"],
        "updated_at": batch["updated_at"],
    }


def get_batch_result(batch_id: str) -> tuple[Optional[dict], Optional[dict]]:
    with get_db() as conn:
        batch = conn.execute(
            "SELECT * FROM upload_batches WHERE id = ?", (batch_id,)
        ).fetchone()
    if batch is None:
        return None, None
    return dict(batch), _loads(batch["result_json"], None)


def save_conversation_message(
    batch_id: str,
    request_id: str,
    role: str,
    content: str,
    metadata: Optional[dict] = None,
) -> dict:
    """Persist one side of a batch conversation idempotently."""
    if role not in {"user", "assistant"}:
        raise ValueError(f"Unsupported conversation role: {role}")

    message_id = str(uuid.uuid4())
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO conversation_messages
                (id, batch_id, request_id, role, content, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(batch_id, request_id, role) DO UPDATE SET
                content = excluded.content,
                metadata_json = excluded.metadata_json
            """,
            (
                message_id,
                batch_id,
                request_id,
                role,
                content,
                json.dumps(metadata) if metadata is not None else None,
            ),
        )
        row = conn.execute(
            """
            SELECT id, batch_id, request_id, role, content, metadata_json, created_at
            FROM conversation_messages
            WHERE batch_id = ? AND request_id = ? AND role = ?
            """,
            (batch_id, request_id, role),
        ).fetchone()
        conn.commit()
    return {
        "id": row["id"],
        "batch_id": row["batch_id"],
        "request_id": row["request_id"],
        "role": row["role"],
        "content": row["content"],
        "metadata": _loads(row["metadata_json"], None),
        "created_at": row["created_at"],
    }


def get_conversation_messages(batch_id: str) -> list[dict]:
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, batch_id, request_id, role, content, metadata_json, created_at
            FROM conversation_messages
            WHERE batch_id = ?
            ORDER BY created_at, rowid
            """,
            (batch_id,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "batch_id": row["batch_id"],
            "request_id": row["request_id"],
            "role": row["role"],
            "content": row["content"],
            "metadata": _loads(row["metadata_json"], None),
            "created_at": row["created_at"],
        }
        for row in rows
    ]
