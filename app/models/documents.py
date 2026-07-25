import uuid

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

def get_pending_documents(batch_id: str) -> list:
    """Returns a list of tuples (id, file_path) for pending docs."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, file_path FROM documents WHERE upload_batch_id = ? AND status = ?', 
            (batch_id, 'PENDING')
        )

        return [(row["id"], row["file_path"]) for row in cursor.fetchall()]
        
def update_document_status(doc_id: str, status: str):
    """Updates the status of a specific document."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE documents SET status = ? WHERE id = ?', (status, doc_id))
        conn.commit()
    