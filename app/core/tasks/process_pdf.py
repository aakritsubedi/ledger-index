from app.models.documents import get_pending_documents, update_document_status
import time

def process_pdf_batch(batch_id: str):
    """
    Background job to process uploaded PDFs.
    """
    print(f"Starting background processing for batch: {batch_id}")
    
    # 1. Fetch all pending documents for this batch from SQLite
    pending_docs = get_pending_documents(batch_id)
    
    for doc_id, file_path in pending_docs:
        try:
            # Mark as processing
            update_document_status(doc_id, 'processing')
            print(f"Processing document {doc_id} at {file_path}")
            
            # --- SKELETON: RAG PIPELINE GOES HERE ---
            # 1. convert_pdf_to_markdown(file_path)
            # 2. chunk_markdown(...)
            # 3. index_and_save(...)
            
            # Simulating heavy work for now
            time.sleep(2) 
            
            # Mark as completed
            update_document_status(doc_id, 'completed')
            print(f"Finished document {doc_id}")
            
        except Exception as e:
            print(f"Error processing {doc_id}: {e}")
            update_document_status(doc_id, 'failed')
            
    print(f"Batch {batch_id} complete.")