import time
from pathlib import Path

from app.models.documents import (
    get_pending_documents,
    save_bank_profile,
    update_document_status,
)
from app.core.pdfs import to_markdown, write_markdown, cleanup_markdown, translate_to_universal_schema
from app.core.indexer import extract_logical_sections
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
            bank_profile = generate_bank_profile(full_markdown=markdown)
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

            print({
                "name": "JSON",
                "data": translated_schema
            })

            # 2. Extract logical sections based on structure
            """
            This phase happens once per document when it is uploaded.
            - Header Parsing: Your Python script reads the Markdown string and uses the headers (#, ##) to split the document into a tree of distinct sections (nodes).
            - Node Creation: Every section gets a unique ID (e.g., node_4a91).
            - Summary Generation: A fast, cheap LLM (like gpt-4o-mini) reads each section and generates a 1-sentence summary.
            - Tree Persistence: The document is saved to disk as a JSON object containing the node_id, title, summary, and the full content.
            """
            raw_nodes = extract_logical_sections(
                md_text=markdown
            )

            # 3. Generate summaries to build the navigable TOC
            # indexed_nodes = enrich_nodes_with_metadata(raw_node=raw_nodes)


            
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
