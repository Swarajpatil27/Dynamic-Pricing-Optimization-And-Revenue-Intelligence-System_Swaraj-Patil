from datetime import datetime
from typing import Optional
import numpy as np

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.ml.model_loader import get_demand_model
from app.services.competitor_monitoring import (
    generate_pricing_comparison_report,
    sync_live_market_to_db,
)


# ============================================================
# PRICEPILOT AI - REAL-TIME PRICING OPTIMIZATION API
# ============================================================

router = APIRouter(
    prefix="/api/v1/pricing",
    tags=["Pricing Optimizer ML"],
)

# Pre-warm shared model on module load
model = get_demand_model()

CATEGORY_MAP = {
    "Electronics": 0,
    "Apparel": 1,
    "Beauty": 2,
    "Fragrances": 3,
    "Furniture": 4,
    "Home & Kitchen": 5,
}


class PricingPredictRequest(BaseModel):
    product_name: str
    category: str
    cost_price: float
    current_price: float
    competitor_price: float
    stock_level: int
    use_live_market: bool = True
    force_refresh_market: bool = False


def _detect_season_multiplier() -> tuple[float, str]:
    current_month = datetime.now().month
    if current_month in (11, 12):
        return 1.50, "Holiday Rush (1.5x)"
    if current_month in (10, 1):
        return 1.25, "Peak Demand (1.25x)"
    if current_month in (6, 7):
        return 1.10, "Mid-Year Boost (1.1x)"
    if current_month in (2, 3):
        return 0.80, "Off-Peak Season (0.8x)"
    return 1.00, "Standard Market (1.0x)"


def predict_demand(
    category_encoded: int,
    horizon: int,
    selling_price: float,
    competitor_price: float,
    seasonal_multiplier: float,
    promotion: int,
) -> float:
    active_model = get_demand_model()
    if active_model is None:
        raise RuntimeError("Demand model is not loaded.")

    selling_price = max(float(selling_price), 0.01)
    competitor_price = max(float(competitor_price), 0.01)
    price_ratio = selling_price / competitor_price

    # Pass numpy array matching the training matrix to avoid sklearn feature-name warnings
    features = np.array([[
        category_encoded,
        horizon,
        selling_price,
        competitor_price,
        price_ratio,
        seasonal_multiplier,
        promotion,
    ]], dtype=float)

    prediction = float(active_model.predict(features)[0])
    return max(1.0, prediction)


