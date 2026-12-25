import os
import re
import time
import random
import statistics
import requests
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from urllib.parse import quote_plus
from bs4 import BeautifulSoup
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(BASE_DIR, ".env"))

SERPAPI_KEY = os.getenv("SERPAPI_KEY", "").strip()

# Cache live market results for 15 minutes to preserve SerpApi quota
MARKET_CACHE: Dict[str, Dict[str, Any]] = {}
MARKET_CACHE_TTL_SECONDS = 900

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

PLATFORM_SEARCH_TARGETS = [
    {"platform": "Amazon", "domain": "amazon.com", "default_rating": 4.6},
    {"platform": "Walmart", "domain": "walmart.com", "default_rating": 4.4},
    {"platform": "Best Buy", "domain": "bestbuy.com", "default_rating": 4.7},
    {"platform": "Target", "domain": "target.com", "default_rating": 4.5},
]

EXCLUDED_TITLE_WORDS = (
    "for parts", "broken", "damaged", "defective", "case only",
    "cover only", "empty box", "box only", "replacement ear",
    "ear pad", "earpad", "cushion", "sticker", "skin ", "decal",
    "silicone sleeve", "stand only", "holder", "adapter only",
)

PREFERRED_MERCHANTS = (
    "amazon", "walmart", "best buy", "target", "apple", "costco",
    "b&h", "adorama", "newegg", "sephora", "ulta", "macys", "macy's",
    "nordstrom", "wayfair", "ikea", "home depot", "ebay", "flipkart",
)


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _extract_numeric_price(item: dict) -> Optional[float]:
    val = item.get("extracted_price")
    if isinstance(val, (int, float)) and val > 0:
        return round(float(val), 2)
    raw = str(item.get("price") or "")
    return extract_price_from_text(raw)


def extract_price_from_text(text: str) -> Optional[float]:
    """Extracts currency values ($XX.XX or $X,XXX.XX) from raw snippet text."""
    matches = re.findall(r"\$\s?([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{2})?)", text)
    if matches:
        try:
            clean_str = matches[0].replace(",", "")
            val = float(clean_str)
            if val > 0.5:
                return round(val, 2)
        except ValueError:
            pass
    return None


def _is_relevant_listing(title: str, query_name: str, price: float, baseline_price: float) -> bool:
    t_lower = (title or "").lower()
    q_lower = (query_name or "").lower()

    for bad in EXCLUDED_TITLE_WORDS:
        if bad in t_lower and bad.strip() not in q_lower:
            return False

    tokens = [tok for tok in re.findall(r"[a-z0-9]+", q_lower) if len(tok) >= 3]
    if tokens:
        matched = sum(1 for tok in tokens if tok in t_lower)
        if matched == 0:
            return False

    if baseline_price and baseline_price > 1.0:
        if price < baseline_price * 0.35 or price > baseline_price * 2.5:
            return False

    return True


def fetch_serpapi_live_prices(product_name: str, baseline_price: float, max_platforms: int = 6) -> Optional[List[Dict[str, Any]]]:
    """Fetches real-time competitor prices from Google Shopping via SerpApi."""
    api_key = os.getenv("SERPAPI_KEY", SERPAPI_KEY).strip()
    if not api_key:
        return None

    try:
        resp = requests.get(
            "https://serpapi.com/search.json",
            params={
                "engine": "google_shopping",
                "q": product_name,
                "api_key": api_key,
                "hl": "en",
                "gl": "us",
                "num": 20,
            },
            timeout=15.0,
        )
        if resp.status_code != 200:
            print(f"SerpApi returned status {resp.status_code}: {resp.text[:200]}")
            return None

        payload = resp.json()
        if payload.get("error"):
            print(f"SerpApi error: {payload['error']}")
            return None

        shopping_results = payload.get("shopping_results") or []
        if not shopping_results:
            return None

        merchant_offers: Dict[str, List[dict]] = {}
        for item in shopping_results:
            source = (item.get("source") or "Online Retailer").strip()
            title = (item.get("title") or "").strip()
            price = _extract_numeric_price(item)
            if price is None:
                continue
            if not _is_relevant_listing(title, product_name, price, baseline_price):
                continue

            cond = str(item.get("second_hand_condition") or "").lower()
            q_lower = product_name.lower()
            if cond and any(w in cond for w in ("used", "pre-owned", "refurbished")) and not any(
                w in q_lower for w in ("used", "refurbished")
            ):
                continue

            merchant_offers.setdefault(source, []).append({
                "title": title,
                "source": source,
                "price": price,
                "rating": item.get("rating"),
                "reviews": item.get("reviews"),
                "link": item.get("product_link") or item.get("link") or "",
                "delivery": item.get("delivery") or "",
            })

        if not merchant_offers:
            return None

        def merchant_priority(name: str) -> tuple:
            n_low = name.lower()
            for idx, pref in enumerate(PREFERRED_MERCHANTS):
                if pref in n_low:
                    return (0, idx, name)
            return (1, 999, name)

        sorted_merchants = sorted(merchant_offers.keys(), key=merchant_priority)
        now_str = _utc_now_str()
        results: List[Dict[str, Any]] = []

        for merchant in sorted_merchants[:max_platforms]:
            offers = merchant_offers[merchant]
            if baseline_price and baseline_price > 0:
                best = min(offers, key=lambda o: abs(o["price"] - baseline_price))
            else:
                best = min(offers, key=lambda o: o["price"])

            comp_price = round(float(best["price"]), 2)
            diff = round(comp_price - baseline_price, 2)
            diff_pct = round((diff / baseline_price) * 100, 2) if baseline_price > 0 else 0.0

            results.append({
                "platform": merchant,
                "product_name": best["title"] or product_name,
                "competitor_price": comp_price,
                "our_price": round(float(baseline_price), 2),
                "price_difference": diff,
                "price_difference_pct": diff_pct,
                "is_undercutting": comp_price < baseline_price,
                "stock_status": "In Stock",
                "rating": float(best["rating"]) if best.get("rating") is not None else 4.5,
                "reviews": best.get("reviews"),
                "product_url": best.get("link") or "",
                "data_source": "serpapi_live",
                "last_checked": now_str,
            })

        return results if results else None

    except Exception as e:
        print(f"SerpApi live search exception for '{product_name}': {e}")
        return None


