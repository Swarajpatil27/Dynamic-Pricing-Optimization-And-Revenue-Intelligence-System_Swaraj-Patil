from datetime import datetime
from typing import Optional
import numpy as np
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.product import Product
from app.ml.model_loader import get_demand_model
from app.services.competitor_monitoring import (
    generate_pricing_comparison_report,
    sync_live_market_to_db,
)

router = APIRouter(prefix="/api/v1/revenue-optimization", tags=["Revenue Optimization"])

CATEGORY_MAP = {
    "Electronics": 0,
    "Apparel": 1,
    "Beauty": 2,
    "Fragrances": 3,
    "Furniture": 4,
    "Home & Kitchen": 5,
}


def _detect_season() -> tuple[float, str]:
    month = datetime.now().month
    if month in (11, 12):
        return 1.50, "Holiday Rush (1.5x)"
    if month in (10, 1):
        return 1.25, "Peak Demand (1.25x)"
    if month in (6, 7):
        return 1.10, "Mid-Year Boost (1.1x)"
    if month in (2, 3):
        return 0.80, "Off-Peak Season (0.8x)"
    return 1.00, "Standard Market (1.0x)"


def _predict_30d_units(
    cat_idx: int,
    selling_price: float,
    competitor_price: float,
    season_mult: float,
    elasticity: float,
    strategy: str,
) -> float:
    active_model = get_demand_model()
    sp = max(float(selling_price), 0.01)
    cp = max(float(competitor_price), 0.01)
    price_ratio = sp / cp

    if active_model is not None:
        features = np.array([[cat_idx, 30, sp, cp, price_ratio, season_mult, 0]], dtype=float)
        base_units = max(30.0, float(active_model.predict(features)[0]))
    else:
        base_daily = {0: 36, 1: 60, 2: 75, 3: 30, 4: 12, 5: 42}.get(cat_idx, 30)
        base_units = max(30.0, base_daily * 30 * season_mult)

    # Blend strategy-specific competitive elasticity adjustment around market median
    strat_adj = 1.0
    if price_ratio > 1.0:
        strat_adj = max(0.55, 1.0 + ((price_ratio - 1.0) * elasticity * 0.45))
    elif strategy == "aggressive_volume" and price_ratio < 1.0:
        strat_adj = min(1.35, 1.0 + ((1.0 - price_ratio) * 0.6))

    return max(30.0, base_units * strat_adj)


