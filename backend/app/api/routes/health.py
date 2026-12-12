from fastapi import APIRouter

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check():
    """Return the service health status."""
    return {
        "status": "healthy",
        "application": "SiteSightAI Backend",
    }
