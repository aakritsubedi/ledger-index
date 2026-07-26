from pathlib import Path

from app.models.documents import (
    get_batch_documents,
    get_pending_documents,
    save_bank_profile,
    save_batch_result,
    save_document_error,
    save_document_result,
    update_document_status,
)
from app.core.aggregator import build_batch_result
from app.core.pdfs import to_markdown, write_markdown, cleanup_markdown, translate_to_universal_schema
from app.core.indexer import group_by_week, normalize_transaction_date
from app.core.profiler import generate_bank_profile

# Ensure the local output directory exists
OUTPUT_DIR = Path("outputs")
OUTPUT_DIR.mkdir(exist_ok=True)

def process_pdf_batch(batch_id: str):
    """
    Background job to process uploaded PDFs.
    """
    print(f"Starting background processing for batch: {batch_id}")
    
    # 1. Fetch all pending documents for this batch from SQLite
    pending_docs = get_pending_documents(batch_id)

    batch_dir = OUTPUT_DIR / batch_id
    batch_dir.mkdir(exist_ok=True)
    for doc_id, file_path, filename in pending_docs:
        try:
            # Mark as processing
            update_document_status(doc_id, 'processing')
            print(f"Processing document {doc_id} at {file_path}")

            # Convert the PDF into markdown
            markdown = to_markdown(file_path=file_path)

            # Save this markdown to file
            save_filename = f"{batch_dir}/{filename}"
            write_markdown(
                filepath=save_filename,
                markdown_content=markdown
            )

            # 2. Profile the banking information
            bank_profile = generate_bank_profile(
                full_markdown=markdown,
                source_filename=filename,
            )
            save_bank_profile(doc_id, bank_profile)
            print(f"Saved bank profile for document {doc_id}")

            # 3. Cleanup markdown
            clean_markdown = cleanup_markdown(
                full_markdown=markdown,
                bank_profile=bank_profile
            )

            # 4. Translate to universal schema
            translated_schema = translate_to_universal_schema(
                clean_markdown=clean_markdown,
                bank_profile=bank_profile
            )
            for row in translated_schema:
                normalized_date = normalize_transaction_date(
                    row.get("transaction_date"),
                    bank_name=bank_profile.bank_name,
                    statement_from=bank_profile.statement_from,
                    statement_to=bank_profile.statement_to,
                )
                if normalized_date:
                    row["transaction_date"] = normalized_date

            # 5. Preparing PageIndex
            # 5a. Parse the raw dates: Date Normalization and group by date
            weekly_data = group_by_week(
                data_rows=translated_schema
            )

            metadata = {
                "account_holder": bank_profile.account_holder,
                "account_number": bank_profile.account_number,
                "bank_name": bank_profile.bank_name,
                "currency": bank_profile.currency,
                "statement_from": bank_profile.statement_from,
                "statement_to": bank_profile.statement_to,
                "opening_balance": bank_profile.opening_balance,
                "closing_balance": bank_profile.closing_balance,
            }
            save_document_result(doc_id, metadata, translated_schema, weekly_data)
            
            # Mark as completed
            update_document_status(doc_id, 'completed')
            print(f"Finished document {doc_id}")
            
        except Exception as e:
            print(f"Error processing {doc_id}: {e}")
            save_document_error(doc_id, str(e))

    documents = get_batch_documents(batch_id)
    completed = sum(item["status"] == "completed" for item in documents)
    failed = sum(item["status"] == "failed" for item in documents)
    if completed and failed:
        batch_status = "partially_completed"
    elif completed:
        batch_status = "completed"
    else:
        batch_status = "failed"
    batch_result = build_batch_result(batch_id, documents, batch_status)
    save_batch_result(batch_id, batch_status, batch_result)
            
    print(f"Batch {batch_id} complete.")