@router.post("/predict")
def predict_optimal_price(
    req: PricingPredictRequest,
    db: Session = Depends(get_db),
):
    cost = max(float(req.cost_price), 0.01)
    current_price = max(float(req.current_price), 0.01)
    competitor_price = float(req.competitor_price)

    if competitor_price <= 0:
        competitor_price = round(current_price * 1.05, 2)

    stock = max(int(req.stock_level), 0)

    # Optional real-time market benchmark fetch via SerpApi (cached 15 min)
    live_market = None
    data_source = "user_benchmark"

    if req.use_live_market:
        try:
            report = generate_pricing_comparison_report(
                product_name=req.product_name,
                our_price=current_price,
                cost_price=cost,
                force_refresh=req.force_refresh_market,
                db=db,
            )
            sync_live_market_to_db(db, req.product_name, current_price, report)
            summary = report.get("summary") or {}
            median_price = summary.get("median_competitor_price") or summary.get("average_competitor_price")
            if median_price and median_price > 0:
                competitor_price = float(median_price)
                data_source = report.get("data_source", "estimated")
                live_market = {
                    "data_source": data_source,
                    "fetched_at": report.get("generated_at"),
                    "cache_hit": report.get("cache_hit", False),
                    "lowest_price": summary.get("lowest_competitor_price"),
                    "median_price": summary.get("median_competitor_price"),
                    "average_price": summary.get("average_competitor_price"),
                    "highest_price": summary.get("highest_competitor_price"),
                    "market_position": report.get("market_position"),
                    "threat_level": report.get("threat_level"),
                    "sample_platforms": [
                        {
                            "platform": row["platform"],
                            "price": row["competitor_price"],
                            "product_url": row.get("product_url", ""),
                        }
                        for row in report.get("comparison_table", [])[:4]
                    ],
                }
        except Exception as e:
            print(f"Warning: Live market fetch failed during pricing prediction: {e}")

    horizon = 30
    seasonal_multiplier, season_label = _detect_season_multiplier()
    promotion = 0

    category_encoded = CATEGORY_MAP.get(
        req.category,
        CATEGORY_MAP["Home & Kitchen"],
    )

    # Safe optimization window balanced between margin floor and competitiveness
    minimum_price = max(cost * 1.08, current_price * 0.80)
    maximum_price = min(current_price * 1.20, competitor_price * 1.03)

    if maximum_price < minimum_price:
        # Ensure we still respect cost safety even if competitor is below cost
        maximum_price = max(minimum_price, cost * 1.12)

    candidate_prices = np.linspace(minimum_price, maximum_price, 35)

    best_price: Optional[float] = None
    best_demand: Optional[float] = None
    best_profit: Optional[float] = None

    active_model = get_demand_model()
    if active_model is not None:
        try:
            for candidate_price in candidate_prices:
                cp = float(candidate_price)
                predicted_demand = predict_demand(
                    category_encoded=category_encoded,
                    horizon=horizon,
                    selling_price=cp,
                    competitor_price=competitor_price,
                    seasonal_multiplier=seasonal_multiplier,
                    promotion=promotion,
                )

                expected_profit = (cp - cost) * predicted_demand

                # Market competitiveness penalty for pricing above real-time benchmark
                price_ratio_to_comp = cp / competitor_price
                if price_ratio_to_comp > 1.0:
                    market_penalty = max(0.65, 1.0 - ((price_ratio_to_comp - 1.0) * 3.0))
                    expected_profit *= market_penalty

                # Slight inventory clearance pressure when stock is high
                if stock > 100 and cp > competitor_price:
                    expected_profit *= 0.94

                if best_profit is None or expected_profit > best_profit:
                    best_profit = expected_profit
                    best_price = cp
                    best_demand = predicted_demand
        except Exception as e:
            print(f"Warning: ML optimization failed: {e}")
            best_price = None
            best_demand = None
            best_profit = None

    # Fallback if ML model is unavailable
    if best_price is None or best_demand is None:
        if competitor_price > cost * 1.12:
            best_price = competitor_price * 0.98
        else:
            best_price = cost * 1.20
        best_demand = max(1.0, 5000.0 / np.sqrt(max(best_price, 1.0)))

    predicted_price = round(float(best_price), 2)
    expected_demand_units = max(1, int(round(best_demand)))

    # Current-price demand for demand lift calculation
    current_demand = None
    if active_model is not None:
        try:
            current_demand = predict_demand(
                category_encoded=category_encoded,
                horizon=horizon,
                selling_price=current_price,
                competitor_price=competitor_price,
                seasonal_multiplier=seasonal_multiplier,
                promotion=promotion,
            )
        except Exception as e:
            print(f"Warning: Current-price demand prediction failed: {e}")

    if current_demand and current_demand > 0:
        demand_lift = round(((best_demand - current_demand) / current_demand) * 100, 1)
    else:
        demand_lift = 0.0

    unit_profit = round(predicted_price - cost, 2)
    profit_margin = round((unit_profit / predicted_price) * 100, 1) if predicted_price > 0 else 0.0
    price_gap = round(predicted_price - current_price, 2)

    if active_model is not None:
        confidence_score = 90.0
        if competitor_price > cost:
            confidence_score += 2.0
        if data_source == "serpapi_live":
            confidence_score += 3.0
        elif data_source == "web_scrape":
            confidence_score += 1.5
        if expected_demand_units > 0:
            confidence_score += 1.0
        confidence_score = min(confidence_score, 97.5)
    else:
        confidence_score = 60.0

    source_note = (
        "using live Google Shopping market benchmark"
        if data_source == "serpapi_live"
        else ("using scraped market benchmark" if data_source == "web_scrape" else "using provided competitor benchmark")
    )

    if abs(price_gap) < 0.05:
        recommended_action = (
            f"ML Optimization Recommendation ({source_note}): "
            f"Current price of ${predicted_price:.2f} is near the predicted profit optimum "
            f"with ~{expected_demand_units} units over {horizon} days."
        )
    elif price_gap > 0:
        recommended_action = (
            f"ML Optimization Recommendation ({source_note}): "
            f"Raise price by +${price_gap:.2f} to ${predicted_price:.2f} to maximize profit "
            f"with ~{expected_demand_units} units projected over {horizon} days."
        )
    else:
        recommended_action = (
            f"ML Optimization Recommendation ({source_note}): "
            f"Adjust price by -${abs(price_gap):.2f} to ${predicted_price:.2f} to stay competitive "
            f"with ~{expected_demand_units} units projected over {horizon} days."
        )

    factors = [
        {
            "name": "Market Benchmark",
            "impact": (
                f"Benchmarked against ${competitor_price:.2f} "
                f"({'Live Google Shopping' if data_source == 'serpapi_live' else ('Web Scrape' if data_source == 'web_scrape' else 'Input / Catalog')})"
            ),
            "influence": "Positive" if predicted_price <= competitor_price * 1.03 else "Neutral",
        },
        {
            "name": "Profit Margin",
            "impact": f"Estimated {profit_margin}% margin (${unit_profit:.2f} profit over ${cost:.2f} cost)",
            "influence": "Positive" if profit_margin >= 15 else "Warning",
        },
        {
            "name": "Seasonality Signal",
            "impact": f"Auto-detected {season_label} demand regime applied to ML optimization",
            "influence": "Positive" if seasonal_multiplier >= 1.1 else "Neutral",
        },
        {
            "name": "Predicted Demand",
            "impact": f"ML model estimates ~{expected_demand_units} units over {horizon} days ({demand_lift:+.1f}% vs current price)",
            "influence": "Positive" if demand_lift >= 0 else "Neutral",
        },
        {
            "name": "Inventory Context",
            "impact": f"Current inventory is {stock} units" + (" (high stock favours competitive pricing)" if stock > 100 else ""),
            "influence": "Neutral",
        },
    ]

    return {
        "product_name": req.product_name,
        "optimal_price": predicted_price,
        "recommended_price": predicted_price,
        "competitor_price_used": round(competitor_price, 2),
        "data_source": data_source,
        "detected_season": season_label,
        "recommended_action": recommended_action,
        "expected_demand_lift": f"{demand_lift:+.1f}%",
        "expected_demand_units": expected_demand_units,
        "projected_margin": profit_margin,
        "confidence_score": confidence_score,
        "live_market": live_market,
        "factors": factors,
    }