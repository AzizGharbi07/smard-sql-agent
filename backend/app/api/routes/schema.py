from fastapi import APIRouter, Request

from app.schemas.schema_info import CatalogResponse

router = APIRouter(prefix="/api/v1", tags=["schema"])


@router.get("/schema", response_model=CatalogResponse)
def get_schema_catalog(request: Request) -> CatalogResponse:
    """Return the allowlisted Project 1 SMARD schema catalog and sample questions."""
    return request.app.state.catalog.to_response()
