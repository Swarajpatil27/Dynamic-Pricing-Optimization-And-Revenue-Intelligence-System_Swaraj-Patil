from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.competitor import CompetitorPriceLog
from app.services.competitor_monitoring import (
    generate_pricing_comparison_report,
    sync_live_market_to_db,
)

router = APIRouter(
    prefix="/api/v1/competitors",
    tags=["Competitor Intelligence"],
)


@router.get("/comparison-report")
def comparison_report(
    product_name: str = Query("Apple iPhone Charger"),
    our_price: float = Query(19.99),
    cost_price: float = Query(13.99),
    force_refresh: bool = Query(False),
    db: Session = Depends(get_db),
):
    """
    Real-time competitor price comparison.

    Fetches live market prices via SerpApi Google Shopping (cached 15 min),
    with fallback to parallel DuckDuckGo scraping and market estimates.
    Uses real persisted SQLite history for trend charts when available.
    """
    safe_price = max(float(our_price), 0.01)
    safe_cost = max(float(cost_price), 0.0)

    report = generate_pricing_comparison_report(
        product_name=product_name,
        our_price=safe_price,
        cost_price=safe_cost,
        force_refresh=force_refresh,
        db=db,
    )

    sync_live_market_to_db(db, product_name, safe_price, report)
    return report


@router.get("/history")
def get_competitor_history(
    product_name: str = Query(...),
    limit: int = Query(40, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Returns persisted real-time competitor price observations for a product."""
    logs = (
        db.query(CompetitorPriceLog)
        .filter(CompetitorPriceLog.product_name.ilike(f"%{product_name.strip()}%"))
        .order_by(CompetitorPriceLog.captured_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": log.id,
            "product_id": log.product_id,
            "product_name": log.product_name,
            "platform": log.platform_name,
            "competitor_price": log.competitor_price,
            "our_price": log.our_price,
            "price_difference": log.price_difference,
            "is_undercutting": log.is_undercutting,
            "stock_status": log.stock_status,
            "rating": log.seller_rating,
            "captured_at": log.captured_at.isoformat() if log.captured_at else None,
        }
        for log in logs
    ]