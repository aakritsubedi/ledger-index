from fastapi import FastAPI
from app.api import health, document
from app.db import run_migrations
from dotenv import load_dotenv


# Initialize the application
app = FastAPI(
    title="PDF Chat API",
    description="RAG pipeline built from scratch",
    version="1.0.0"
)

# Load variables from the .env file into the system environment
load_dotenv()

# Run all pending migrations on startup
run_migrations()

# Include the health router
app.include_router(health.router, prefix="/api/v1", tags=["System"])
app.include_router(document.router, prefix="/api/v1", tags=["Documents"])
