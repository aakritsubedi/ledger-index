from fastapi import FastAPI
from app.api import health

app = FastAPI(
    title="PDF Chat API",
    description="RAG pipeline built from scratch",
    version="1.0.0"
)

# Include the health router
app.include_router(health.router, prefix="/api/v1", tags=["System"])
