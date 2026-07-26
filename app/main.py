from fastapi import FastAPI
from dotenv import load_dotenv
from app.db import run_migrations
from app.api import health, document, query
from fastapi.middleware.cors import CORSMiddleware


# Initialize the application
app = FastAPI(
    title="PDF Chat API",
    description="RAG pipeline built from scratch",
    version="1.0.0"
)

origins = [
    "http://localhost:3000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Load variables from the .env file into the system environment
load_dotenv()

# Run all pending migrations on startup
run_migrations()

# Include the health router
app.include_router(health.router, prefix="/api/v1", tags=["System"])
app.include_router(document.router, prefix="/api/v1", tags=["Documents"])
app.include_router(query.router, prefix="/api/v1", tags=["Query"])
