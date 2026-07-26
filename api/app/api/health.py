from fastapi import APIRouter

router = APIRouter()

@router.get("/health", status_code=200)
async def health_check():
    return {
        "status": "OK",
        "message": "Server is healthy",
        "data": {
            "status": "HEALTHY",
            "message": "Server is healthy"
        } 
    }