def fetch_live_platform_price(product_name: str, platform_info: dict, baseline_price: float) -> dict:
    """Executes a DuckDuckGo web search for the platform listing and parses live pricing."""
    platform = platform_info["platform"]
    domain = platform_info["domain"]
    query = f"{product_name} price site:{domain}"
    url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"

    scraped_price = None
    stock_status = "In Stock"
    data_source = "estimated"

    try:
        resp = requests.post(url, data={"q": query}, headers=HEADERS, timeout=3.0)
        if resp.status_code == 200:
            soup = BeautifulSoup(resp.text, "html.parser")
            snippets = soup.find_all("a", class_="result__snippet")
            titles = soup.find_all("a", class_="result__url")

            combined_text = " ".join(
                [s.get_text() for s in snippets[:3]] + [t.get_text() for t in titles[:3]]
            )
            extracted = extract_price_from_text(combined_text)

            if extracted and 0.35 * baseline_price <= extracted <= 2.5 * baseline_price:
                scraped_price = extracted
                data_source = "web_scrape"

            low_text = combined_text.lower()
            if "out of stock" in low_text or "currently unavailable" in low_text:
                stock_status = "Out of Stock"
            elif "limited stock" in low_text or "only few left" in low_text:
                stock_status = "Low Stock"
    except Exception as e:
        print(f"Live scrape exception for {platform}: {e}")

    if scraped_price is None:
        variance_map = {
            "Amazon": (-0.04, 0.02),
            "Walmart": (-0.03, 0.04),
            "Best Buy": (-0.01, 0.05),
            "Target": (0.01, 0.06),
        }
        low, high = variance_map.get(platform, (-0.04, 0.04))
        scraped_price = round(baseline_price * (1.0 + random.uniform(low, high)), 2)

    price_diff = round(scraped_price - baseline_price, 2)
    diff_pct = round((price_diff / baseline_price) * 100, 2) if baseline_price > 0 else 0.0

    return {
        "platform": platform,
        "product_name": product_name,
        "competitor_price": scraped_price,
        "our_price": round(float(baseline_price), 2),
        "price_difference": price_diff,
        "price_difference_pct": diff_pct,
        "is_undercutting": scraped_price < baseline_price,
        "stock_status": stock_status,
        "rating": platform_info["default_rating"],
        "reviews": None,
        "product_url": "",
        "data_source": data_source,
        "last_checked": _utc_now_str(),
    }


