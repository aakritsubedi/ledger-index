import sqlite3
from contextlib import contextmanager

DB_PATH = "pdf_rag.db"

## Define the schema in chronological order
MIGRATIONS = [
    {
        "version": 1,
        "name": "create_document_table",
        "sql": """
            CREATE TABLE documents (
                id TEXT PRIMARY KEY,
                upload_batch_id TEXT,
                filename TEXT,
                file_path TEXT,
                status TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """
    },
    {
        "version": 2,
        "name": "add_bank_profile_to_documents",
        "sql": """
            ALTER TABLE documents ADD COLUMN bank_profile_json TEXT
        """
    }
]

@contextmanager
def get_db():
    """
    Context manager to handle database connection safely.
    """
    conn = sqlite3.connect(DB_PATH)

    # Return rows as dict instead of tuples for easier access 
    conn.row_factory = sqlite3.Row

    try:
        yield conn
    finally:
        conn.close()

def run_migrations():
    """
    Check applied migrations and runs any pending schema changes
    """
    with get_db() as conn:
        cursor = conn.cursor()

        # 1. Ensure the migrations tracking table exists
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT
                applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()

        # 2. Get the highest applied migration version
        cursor.execute("""
            SELECT MAX(version) as max_version FROM schema_migrations
        """)
        result = cursor.fetchone()
        current_version = result["max_version"] if result["max_version"] is not None else 0

        # 3. Apply any migrations that are newer than current version
        for migration in MIGRATIONS:
            if migration["version"] > current_version:
                print(f"Applying migration v{migration['version']}: {migration['name']}")
                try:
                    # Execute the schema change
                    cursor.execute(migration["sql"])

                    # Record that this migration was applied successfully
                    cursor.execute(
                        "INSERT INTO schema_migrations (version, name) VALUES (?, ?)",
                        (migration["version"], migration["name"])
                    )
                    conn.commit()
                except Exception as e:
                    print(f"Migration v{migration['version']} failed: {e}")
                    conn.rollback()
                    raise
                    
        print("Database is up to date.")
