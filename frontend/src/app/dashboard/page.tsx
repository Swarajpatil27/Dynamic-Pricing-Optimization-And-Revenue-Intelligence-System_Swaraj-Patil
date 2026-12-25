"use client";

import React, { useState, useEffect } from "react";
import Link from "next/link";
import { Package, ShoppingCart, Percent, TrendingUp, RefreshCw, ArrowRight, AlertCircle } from "lucide-react";
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from "recharts";
import { API_BASE_URL } from "@/lib/api";

interface RevenuePoint {
  date: string;
  revenue: number;
  orders: number;
}

interface AnalyticsSummary {
  total_revenue: number;
  total_cost?: number;
  avg_profit_margin?: number;
  total_products: number;
  total_stock: number;
  average_price: number;
  recent_activity: string;
  revenue_history: RevenuePoint[];
}

export default function DashboardOverviewPage() {
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE_URL}/products/analytics/summary`);
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data: AnalyticsSummary = await res.json();
      setSummary(data);
    } catch (err) {
      console.error("Failed to fetch analytics summary:", err);
      setError("Unable to reach backend analytics API. Please ensure the server is running.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
    const interval = setInterval(loadData, 60000);
    return () => clearInterval(interval);
  }, []);

  const trendData = summary?.revenue_history || [];
  const totalRevenue = summary?.total_revenue ?? 0;
  const totalStock = summary?.total_stock ?? 0;
  const totalProducts = summary?.total_products ?? 0;
  const avgPrice = summary?.average_price ?? 0;
  const profitMargin = summary?.avg_profit_margin ?? 30.0;

  return (
    <div className="space-y-8 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 border-b border-slate-200 pb-5">
        <div>
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Revenue Intelligence Platform
          </span>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
            Pricing & Revenue Analytics
          </h1>
        </div>
        <button
          onClick={loadData}
          disabled={loading}
          className="flex items-center gap-2 bg-white border border-slate-200 text-slate-700 px-3.5 py-2 rounded-lg text-xs font-semibold hover:bg-slate-50 transition shadow-sm cursor-pointer disabled:opacity-60"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin text-blue-600" : ""}`} />
          Sync Live Data
        </button>
      </div>

      {error && (
        <div className="flex items-center gap-2 bg-rose-50 border border-rose-200 text-rose-700 px-4 py-3 rounded-xl text-xs font-medium">
          <AlertCircle className="w-4 h-4 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
        <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm flex justify-between items-start">
          <div>
            <span className="text-xs font-bold uppercase tracking-wider text-slate-400">Catalog Inventory Value</span>
            <div className="text-2xl font-extrabold text-slate-900 mt-2">
              ${totalRevenue.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </div>
            <div className="text-xs text-emerald-600 font-medium mt-1.5 flex items-center gap-1">
              <TrendingUp className="w-3.5 h-3.5" /> Avg Price: ${avgPrice.toFixed(2)}
            </div>
          </div>
          <div className="w-10 h-10 rounded-lg bg-emerald-50 text-emerald-600 flex items-center justify-center font-bold text-lg">
            $
          </div>
        </div>

        <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm flex justify-between items-start">
          <div>
            <span className="text-xs font-bold uppercase tracking-wider text-slate-400">Tracked Products</span>
            <div className="text-2xl font-extrabold text-slate-900 mt-2">
              {totalProducts.toLocaleString()}
            </div>
            <div className="text-xs text-blue-600 font-medium mt-1.5 flex items-center gap-1">
              <Package className="w-3.5 h-3.5" /> Active SQLite catalog
            </div>
          </div>
          <div className="w-10 h-10 rounded-lg bg-blue-50 text-blue-600 flex items-center justify-center font-bold">
            <Package className="w-5 h-5" />
          </div>
        </div>

        <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm flex justify-between items-start">
          <div>
            <span className="text-xs font-bold uppercase tracking-wider text-slate-400">Total Stock Units</span>
            <div className="text-2xl font-extrabold text-slate-900 mt-2">
              {totalStock.toLocaleString()}
            </div>
            <div className="text-xs text-slate-600 font-medium mt-1.5 flex items-center gap-1">
              <ShoppingCart className="w-3.5 h-3.5" /> Live inventory volume
            </div>
          </div>
          <div className="w-10 h-10 rounded-lg bg-slate-100 text-slate-600 flex items-center justify-center font-bold">
            <ShoppingCart className="w-5 h-5" />
          </div>
        </div>

        <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm flex justify-between items-start">
          <div>
            <span className="text-xs font-bold uppercase tracking-wider text-slate-400">Avg Profit Margin</span>
            <div className="text-2xl font-extrabold text-slate-900 mt-2">
              {profitMargin.toFixed(1)}%
            </div>
            <div className="text-xs text-indigo-600 font-medium mt-1.5 flex items-center gap-1">
              <Percent className="w-3.5 h-3.5" /> Live margin computation
            </div>
          </div>
          <div className="w-10 h-10 rounded-lg bg-indigo-50 text-indigo-600 flex items-center justify-center font-bold">
            %
          </div>
        </div>
      </div>

      {/* Quick Navigation Modules */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Link
          href="/dashboard/pricing-prediction"
          className="bg-white p-4 rounded-xl border border-slate-200 hover:border-blue-400 hover:shadow-md transition flex items-center justify-between group"
        >
          <div>
            <span className="text-xs font-bold text-slate-900 block">Real-Time Price Prediction</span>
            <span className="text-[11px] text-slate-500">Live SerpApi market benchmark + ML optimizer</span>
          </div>
          <ArrowRight className="w-4 h-4 text-slate-400 group-hover:text-blue-600 transition" />
        </Link>

        <Link
          href="/dashboard/competitors"
          className="bg-white p-4 rounded-xl border border-slate-200 hover:border-blue-400 hover:shadow-md transition flex items-center justify-between group"
        >
          <div>
            <span className="text-xs font-bold text-slate-900 block">Live Competitor Monitor</span>
            <span className="text-[11px] text-slate-500">Google Shopping real-time price comparison</span>
          </div>
          <ArrowRight className="w-4 h-4 text-slate-400 group-hover:text-blue-600 transition" />
        </Link>

        <Link
          href="/dashboard/demand-forecast"
          className="bg-white p-4 rounded-xl border border-slate-200 hover:border-blue-400 hover:shadow-md transition flex items-center justify-between group"
        >
          <div>
            <span className="text-xs font-bold text-slate-900 block">Demand Forecasting</span>
            <span className="text-[11px] text-slate-500">Multi-horizon RandomForest projections</span>
          </div>
          <ArrowRight className="w-4 h-4 text-slate-400 group-hover:text-blue-600 transition" />
        </Link>
      </div>

      {/* Dynamic Time Series Chart */}
      <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm">
        <div className="mb-6 flex justify-between items-center">
          <div>
            <h2 className="text-base font-bold text-slate-900">Revenue Progression Timeline</h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Synced from live SQLite catalog ({summary?.recent_activity || "Connecting..."})
            </p>
          </div>
          <span className={`text-xs font-semibold px-2.5 py-1 rounded-full border ${
            error
              ? "bg-rose-50 text-rose-700 border-rose-200"
              : "bg-emerald-50 text-emerald-700 border-emerald-200"
          }`}>
            {error ? "Backend Offline" : "Live Database Sync Active"}
          </span>
        </div>

        <div className="h-72 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={trendData}>
              <defs>
                <linearGradient id="revenueGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.35} />
                  <stop offset="95%" stopColor="#3b82f6" stopOpacity={0.0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
              <XAxis dataKey="date" stroke="#94a3b8" fontSize={12} tickLine={false} />
              <YAxis
                stroke="#94a3b8"
                fontSize={12}
                tickLine={false}
                tickFormatter={(v) => `$${(v / 1000000).toFixed(1)}M`}
              />
              <Tooltip
                formatter={(val: unknown) => [`$${Number(val).toLocaleString()}`, "Portfolio Revenue"]}
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderRadius: "8px",
                  color: "#fff",
                  fontSize: "12px",
                  border: "none",
                }}
              />
              <Area
                type="monotone"
                dataKey="revenue"
                stroke="#2563eb"
                strokeWidth={3}
                fillOpacity={1}
                fill="url(#revenueGrad)"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}