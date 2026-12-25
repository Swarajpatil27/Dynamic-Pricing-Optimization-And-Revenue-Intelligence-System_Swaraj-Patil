"use client";

import React, { useState, useEffect, useRef, useMemo } from "react";
import {
  Sparkles,
  RefreshCw,
  Search,
  X,
  CheckCircle2,
  BookmarkCheck,
  Globe,
} from "lucide-react";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from "recharts";
import { API_BASE_URL } from "@/lib/api";

interface Product {
  id: number | string;
  name: string;
  category: string;
  selling_price?: number;
  current_price?: number;
  cost_price?: number;
  competitor_price?: number;
  stock_level?: number;
}

export default function RevenueOptimizationPage() {
  const [selectedProductId, setSelectedProductId] = useState<number | string | null>(null);
  const [productName, setProductName] = useState("");
  const [category, setCategory] = useState("Electronics");
  const [sellingPrice, setSellingPrice] = useState<number>(0);
  const [costPrice, setCostPrice] = useState<number>(0);
  const [priceDelta, setPriceDelta] = useState<number>(0);
  const [strategyMode, setStrategyMode] = useState<string>("balanced");
  const [loading, setLoading] = useState<boolean>(false);
  const [applyLoading, setApplyLoading] = useState<boolean>(false);
  const [applySuccess, setApplySuccess] = useState<boolean>(false);

  const [catalog, setCatalog] = useState<Product[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [isDropdownOpen, setIsDropdownOpen] = useState(false);
  const dropdownRef = useRef<HTMLDivElement>(null);

  const [simData, setSimData] = useState<any>(null);

  const fetchDbProducts = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/products?limit=250`);
      if (res.ok) {
        const data = await res.json();
        const productList: Product[] = Array.isArray(data)
          ? data
          : data.products || [];

        if (productList.length > 0) {
          setCatalog(productList);
          if (!productName) {
            const first =
              productList.find((p) => p.name.toLowerCase().includes("iphone")) ||
              productList[0];
            const sPrice = Number(first.selling_price ?? first.current_price ?? 0);
            const cPrice = Number(first.cost_price ?? sPrice * 0.7);

            setSelectedProductId(first.id);
            setProductName(first.name);
            setCategory(first.category || "Electronics");
            setSearchQuery(first.name);
            setSellingPrice(sPrice);
            setCostPrice(cPrice);
            runSimulation(first.name, sPrice, cPrice, 0, "balanced", false);
          }
        }
      }
    } catch (err) {
      console.error("Failed to load products from database:", err);
    }
  };

  useEffect(() => {
    fetchDbProducts();
  }, []);

  const filteredCatalog = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return catalog;
    return catalog.filter(
      (prod) =>
        prod.name?.toLowerCase().includes(q) ||
        prod.category?.toLowerCase().includes(q)
    );
  }, [catalog, searchQuery]);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setIsDropdownOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const handleSelectProduct = (prod: Product) => {
    const sPrice = Number(prod.selling_price ?? prod.current_price ?? 0);
    const cPrice = Number(prod.cost_price ?? sPrice * 0.7);

    setSelectedProductId(prod.id);
    setProductName(prod.name);
    setCategory(prod.category || "Electronics");
    setSearchQuery(prod.name);
    setSellingPrice(sPrice);
    setCostPrice(cPrice);
    setPriceDelta(0);
    setApplySuccess(false);
    setIsDropdownOpen(false);
    runSimulation(prod.name, sPrice, cPrice, 0, strategyMode, false);
  };

  const runSimulation = async (
    name = productName,
    sPrice = sellingPrice,
    cPrice = costPrice,
    delta = priceDelta,
    mode = strategyMode,
    forceRefresh = false
  ) => {
    if (!name || sPrice <= 0) return;
    setLoading(true);
    try {
      const q = new URLSearchParams({
        product_name: name,
        current_price: sPrice.toString(),
        cost_price: cPrice.toString(),
        price_adjustment_pct: delta.toString(),
        strategy: mode,
        use_live_market: "true",
        force_refresh: forceRefresh ? "true" : "false",
      });
      const res = await fetch(
        `${API_BASE_URL}/revenue-optimization/simulate?${q.toString()}`
      );
      if (res.ok) {
        const json = await res.json();
        setSimData(json);
      }
    } catch (err) {
      console.error("Real-time revenue optimization error:", err);
    } finally {
      setLoading(false);
    }
  };

  // Debounced auto-recalculation when slider or strategy changes (hits 15-min live market cache!)
  useEffect(() => {
    if (!productName || sellingPrice <= 0) return;
    const timer = setTimeout(() => {
      runSimulation(productName, sellingPrice, costPrice, priceDelta, strategyMode, false);
    }, 220);
    return () => clearTimeout(timer);
  }, [priceDelta, strategyMode]);

  const handleApplyOptimalPrice = async (targetPrice: number) => {
    if (!selectedProductId || !targetPrice) return;
    setApplyLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/products/${selectedProductId}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          selling_price: targetPrice,
          current_price: targetPrice,
          competitor_price: simData?.competitor_price_used,
        }),
      });
      if (res.ok) {
        setSellingPrice(targetPrice);
        setPriceDelta(0);
        setApplySuccess(true);
        await fetchDbProducts();
        runSimulation(productName, targetPrice, costPrice, 0, strategyMode, false);
      }
    } catch (err) {
      console.error("Failed to apply optimal price:", err);
    } finally {
      setApplyLoading(false);
    }
  };

  const optimalRec = simData?.optimal_recommendation;

  return (
    <div className="w-full space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-0.5">
            Real-Time Revenue Optimization & Margin Intelligence
          </h1>
          <div className="flex items-center gap-2 mt-1.5 flex-wrap">
            {simData?.data_source && (
              <span
                className={`text-[10px] font-bold px-2.5 py-0.5 rounded-full border ${
                  simData.data_source === "serpapi_live"
                    ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                    : simData.data_source === "web_scrape"
                    ? "bg-blue-50 text-blue-700 border-blue-200"
                    : "bg-amber-50 text-amber-700 border-amber-200"
                }`}
              >
                {simData.data_source === "serpapi_live"
                  ? "LIVE: Google Shopping + ML Demand Model"
                  : simData.data_source === "web_scrape"
                  ? "LIVE: Web Scrape + ML Demand Model"
                  : "Catalog Benchmark + ML Demand Model"}
              </span>
            )}
            {simData?.detected_season && (
              <span className="text-[10px] font-semibold px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200">
                {simData.detected_season}
              </span>
            )}
            {simData?.competitor_price_used && (
              <span className="text-[11px] text-slate-500 font-medium">
                Live Market Median: <strong>${Number(simData.competitor_price_used).toFixed(2)}</strong>
              </span>
            )}
          </div>
        </div>
        <button
          onClick={() => runSimulation(productName, sellingPrice, costPrice, priceDelta, strategyMode, true)}
          disabled={loading}
          className="flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-xl text-xs font-semibold shadow-sm transition disabled:opacity-50 cursor-pointer"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          {loading ? "Syncing Live Market..." : "Refresh Live Market"}
        </button>
      </div>

      {/* Control Panel */}
      <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="relative" ref={dropdownRef}>
            <label className="block text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-1">
              SEARCH PRODUCTS (AUTO-ANALYZES LIVE)
            </label>
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-3 top-3 text-slate-400" />
              <input
                type="text"
                value={searchQuery}
                placeholder={`Search across ${catalog.length || 140} products...`}
                onFocus={() => setIsDropdownOpen(true)}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setIsDropdownOpen(true);
                }}
                className="w-full pl-8 pr-7 py-2 text-xs border rounded-xl border-slate-200 font-semibold text-slate-900 focus:ring-2 focus:ring-blue-500 focus:outline-none"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => {
                    setSearchQuery("");
                    setIsDropdownOpen(true);
                  }}
                  className="absolute right-2.5 top-2.5 text-slate-400 hover:text-slate-600"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            {isDropdownOpen && (
              <div className="absolute top-full left-0 right-0 mt-1 bg-white border border-slate-200 rounded-xl shadow-xl max-h-60 overflow-y-auto z-50 divide-y divide-slate-100">
                {filteredCatalog.length > 0 ? (
                  filteredCatalog.map((prod) => (
                    <div
                      key={prod.id}
                      onClick={() => handleSelectProduct(prod)}
                      className="p-2.5 hover:bg-blue-50 cursor-pointer flex justify-between items-center text-xs transition"
                    >
                      <div className="truncate pr-2">
                        <span className="font-semibold block text-slate-900 truncate">
                          {prod.name}
                        </span>
                        <span className="text-[10px] text-slate-400">{prod.category}</span>
                      </div>
                      <span className="font-bold text-slate-900 whitespace-nowrap">
                        ${Number(prod.selling_price ?? prod.current_price ?? 0).toFixed(2)}
                      </span>
                    </div>
                  ))
                ) : (
                  <div className="p-3 text-center text-xs text-slate-400 font-medium">
                    No database product matches &quot;{searchQuery}&quot;
                  </div>
                )}
              </div>
            )}
          </div>

          <div>
            <label className="block text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-1">
              CURRENT CATALOG PRICE ($)
            </label>
            <input
              type="number"
              step="0.01"
              value={sellingPrice}
              onChange={(e) => setSellingPrice(parseFloat(e.target.value) || 0)}
              className="w-full px-3 py-2 text-xs border rounded-xl border-slate-200 font-semibold text-slate-900 focus:ring-2 focus:ring-blue-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-1">
              UNIT COST (COGS $)
            </label>
            <input
              type="number"
              step="0.01"
              value={costPrice}
              onChange={(e) => setCostPrice(parseFloat(e.target.value) || 0)}
              className="w-full px-3 py-2 text-xs border rounded-xl border-slate-200 font-semibold text-slate-900 focus:ring-2 focus:ring-blue-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-1">
              OPTIMIZATION OBJECTIVE
            </label>
            <select
              value={strategyMode}
              onChange={(e) => setStrategyMode(e.target.value)}
              className="w-full px-3 py-2 text-xs border rounded-xl border-slate-200 font-semibold text-slate-900 bg-white focus:ring-2 focus:ring-blue-500 focus:outline-none"
            >
              <option value="balanced">Balanced (Profit & Competitiveness)</option>
              <option value="aggressive_volume">Aggressive Volume Growth</option>
              <option value="premium_margin">Premium Margin Skimming</option>
            </select>
          </div>
        </div>

        <div className="pt-2 border-t border-slate-100">
          <div className="flex justify-between items-center mb-1">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">
              WHAT-IF PRICE ADJUSTMENT (REAL-TIME ML RE-SCORING)
            </span>
            <span className={`text-xs font-extrabold ${priceDelta >= 0 ? "text-emerald-600" : "text-rose-600"}`}>
              {priceDelta > 0 ? `+${priceDelta}%` : `${priceDelta}%`} (${simData?.simulation?.simulated_price ?? sellingPrice})
            </span>
          </div>
          <input
            type="range"
            min={-20}
            max={25}
            step={1}
            value={priceDelta}
            onChange={(e) => setPriceDelta(parseFloat(e.target.value))}
            className="w-full accent-blue-600 cursor-pointer"
          />
        </div>
      </div>

      {/* Live AI Optimal Recommendation Banner */}
      {optimalRec && (
        <div className="bg-emerald-50/80 border border-emerald-200 rounded-2xl p-5 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
          <div className="space-y-1">
            <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-700 flex items-center gap-1">
              <Sparkles className="w-3.5 h-3.5" />
              Real-Time AI Optimal Price ({category} • Stock: {simData?.stock_level ?? 0})
            </span>
            <div className="text-lg font-extrabold text-slate-900">
              Recommended: ${Number(optimalRec.optimal_price).toFixed(2)}{" "}
              <span className="text-xs font-semibold text-emerald-700">
                ({optimalRec.adjustment_pct >= 0 ? "+" : ""}{optimalRec.adjustment_pct}% vs current •{" "}
                {optimalRec.profit_uplift_vs_current >= 0 ? "+" : ""}${Number(optimalRec.profit_uplift_vs_current).toLocaleString()} 30D Profit)
              </span>
            </div>
            {simData?.live_market?.sample_platforms?.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                <Globe className="w-3.5 h-3.5 text-emerald-700 mt-0.5" />
                {simData.live_market.sample_platforms.map((mp: any, idx: number) => (
                  <span
                    key={idx}
                    className="text-[10px] font-semibold bg-white border border-emerald-200 text-slate-700 px-2 py-0.5 rounded-md"
                  >
                    {mp.platform}: ${Number(mp.price).toFixed(2)}
                  </span>
                ))}
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() => handleApplyOptimalPrice(optimalRec.optimal_price)}
            disabled={applyLoading || applySuccess}
            className={`px-4 py-2.5 rounded-xl text-xs font-bold flex items-center gap-1.5 shadow-sm transition whitespace-nowrap cursor-pointer ${
              applySuccess
                ? "bg-emerald-200 text-emerald-900"
                : "bg-emerald-600 hover:bg-emerald-700 text-white"
            }`}
          >
            {applySuccess ? (
              <>
                <CheckCircle2 className="w-4 h-4" />
                Applied to Catalog
              </>
            ) : (
              <>
                <BookmarkCheck className="w-4 h-4" />
                {applyLoading ? "Updating..." : "Apply AI Price to Catalog"}
              </>
            )}
          </button>
        </div>
      )}

      {/* KPI Cards */}
      {simData && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block">PROJECTED 30D REVENUE</span>
            <div className="text-2xl font-extrabold text-slate-900 mt-1">
              ${simData.simulation.simulated_revenue_30d.toLocaleString()}
            </div>
            <span className={`text-[11px] font-semibold mt-1 block ${simData.simulation.revenue_delta >= 0 ? "text-emerald-600" : "text-rose-600"}`}>
              {simData.simulation.revenue_delta >= 0 ? "+" : ""}${simData.simulation.revenue_delta.toLocaleString()} vs Current
            </span>
          </div>

          <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block">PROJECTED 30D PROFIT</span>
            <div className="text-2xl font-extrabold text-slate-900 mt-1">
              ${simData.simulation.simulated_profit_30d.toLocaleString()}
            </div>
            <span className={`text-[11px] font-semibold mt-1 block ${simData.simulation.profit_delta >= 0 ? "text-emerald-600" : "text-rose-600"}`}>
              {simData.simulation.profit_delta >= 0 ? "+" : ""}${simData.simulation.profit_delta.toLocaleString()} vs Current
            </span>
          </div>

          <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block">GROSS MARGIN %</span>
            <div className="text-2xl font-extrabold text-slate-900 mt-1">
              {simData.simulation.margin_pct}%
            </div>
            <span className="text-[11px] text-slate-400 mt-1 block">
              Unit Profit: ${simData.simulation.unit_margin}
            </span>
          </div>

          <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block">ML EST. DAILY VOLUME</span>
            <div className="text-2xl font-extrabold text-slate-900 mt-1">
              {simData.simulation.daily_volume} Units/day
            </div>
            <span className="text-[11px] text-slate-400 mt-1 block">Live Market + Season Adjusted</span>
          </div>
        </div>
      )}

      {/* Simulation Line Chart */}
      {simData?.simulation_curve && (
        <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm">
          <div className="mb-3">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block">
              LIVE ML ELASTICITY CURVE
            </span>
            <h3 className="text-sm font-bold text-slate-900">
              Projected Revenue vs. Profit Trajectory (Real-Time Benchmark: ${Number(simData.competitor_price_used).toFixed(2)})
            </h3>
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={simData.simulation_curve}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                <XAxis dataKey="adjustment" stroke="#94a3b8" fontSize={11} tickLine={false} />
                <YAxis stroke="#94a3b8" fontSize={11} tickLine={false} tickFormatter={(v) => `$${(v / 1000).toFixed(0)}k`} />
                <Tooltip formatter={(v: any) => [`$${Number(v).toLocaleString()}`, ""]} />
                <Legend iconType="circle" wrapperStyle={{ fontSize: "11px", paddingTop: "8px" }} />
                <Line type="monotone" dataKey="projected_profit" stroke="#10b981" strokeWidth={2.5} name="30D Net Profit ($)" dot={{ r: 3 }} />
                <Line type="monotone" dataKey="projected_revenue" stroke="#2563eb" strokeWidth={2.5} name="30D Revenue ($)" dot={{ r: 3 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Pricing Strategy Recommendations Table */}
      {simData?.strategies && (
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-6 py-4 border-b border-slate-200">
            <h2 className="text-xs font-bold text-slate-700 tracking-wide uppercase">
              Real-Time AI Strategy Comparison
            </h2>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Generated directly from live SerpApi competitor pricing and the trained RandomForest demand model.
            </p>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-500 font-bold uppercase tracking-wider border-b border-slate-200">
                <tr>
                  <th className="px-6 py-3.5">STRATEGY</th>
                  <th className="px-6 py-3.5">SUGGESTED PRICE</th>
                  <th className="px-6 py-3.5">EST. VOLUME Δ</th>
                  <th className="px-6 py-3.5">30D PROFIT</th>
                  <th className="px-6 py-3.5">GROSS MARGIN</th>
                  <th className="px-6 py-3.5 text-right">ACTION</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-medium text-slate-700">
                {simData.strategies.map((st: any, idx: number) => (
                  <tr key={idx} className="hover:bg-slate-50/60 transition">
                    <td className="px-6 py-3.5 font-bold text-slate-900">
                      <div className="flex items-center gap-1.5">
                        {st.name.includes("AI") && <Sparkles className="w-3.5 h-3.5 text-blue-600" />}
                        <span>{st.name}</span>
                      </div>
                      <span className="text-[10px] text-slate-400 font-normal">{st.objective}</span>
                    </td>
                    <td className="px-6 py-3.5 font-extrabold text-slate-900">${Number(st.suggested_price).toFixed(2)}</td>
                    <td className="px-6 py-3.5 text-slate-600">{st.expected_volume_change} ({st.expected_units_30d} units)</td>
                    <td className="px-6 py-3.5 font-bold text-emerald-700">${Number(st.projected_profit_30d || 0).toLocaleString()}</td>
                    <td className="px-6 py-3.5 font-semibold text-slate-900">{st.margin_pct}%</td>
                    <td className="px-6 py-3.5 text-right">
                      <button
                        type="button"
                        onClick={() => handleApplyOptimalPrice(st.suggested_price)}
                        className="px-2.5 py-1 rounded-lg text-[10px] font-bold bg-blue-50 text-blue-700 border border-blue-200 hover:bg-blue-100 transition cursor-pointer"
                      >
                        Apply ${Number(st.suggested_price).toFixed(2)}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}