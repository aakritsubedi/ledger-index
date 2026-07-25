import uuid
import shutil
from pathlib import Path
from typing import List
from fastapi import APIRouter, UploadFile, File, BackgroundTasks, HTTPException

from app.models.documents import (
    get_batch,
    get_batch_result,
    insert_batch,
    insert_document,
)
from app.core.tasks.process_pdf import process_pdf_batch

router = APIRouter()

# Ensure the local upload directory exists
UPLOAD_DIR = Path("local_uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

@router.post("/upload-docs")
async def upload_docs(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...)
):
    if not files: 
        raise HTTPException(status_code=400, detail="No files provided")

    batch_id = str(uuid.uuid4())
    save_file_info = []

    file_dir = UPLOAD_DIR / batch_id
    file_dir.mkdir(exist_ok=True)

    processed_file_count = 0
    for file in files:
        # Only accept PDfs
        if not file.filename or not file.filename.lower().endswith(".pdf"):
            continue

        # Create a safe, unique filename to prevent collisions
        random_uuid = uuid.uuid4()
        safe_filename = f"{random_uuid}_{file.filename}"
        file_path = file_dir / safe_filename

        # Save the file to local disks
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        # Save to DB
        doc_id = insert_document(
            batch_id=batch_id,
            filename=file.filename,
            file_path=str(
                file_path
            )
        )

        save_file_info.append({
            "id": doc_id,
            "filename": file.filename,
            "filepath": file_path,
            "batch_id": batch_id,
        })
        processed_file_count += 1

    if not save_file_info:
        raise HTTPException(
            status_code=400,
            detail="No valid PDF file found"
        )

    insert_batch(batch_id, processed_file_count)

    # Pass the batch_id to background task 
    background_tasks.add_task(
        process_pdf_batch,
        batch_id
    )

    return {
        "status": "OK",
        "message": "Successfully saved and queue for processing",
        "data": {
            "total_no_of_files": len(files),
            "only_pdf_files": processed_file_count,
            "batch_id": batch_id,
            "saved_file_info": save_file_info
        }
    }


@router.get("/batches/{batch_id}")
def batch_status(batch_id: str):
    batch = get_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found")
    return {"status": "OK", "data": batch}


@router.get("/batches/{batch_id}/result")
def batch_result(batch_id: str):
    batch, result = get_batch_result(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found")
    if result is None:
        raise HTTPException(status_code=409, detail="Batch result is not ready")
    return {"status": "OK", "data": result}
