from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.screener_service import ScreenerError, ScreenerService

router = APIRouter()
screener_service = ScreenerService()


class ParseRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)


class ScreenFilter(BaseModel):
    field: str
    op: Literal["min", "max"]
    value: float


class ScreenRequest(BaseModel):
    filters: list[ScreenFilter] = []
    sizes: list[str] = []
    sectors: list[str] = []
    industry: str = ""
    sort_by: str = "score"
    sort_order: Literal["desc", "asc"] = "desc"


@router.post("/parse")
def parse_search(request: ParseRequest):
    """Turns a plain-English search into filters. Doesn't run it."""
    try:
        return screener_service.parse(request.query)
    except ScreenerError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.post("/run")
def run_screen(request: ScreenRequest):
    return screener_service.run(request.model_dump())
