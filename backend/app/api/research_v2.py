from fastapi import APIRouter

from app.domains.research_v2.contracts import CanonicalMarketSnapshot
from app.domains.research_v2.trend import TrendReport, analyze_trend

router = APIRouter(prefix="/api/v1/research-v2", tags=["research-v2"])


@router.post("/trend", response_model=TrendReport)
def analyze_canonical_trend(snapshot: CanonicalMarketSnapshot) -> TrendReport:
    """Analyze only the caller-supplied immutable canonical snapshot."""

    return analyze_trend(snapshot)
