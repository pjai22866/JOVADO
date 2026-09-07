from fastapi import APIRouter

from app.engines.research.sector_heatmap import compute_sector_performance

router = APIRouter(prefix="/api/research/sectors", tags=["sector-heatmap"])


@router.get("/performance")
def sector_performance(days: int = 20, min_volume: int = 1_000_000,
                        min_stocks_per_sector: int = 5,
                        include_nifty_compare: bool = True):
    return compute_sector_performance(
        days=days, min_volume=min_volume,
        min_stocks_per_sector=min_stocks_per_sector,
        include_nifty_compare=include_nifty_compare,
    )