@router.get("/simulate")
def simulate_revenue_and_margins(
    product_name: str = Query("Apple iPhone Charger"),
    current_price: float = Query(19.99),
    cost_price: float = Query(13.99),
    price_adjustment_pct: float = Query(0.0),
    strategy: str = Query("balanced"),  # "aggressive_volume", "balanced", "premium_margin"
    use_live_market: bool = Query(True),
    force_refresh: bool = Query(False),
    db: Session = Depends(get_db),
):
    """
    Real-time Revenue Optimization & Margin Intelligence.

    Automatically combines:
    1. Live SQLite catalog metadata (category, stock_level, cost/price)
    2. Real-time competitor market benchmark via SerpApi Google Shopping (15-min cache)
    3. Trained RandomForest Demand Model across the full elasticity curve
    4. Auto-detected seasonality regime
    """
    safe_current = max(float(current_price), 0.01)
    safe_cost = max(float(cost_price), 0.0)

    # Lookup live product metadata from DB for category/stock context
    product = (
        db.query(Product)
        .filter(Product.name.ilike(product_name.strip()))
        .first()
    )
    category_name = product.category if product else "Electronics"
    stock_level = int(product.stock_level) if product else 40
    cat_idx = CATEGORY_MAP.get(category_name, 0)
    competitor_price = float(product.competitor_price) if (product and product.competitor_price) else safe_current * 1.03

    season_mult, season_label = _detect_season()

    # Fetch real-time live market benchmark via SerpApi (shared 15-min cache!)
    data_source = "catalog_benchmark"
    live_market = None
    if use_live_market:
        try:
            report = generate_pricing_comparison_report(
                product_name=product_name,
                our_price=safe_current,
                cost_price=safe_cost,
                force_refresh=force_refresh,
                db=db,
            )
            sync_live_market_to_db(db, product_name, safe_current, report)
            summary = report.get("summary") or {}
            median_p = summary.get("median_competitor_price") or summary.get("average_competitor_price")
            if median_p and float(median_p) > 0:
                competitor_price = float(median_p)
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
            print(f"Warning: Live market fetch failed during revenue optimization: {e}")

    elasticity_map = {
        "aggressive_volume": -1.8,
        "balanced": -1.35,
        "premium_margin": -0.85,
    }
    elasticity = elasticity_map.get(strategy, -1.35)

    # Real ML baseline 30D metrics at current selling price
    base_units_30d = _predict_30d_units(cat_idx, safe_current, competitor_price, season_mult, elasticity, strategy)
    base_daily_units = max(1, int(round(base_units_30d / 30.0)))
    base_unit_margin = round(safe_current - safe_cost, 2)
    base_margin_pct = round((base_unit_margin / safe_current) * 100, 1)
    base_revenue_30d = round(base_units_30d * safe_current, 2)
    base_profit_30d = round(base_units_30d * base_unit_margin, 2)

    # Real ML simulated metrics at selected price adjustment
    sim_price = max(0.01, round(safe_current * (1.0 + (price_adjustment_pct / 100.0)), 2))
    sim_units_30d = _predict_30d_units(cat_idx, sim_price, competitor_price, season_mult, elasticity, strategy)
    sim_daily_units = max(1, int(round(sim_units_30d / 30.0)))
    sim_unit_margin = round(sim_price - safe_cost, 2)
    sim_margin_pct = round((sim_unit_margin / sim_price) * 100, 1)
    sim_revenue_30d = round(sim_units_30d * sim_price, 2)
    sim_profit_30d = round(sim_units_30d * sim_unit_margin, 2)
    revenue_delta = round(sim_revenue_30d - base_revenue_30d, 2)
    profit_delta = round(sim_profit_30d - base_profit_30d, 2)

    # Real ML simulation curve (-20% to +25%) to discover true optimal price point
    simulation_curve = []
    best_point = None
    for step in range(-20, 25, 5):
        step_p = max(0.01, round(safe_current * (1.0 + step / 100.0), 2))
        step_u = _predict_30d_units(cat_idx, step_p, competitor_price, season_mult, elasticity, strategy)
        step_rev = round(step_u * step_p, 2)
        step_prof = round(step_u * (step_p - safe_cost), 2)
        pt = {
            "adjustment": f"{step:+d}%",
            "adjustment_pct": step,
            "price": step_p,
            "projected_units_30d": int(round(step_u)),
            "projected_revenue": step_rev,
            "projected_profit": step_prof,
        }
        simulation_curve.append(pt)
        if step_p >= safe_cost * 1.05:
            if best_point is None or (
                (step_rev > best_point["projected_revenue"]) if strategy == "aggressive_volume"
                else (step_prof > best_point["projected_profit"])
            ):
                best_point = pt

    if best_point is None:
        best_point = simulation_curve[4]  # 0% fallback

    # Real-time strategy recommendations using live competitor price & ML predictions
    def _build_strategy(name: str, target_price: float, obj: str, strat_key: str):
        sp = round(max(safe_cost * 1.06, target_price), 2)
        st_el = elasticity_map[strat_key]
        st_units = _predict_30d_units(cat_idx, sp, competitor_price, season_mult, st_el, strat_key)
        vol_pct = round(((st_units - base_units_30d) / base_units_30d) * 100) if base_units_30d > 0 else 0
        margin_p = round(((sp - safe_cost) / sp) * 100, 1) if sp > 0 else 0.0
        return {
            "name": name,
            "suggested_price": sp,
            "expected_volume_change": f"{vol_pct:+d}%",
            "expected_units_30d": int(round(st_units)),
            "projected_profit_30d": round(st_units * (sp - safe_cost), 2),
            "margin_pct": margin_p,
            "objective": obj,
        }

    penetration_target = min(safe_current * 0.94, competitor_price * 0.96)
    skimming_target = max(safe_current * 1.12, competitor_price * 1.04)

    strategies = [
        _build_strategy("Market Penetration", penetration_target, "Beat Market & Max Volume", "aggressive_volume"),
        _build_strategy("Profit Maximization (AI Live Optimal)", best_point["price"], "ML + Live Market Optimum", "balanced"),
        _build_strategy("Premium Skimming", skimming_target, "High Margin per Unit", "premium_margin"),
    ]

    return {
        "product_name": product_name,
        "category": category_name,
        "stock_level": stock_level,
        "data_source": data_source,
        "detected_season": season_label,
        "competitor_price_used": round(competitor_price, 2),
        "live_market": live_market,
        "optimal_recommendation": {
            "optimal_price": best_point["price"],
            "adjustment_pct": best_point["adjustment_pct"],
            "projected_revenue_30d": best_point["projected_revenue"],
            "projected_profit_30d": best_point["projected_profit"],
            "profit_uplift_vs_current": round(best_point["projected_profit"] - base_profit_30d, 2),
        },
        "base_metrics": {
            "selling_price": safe_current,
            "cost_price": safe_cost,
            "unit_margin": base_unit_margin,
            "margin_pct": base_margin_pct,
            "daily_volume": base_daily_units,
            "projected_revenue_30d": base_revenue_30d,
            "projected_profit_30d": base_profit_30d,
        },
        "simulation": {
            "price_adjustment_pct": price_adjustment_pct,
            "simulated_price": sim_price,
            "unit_margin": sim_unit_margin,
            "margin_pct": sim_margin_pct,
            "daily_volume": sim_daily_units,
            "simulated_revenue_30d": sim_revenue_30d,
            "simulated_profit_30d": sim_profit_30d,
            "revenue_delta": revenue_delta,
            "profit_delta": profit_delta,
        },
        "strategies": strategies,
        "simulation_curve": simulation_curve,
    }