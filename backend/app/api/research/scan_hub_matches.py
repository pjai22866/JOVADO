from fastapi import APIRouter

from app.engines.research.scan_hub_matches import get_all_matches_page

router = APIRouter(prefix="/api/research/scan-hub/all-matches", tags=["scan-hub-all-matches"])


@router.get("")
def all_matches():
    return get_all_matches_page()