def run_competitor_monitoring_workflow(
    product_name: str,
    our_price: float,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """
    Fetches real-time competitor prices with 15-min caching:
    1. SerpApi Google Shopping (live market prices)
    2. Parallel DuckDuckGo HTML scrape fallback
    3. Market variance estimate fallback
    """
    cache_key = product_name.strip().lower()
    now_ts = time.time()

    if not force_refresh and cache_key in MARKET_CACHE:
        entry = MARKET_CACHE[cache_key]
        if now_ts - entry["timestamp"] < MARKET_CACHE_TTL_SECONDS:
            refreshed_feed = []
            for item in entry["feed"]:
                comp_p = float(item["competitor_price"])
                diff = round(comp_p - our_price, 2)
                diff_pct = round((diff / our_price) * 100, 2) if our_price > 0 else 0.0
                refreshed_feed.append({
                    **item,
                    "our_price": round(float(our_price), 2),
                    "price_difference": diff,
                    "price_difference_pct": diff_pct,
                    "is_undercutting": comp_p < our_price,
                })
            return {
                "feed": refreshed_feed,
                "data_source": entry["data_source"],
                "cache_hit": True,
                "fetched_at": entry["fetched_at"],
            }

    feed = fetch_serpapi_live_prices(product_name, our_price)
    data_source = "serpapi_live"

    if not feed:
        with ThreadPoolExecutor(max_workers=len(PLATFORM_SEARCH_TARGETS)) as pool:
            futures = [
                pool.submit(fetch_live_platform_price, product_name, platform_info, our_price)
                for platform_info in PLATFORM_SEARCH_TARGETS
            ]
            feed = [f.result() for f in futures]
        if any(item["data_source"] == "web_scrape" for item in feed):
            data_source = "web_scrape"
        else:
            data_source = "estimated"

    fetched_at = _utc_now_str()
    MARKET_CACHE[cache_key] = {
        "feed": feed,
        "data_source": data_source,
        "timestamp": now_ts,
        "fetched_at": fetched_at,
    }

    return {
        "feed": feed,
        "data_source": data_source,
        "cache_hit": False,
        "fetched_at": fetched_at,
    }


def _build_real_history_line(db, product_name: str, our_price: float, top_1: dict, top_2: dict) -> tuple[list, bool]:
    """Builds trend line data from real persisted CompetitorPriceLog rows when available."""
    if db is not None:
        try:
            from app.models.competitor import CompetitorPriceLog

            logs = (
                db.query(CompetitorPriceLog)
                .filter(CompetitorPriceLog.product_name.ilike(product_name.strip()))
                .order_by(CompetitorPriceLog.captured_at.asc())
                .all()
            )
            if logs:
                # Group observations by timestamp minute bucket so multi-merchant scans form a point
                buckets: Dict[str, dict] = {}
                for log in logs:
                    if not log.captured_at:
                        continue
                    label = log.captured_at.strftime("%b %d %H:%M")
                    b = buckets.setdefault(label, {"date": label, "OurPrice": round(float(log.our_price), 2)})
                    if log.platform_name == top_1["platform"] and "Amazon" not in b:
                        b["Amazon"] = round(float(log.competitor_price), 2)
                    elif log.platform_name == top_2["platform"] and "Walmart" not in b:
                        b["Walmart"] = round(float(log.competitor_price), 2)
                    elif "Amazon" not in b:
                        b["Amazon"] = round(float(log.competitor_price), 2)
                    elif "Walmart" not in b:
                        b["Walmart"] = round(float(log.competitor_price), 2)

                points = list(buckets.values())[-8:]
                if len(points) >= 2:
                    for pt in points:
                        pt.setdefault("Amazon", round(float(top_1["competitor_price"]), 2))
                        pt.setdefault("Walmart", round(float(top_2["competitor_price"]), 2))
                    return points, True
        except Exception as e:
            print(f"Warning: Could not build real competitor history: {e}")

    # Single-snapshot fallback anchored on today's live fetched prices
    drifts_1 = [1.02, 1.01, 1.005, 0.995, 1.01, 1.0]
    drifts_2 = [0.99, 1.005, 1.015, 1.01, 0.995, 1.0]
    labels = ["T-5", "T-4", "T-3", "T-2", "T-1", "Now"]
    return [
        {
            "date": label,
            "OurPrice": round(float(our_price), 2),
            "Amazon": round(float(top_1["competitor_price"]) * drifts_1[i], 2),
            "Walmart": round(float(top_2["competitor_price"]) * drifts_2[i], 2),
        }
        for i, label in enumerate(labels)
    ], False


def generate_pricing_comparison_report(
    product_name: str,
    our_price: float,
    cost_price: float = 0.0,
    force_refresh: bool = False,
    db=None,
) -> Dict[str, Any]:
    """Builds a structured real-time pricing intelligence report."""
    result = run_competitor_monitoring_workflow(
        product_name=product_name,
        our_price=our_price,
        force_refresh=force_refresh,
    )
    live_feed = result["feed"]
    data_source = result["data_source"]

    prices = [float(item["competitor_price"]) for item in live_feed]
    lowest_comp = round(min(prices), 2)
    highest_comp = round(max(prices), 2)
    avg_comp = round(sum(prices) / len(prices), 2)
    median_comp = round(float(statistics.median(prices)), 2)

    cheapest_item = min(live_feed, key=lambda x: float(x["competitor_price"]))
    undercutters = [item for item in live_feed if item["is_undercutting"]]

    if our_price <= lowest_comp:
        market_pos = "Lowest Price Leader"
    elif our_price >= highest_comp:
        market_pos = "Premium / High End"
    elif our_price <= avg_comp:
        market_pos = "Competitive (Below Market Avg)"
    else:
        market_pos = "Moderate (Above Market Avg)"

    threat = (
        "High"
        if len(undercutters) >= 2
        else ("Medium" if len(undercutters) == 1 else "Low")
    )

    safe_floor = round(max(cost_price * 1.08, 0.01), 2) if cost_price > 0 else round(lowest_comp * 0.98, 2)
    recommended_counter_price = round(max(safe_floor, median_comp * 0.99), 2)

    bar_data = [{"platform": "Our Store", "price": round(float(our_price), 2)}]
    for item in live_feed[:5]:
        bar_data.append({
            "platform": item["platform"],
            "price": item["competitor_price"],
        })

    top_1 = live_feed[0] if len(live_feed) > 0 else {"platform": "Market Low", "competitor_price": lowest_comp}
    top_2 = live_feed[1] if len(live_feed) > 1 else {"platform": "Market Avg", "competitor_price": avg_comp}

    line_data, has_real_history = _build_real_history_line(db, product_name, our_price, top_1, top_2)

    gap_vs_median = round(our_price - median_comp, 2)
    gap_pct_vs_median = round((gap_vs_median / median_comp) * 100, 1) if median_comp > 0 else 0.0

    return {
        "report_id": f"INTEL-{int(time.time()) % 100000:05d}",
        "generated_at": result["fetched_at"],
        "product_name": product_name,
        "our_price": round(float(our_price), 2),
        "cost_price": round(float(cost_price), 2),
        "data_source": data_source,
        "cache_hit": result["cache_hit"],
        "has_real_history": has_real_history,
        "market_position": market_pos,
        "threat_level": threat,
        "summary": {
            "lowest_competitor_price": lowest_comp,
            "average_competitor_price": avg_comp,
            "median_competitor_price": median_comp,
            "highest_competitor_price": highest_comp,
            "undercutting_count": len(undercutters),
            "total_monitored_platforms": len(live_feed),
            "cheapest_platform": cheapest_item["platform"],
            "cheapest_url": cheapest_item.get("product_url", ""),
            "gap_vs_median": gap_vs_median,
            "gap_pct_vs_median": gap_pct_vs_median,
            "recommended_counter_price": recommended_counter_price,
        },
        "comparison_table": live_feed,
        "bar_data": bar_data,
        "line_data": line_data,
        "trend_labels": {
            "series_1": top_1["platform"],
            "series_2": top_2["platform"],
        },
    }


def sync_live_market_to_db(db, product_name: str, our_price: float, report: Dict[str, Any]) -> None:
    """
    Persists fresh live competitor observations into competitor_price_logs
    and updates the matching Product's competitor_price benchmark in SQLite.
    """
    if db is None or not report:
        return

    try:
        from app.models.product import Product
        from app.models.competitor import CompetitorPriceLog

        product = (
            db.query(Product)
            .filter(Product.name.ilike(product_name.strip()))
            .first()
        )
        product_id = product.id if product else None

        if not report.get("cache_hit"):
            now_dt = datetime.now(timezone.utc)
            for row in report.get("comparison_table", []):
                log_entry = CompetitorPriceLog(
                    product_id=product_id,
                    product_name=product_name,
                    platform_name=row["platform"],
                    competitor_price=float(row["competitor_price"]),
                    our_price=round(float(our_price), 2),
                    price_difference=float(row["price_difference"]),
                    is_undercutting=bool(row["is_undercutting"]),
                    stock_status=row.get("stock_status", "In Stock"),
                    seller_rating=float(row.get("rating", 4.5)),
                    captured_at=now_dt,
                )
                db.add(log_entry)

        median_price = (report.get("summary") or {}).get("median_competitor_price")
        if (
            product is not None
            and report.get("data_source") in ("serpapi_live", "web_scrape")
            and median_price
            and float(median_price) > 0
        ):
            product.competitor_price = round(float(median_price), 2)

        db.commit()
    except Exception as e:
        db.rollback()
        print(f"Warning: Unable to sync live market data to DB: {e}")