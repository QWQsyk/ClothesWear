"use client";

import { thumb } from "@/lib/images";
import React, { useState, useEffect, useMemo } from "react";
import {
  Plus,
  Sparkles,
  Shirt,
  Calendar,
  SlidersHorizontal,
  Heart,
  Search,
  Scissors,
  Image as ImageIcon,
  Trash2,
  RotateCcw,
  Thermometer,
  ArrowUpRight,
  Pencil,
  CalendarCheck,
  Check,
  X,
} from "lucide-react";
import {
  CATEGORY_META,
  CATEGORY_NAME_MAP,
  Garment,
  GarmentCategory,
  UserProfile,
  WeatherInfo,
} from "@/types";
import UploadGarmentModal from "@/components/UploadGarmentModal";
import TomorrowStylistView from "@/components/TomorrowStylistView";
import CalendarInsightsView from "@/components/CalendarInsightsView";
import ProfileAndSettingsView from "@/components/ProfileAndSettingsView";
import GarmentEditModal from "@/components/GarmentEditModal";
import { UserChip } from "@/components/AuthGate";

type ActiveTab = "wardrobe" | "stylist" | "calendar" | "settings";

/** Local "today" as YYYY-MM-DD (the browser's calendar day, not UTC). */
function localToday(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** The day before a YYYY-MM-DD date, using pure UTC arithmetic. */
function dayBefore(iso: string): string {
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() - 1);
  return d.toISOString().slice(0, 10);
}

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("wardrobe");
  const [garments, setGarments] = useState<Garment[]>([]);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [weather, setWeather] = useState<WeatherInfo | null>(null);
  const [loading, setLoading] = useState(true);

  // Filters in Wardrobe view
  const [selectedCategory, setSelectedCategory] = useState<
    "all" | GarmentCategory
  >("all");
  const [selectedSeason, setSelectedSeason] = useState<string>("all");
  const [selectedColorTemp, setSelectedColorTemp] = useState<string>("all");
  const [favoriteOnly, setFavoriteOnly] = useState(false);
  const [reviewOnly, setReviewOnly] = useState(false);
  const [editing, setEditing] = useState<Garment | null>(null);
  const [searchQuery, setSearchQuery] = useState("");

  // "What I wore today": multi-select garments and log them to the calendar
  const [logMode, setLogMode] = useState(false);
  const [logIds, setLogIds] = useState<number[]>([]);
  const [logDate, setLogDate] = useState<string>(localToday());
  const [logSaving, setLogSaving] = useState(false);
  const [logToast, setLogToast] = useState<string | null>(null);

  // Upload modal & Stylist bridge
  const [uploadOpen, setUploadOpen] = useState(false);
  const [preselectedGarmentId, setPreselectedGarmentId] = useState<
    number | null
  >(null);

  const fetchAllCoreData = async () => {
    setLoading(true);
    try {
      const [gResp, pResp, wResp] = await Promise.all([
        fetch("/api/wardrobe"),
        fetch("/api/settings/profile"),
        fetch("/api/settings/weather"),
      ]);
      if (gResp.ok) setGarments(await gResp.json());
      if (pResp.ok) setProfile(await pResp.json());
      if (wResp.ok) setWeather(await wResp.json());
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchAllCoreData();
  }, []);

  const filteredGarments = useMemo(() => {
    return garments.filter((g) => {
      if (selectedCategory !== "all" && g.category !== selectedCategory)
        return false;
      if (
        selectedSeason !== "all" &&
        !(g.seasons || []).includes(selectedSeason)
      )
        return false;
      if (selectedColorTemp !== "all" && g.color_temp !== selectedColorTemp)
        return false;
      if (favoriteOnly && !g.is_favorite) return false;
      if (reviewOnly && !(g.review_reasons || []).length) return false;
      if (searchQuery.trim()) {
        const q = searchQuery.trim().toLowerCase();
        const hit =
          g.name.toLowerCase().includes(q) ||
          (g.sub_category || "").toLowerCase().includes(q) ||
          (g.primary_color || "").toLowerCase().includes(q) ||
          (g.material || "").toLowerCase().includes(q) ||
          (g.style_tags || []).some((t) => t.toLowerCase().includes(q));
        if (!hit) return false;
      }
      return true;
    });
  }, [
    garments,
    selectedCategory,
    selectedSeason,
    selectedColorTemp,
    favoriteOnly,
    searchQuery,
  , reviewOnly]);

  const categoryCounts = useMemo(() => {
    const counts: Record<string, number> = { all: garments.length };
    for (const g of garments) {
      counts[g.category] = (counts[g.category] || 0) + 1;
    }
    return counts;
  }, [garments]);

  const reviewCount = useMemo(
    () => garments.filter((g) => (g.review_reasons || []).length).length,
    [garments]
  );
  const replaceGarment = (updated: Garment) =>
    setGarments((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
  const confirmTags = async (g: Garment) => {
    const resp = await fetch(`/api/wardrobe/${g.id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tags_confirmed: true }),
    });
    if (resp.ok) replaceGarment(await resp.json());
  };

  const hasDemoItems = useMemo(
    () => garments.some((g) => g.is_demo),
    [garments]
  );

  const toggleFavorite = async (g: Garment) => {
    const resp = await fetch(`/api/wardrobe/${g.id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_favorite: !g.is_favorite }),
    });
    if (resp.ok) {
      const updated = await resp.json();
      setGarments((prev) =>
        prev.map((item) => (item.id === g.id ? updated : item))
      );
    }
  };

  const toggleImageVersion = async (g: Garment) => {
    const resp = await fetch(`/api/wardrobe/${g.id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prefer_original: !g.prefer_original }),
    });
    if (resp.ok) {
      const updated = await resp.json();
      setGarments((prev) =>
        prev.map((item) => (item.id === g.id ? updated : item))
      );
    }
  };

  const handleDeleteGarment = async (id: number) => {
    const resp = await fetch(`/api/wardrobe/${id}`, { method: "DELETE" });
    if (resp.ok) {
      setGarments((prev) => prev.filter((item) => item.id !== id));
    }
  };

  const handleClearDemo = async () => {
    const resp = await fetch("/api/wardrobe/demo/clear", { method: "DELETE" });
    if (resp.ok) fetchAllCoreData();
  };

  const handleResetDemo = async () => {
    const resp = await fetch("/api/wardrobe/demo/reset", { method: "POST" });
    if (resp.ok) fetchAllCoreData();
  };

  // The weather endpoint returns "tomorrow" in the profile city's timezone,
  // so the city's today is the day before; fall back to the browser's day.
  const todayDate = weather?.date ? dayBefore(weather.date) : localToday();

  const startLogMode = () => {
    setLogMode(true);
    setLogIds([]);
    setLogDate(todayDate);
    setLogToast(null);
  };

  const exitLogMode = () => {
    setLogMode(false);
    setLogIds([]);
  };

  const toggleLogPick = (id: number) =>
    setLogIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );

  const submitWornLog = async () => {
    if (!logIds.length || logSaving) return;
    setLogSaving(true);
    try {
      const resp = await fetch("/api/calendar/manual", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          wear_date: logDate,
          garment_ids: logIds,
          note: "手动记录的实际穿搭",
        }),
      });
      if (resp.ok) {
        const dayLabel = logDate === todayDate ? "今天" : logDate;
        setLogToast(
          `已记录${dayLabel}穿了 ${logIds.length} 件单品：穿着次数已更新，推荐会在冷却期内避开它们，并学习你的搭配偏好。`
        );
        exitLogMode();
        const gResp = await fetch("/api/wardrobe");
        if (gResp.ok) setGarments(await gResp.json());
      } else {
        const err = await resp.json().catch(() => null);
        setLogToast(err?.detail || "记录失败，请稍后再试");
      }
    } finally {
      setLogSaving(false);
    }
  };

  const handleStyleWithGarment = (garmentId: number) => {
    setPreselectedGarmentId(garmentId);
    setActiveTab("stylist");
  };

  return (
    <div className="min-h-screen flex flex-col bg-linen">
      {/* Editorial Top Masthead */}
      <header className="sticky top-0 z-30 bg-linen/90 backdrop-blur-md border-b border-sand">
        <div className="max-w-7xl mx-auto px-4 sm:px-8 py-4 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          {/* Brand Title */}
          <div className="flex items-center justify-between gap-3 min-w-0">
            <div className="min-w-0">
              <div className="flex items-center gap-2.5">
                <span className="text-[10px] tracking-[0.3em] uppercase text-warmgray font-medium">
                  ISSUE NO. 01 · LOCAL ARCHIVE
                </span>
                {weather && (
                  <span className="hidden sm:inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-stone border border-sand text-[11px] text-mocha">
                    {weather.weather_icon} {weather.city}明日 {weather.temp_min}°~
                    {weather.temp_max}°C {weather.weather_desc}
                  </span>
                )}
              </div>
              <h1 className="font-serif text-2xl sm:text-3xl tracking-tight text-charcoal mt-0.5">
                ATELIER CLOTHESWEAR{" "}
                <span className="text-sm font-sans font-normal text-warmgray ml-1.5">
                  私人数字衣橱与审美造型室
                </span>
              </h1>
            </div>

            <button
              onClick={() => setUploadOpen(true)}
              className="lg:hidden shrink-0 inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-charcoal text-linen text-xs font-medium"
            >
              <Plus className="w-3.5 h-3.5 text-terracotta" />
              上传衣物
            </button>
          </div>

          {/* Navigation Pills & Upload Action */}
          <div className="flex items-center justify-between lg:justify-end gap-3 overflow-x-auto min-w-0 -mx-4 px-4 sm:mx-0 sm:px-0 [scrollbar-width:none]">
            <nav className="inline-flex shrink-0 rounded-full bg-stone p-1 border border-sand">
              <button
                onClick={() => setActiveTab("wardrobe")}
                className={`flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-medium whitespace-nowrap transition-all ${
                  activeTab === "wardrobe"
                    ? "bg-charcoal text-linen shadow-sm"
                    : "text-warmgray hover:text-charcoal"
                }`}
              >
                <Shirt className="w-3.5 h-3.5" />
                数字衣橱 ({garments.length})
              </button>
              <button
                onClick={() => setActiveTab("stylist")}
                className={`flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-medium whitespace-nowrap transition-all ${
                  activeTab === "stylist"
                    ? "bg-charcoal text-linen shadow-sm"
                    : "text-warmgray hover:text-charcoal"
                }`}
              >
                <Sparkles className="w-3.5 h-3.5 text-terracotta" />
                明日穿搭造型室
              </button>
              <button
                onClick={() => setActiveTab("calendar")}
                className={`flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-medium whitespace-nowrap transition-all ${
                  activeTab === "calendar"
                    ? "bg-charcoal text-linen shadow-sm"
                    : "text-warmgray hover:text-charcoal"
                }`}
              >
                <Calendar className="w-3.5 h-3.5" />
                穿搭日历与洞察
              </button>
              <button
                onClick={() => setActiveTab("settings")}
                className={`flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-medium whitespace-nowrap transition-all ${
                  activeTab === "settings"
                    ? "bg-charcoal text-linen shadow-sm"
                    : "text-warmgray hover:text-charcoal"
                }`}
              >
                <SlidersHorizontal className="w-3.5 h-3.5" />
                审美档案与 AI 设置
              </button>
            </nav>

            <button
              onClick={() => setUploadOpen(true)}
              className="hidden lg:inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-charcoal text-linen text-xs font-medium hover:bg-mocha transition shadow-sm shrink-0"
            >
              <Plus className="w-4 h-4 text-terracotta" />
              上传现实衣服
            </button>
            <UserChip />
          </div>
        </div>
      </header>

      {/* Main Content Area */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-8 py-8">
        {activeTab === "wardrobe" && (
          <div className="space-y-6">
            {/* Category Tabs */}
            <div className="flex items-center gap-2 overflow-x-auto pb-1">
              {CATEGORY_META.map((cat) => {
                const active = selectedCategory === cat.id;
                const count = categoryCounts[cat.id] || 0;
                return (
                  <button
                    key={cat.id}
                    onClick={() => setSelectedCategory(cat.id)}
                    className={`shrink-0 px-4 py-2.5 rounded-2xl border text-left transition ${
                      active
                        ? "bg-charcoal text-linen border-charcoal shadow-sm"
                        : "bg-white text-charcoal border-sand hover:border-mocha/50"
                    }`}
                  >
                    <p className="text-[9px] tracking-[0.2em] uppercase opacity-70">
                      {cat.en}
                    </p>
                    <div className="flex items-baseline gap-1.5 mt-0.5">
                      <span className="font-serif text-sm">{cat.label}</span>
                      <span className="text-xs opacity-75">({count})</span>
                    </div>
                  </button>
                );
              })}
            </div>

            {/* Filter & Demo Controls Bar */}
            <div className="bg-white border border-sand rounded-2xl p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
              <div className="flex flex-wrap items-center gap-3">
                {/* Search */}
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-warmgray absolute left-3.5 top-1/2 -translate-y-1/2" />
                  <input
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="搜索名称、颜色、材质、风格标签..."
                    className="pl-9 pr-4 py-1.5 rounded-full bg-linen border border-sand text-xs text-charcoal w-60 focus:outline-none focus:border-mocha"
                  />
                </div>

                {/* Season Filter */}
                <div className="inline-flex rounded-full bg-linen p-0.5 border border-sand text-xs">
                  {["all", "春", "夏", "秋", "冬"].map((s) => (
                    <button
                      key={s}
                      onClick={() => setSelectedSeason(s)}
                      className={`px-3 py-1 rounded-full transition ${
                        selectedSeason === s
                          ? "bg-mocha text-linen"
                          : "text-warmgray hover:text-charcoal"
                      }`}
                    >
                      {s === "all" ? "全季节" : `${s}季`}
                    </button>
                  ))}
                </div>

                {/* Color Temp Filter */}
                <div className="inline-flex rounded-full bg-linen p-0.5 border border-sand text-xs">
                  {["all", "暖调", "冷调", "中性"].map((ct) => (
                    <button
                      key={ct}
                      onClick={() => setSelectedColorTemp(ct)}
                      className={`px-3 py-1 rounded-full transition ${
                        selectedColorTemp === ct
                          ? "bg-mocha text-linen"
                          : "text-warmgray hover:text-charcoal"
                      }`}
                    >
                      {ct === "all" ? "全部色温" : ct}
                    </button>
                  ))}
                </div>

                {/* Favorite Only */}
                <button
                  onClick={() => setFavoriteOnly(!favoriteOnly)}
                  className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs border transition ${
                    favoriteOnly
                      ? "bg-terracotta text-white border-terracotta"
                      : "bg-linen text-warmgray border-sand hover:text-charcoal"
                  }`}
                >
                  <Heart
                    className={`w-3.5 h-3.5 ${
                      favoriteOnly ? "fill-current" : ""
                    }`}
                  />
                  仅看挚爱收藏
                </button>

                {(reviewCount > 0 || reviewOnly) && (
                  <button
                    onClick={() => setReviewOnly(!reviewOnly)}
                    className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs border transition ${
                      reviewOnly
                        ? "bg-amber-500 text-white border-amber-500"
                        : "bg-amber-50 text-amber-900 border-amber-200 hover:bg-amber-100"
                    }`}
                    title="识别结果可能有误的单品，确认后推荐和试穿更准"
                  >
                    标签待确认 ({reviewCount})
                  </button>
                )}
              </div>

              {/* Log today's outfit + Demo Wardrobe Quick Actions */}
              <div className="flex items-center gap-2 self-end lg:self-center">
                {garments.length > 0 && (
                  <button
                    onClick={logMode ? exitLogMode : startLogMode}
                    className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-[11px] font-medium border transition ${
                      logMode
                        ? "bg-charcoal text-linen border-charcoal"
                        : "bg-linen text-charcoal border-sand hover:border-mocha/50"
                    }`}
                    title="在衣橱里勾选今天实际穿的单品，一键记入穿搭日历"
                  >
                    <CalendarCheck className="w-3.5 h-3.5 text-terracotta" />
                    {logMode ? "取消记录" : "记录今天穿了什么"}
                  </button>
                )}
                {hasDemoItems ? (
                  <button
                    onClick={handleClearDemo}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-stone border border-sand text-[11px] text-warmgray hover:text-charcoal transition"
                  >
                    <Trash2 className="w-3 h-3" />
                    一键清空示例衣物
                  </button>
                ) : (
                  <button
                    onClick={handleResetDemo}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-stone border border-sand text-[11px] text-mocha hover:bg-sand/60 transition"
                  >
                    <RotateCcw className="w-3 h-3" />
                    载入 9 件示例画报衣橱
                  </button>
                )}
              </div>
            </div>

            {logMode && (
              <div className="rounded-2xl border border-mocha/30 bg-stone px-4 py-3 text-xs text-charcoal">
                点选今天实际穿的单品（可跨分类切换筛选继续选），选好后在底部确认。
              </div>
            )}
            {logToast && !logMode && (
              <div className="fixed z-40 bottom-5 left-1/2 -translate-x-1/2 w-[calc(100%-2rem)] max-w-xl flex items-start justify-between gap-3 rounded-2xl border border-sand bg-white px-4 py-3 text-xs text-charcoal shadow-lg">
                <span>{logToast}</span>
                <button
                  onClick={() => setLogToast(null)}
                  className="text-warmgray hover:text-charcoal shrink-0"
                  aria-label="关闭"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            )}

            {/* Garment Gallery Grid */}
            {loading ? (
              <div className="py-20 text-center text-sm text-warmgray font-serif">
                正在陈列您的私人衣橱藏品...
              </div>
            ) : filteredGarments.length === 0 ? (
              <div className="bg-white border border-sand rounded-3xl p-16 text-center space-y-4">
                <p className="font-serif text-xl text-charcoal">
                  当前筛选条件下暂无衣物单品
                </p>
                <p className="text-xs text-warmgray max-w-md mx-auto">
                  您可以点击右上角「上传现实衣服」拍照入库，或点击「载入 9 件示例画报衣橱」立即体验 AI 穿搭推荐。
                </p>
                <div className="flex justify-center gap-3 pt-2">
                  <button
                    onClick={() => setUploadOpen(true)}
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-charcoal text-linen text-xs font-medium"
                  >
                    <Plus className="w-4 h-4 text-terracotta" />
                    上传第一件现实衣物
                  </button>
                  <button
                    onClick={handleResetDemo}
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-stone border border-sand text-xs text-charcoal"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    载入示例衣橱
                  </button>
                </div>
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-6">
                {filteredGarments.map((g) => {
                  const displayUrl = g.prefer_original
                    ? g.original_image_path
                    : g.cutout_image_path || g.original_image_path;

                  const picked = logIds.includes(g.id);
                  return (
                    <div
                      key={g.id}
                      onClickCapture={
                        logMode
                          ? (e) => {
                              // in log mode the whole card is one toggle
                              e.stopPropagation();
                              e.preventDefault();
                              toggleLogPick(g.id);
                            }
                          : undefined
                      }
                      role={logMode ? "checkbox" : undefined}
                      aria-checked={logMode ? picked : undefined}
                      className={`group relative bg-white border rounded-3xl overflow-hidden flex flex-col justify-between transition-all ${
                        logMode
                          ? `cursor-pointer select-none ${
                              picked
                                ? "border-charcoal ring-2 ring-charcoal shadow-lg"
                                : "border-sand hover:border-mocha/50"
                            }`
                          : "border-sand hover:shadow-lg hover:border-mocha/40"
                      }`}
                    >
                      {logMode && (
                        <span
                          className={`absolute z-10 top-3.5 right-3.5 w-7 h-7 rounded-full border-2 flex items-center justify-center transition ${
                            picked
                              ? "bg-charcoal border-charcoal text-linen"
                              : "bg-white/90 border-sand text-transparent"
                          }`}
                        >
                          <Check className="w-4 h-4" />
                        </span>
                      )}
                      {/* 3:4 Gallery Frame */}
                      <div className="relative aspect-[3/4] w-full bg-[#F4F1EA] flex items-center justify-center p-6 overflow-hidden">
                        <img
                          src={thumb(displayUrl, 500)}
                          alt={g.name}
                          loading="lazy"
                          decoding="async"
                          className="max-h-full max-w-full object-contain transition-transform duration-500 group-hover:scale-105 drop-shadow-[0_10px_20px_rgba(28,27,25,0.1)]"
                        />

                        {/* Top Left Badges */}
                        <div className="absolute top-3.5 left-3.5 flex items-center gap-1.5">
                          <span className="px-2.5 py-0.5 rounded-full bg-white/90 backdrop-blur-sm border border-sand text-[10px] text-mocha font-medium">
                            {CATEGORY_NAME_MAP[g.category] || g.category}
                          </span>
                          {g.is_demo && (
                            <span className="px-2 py-0.5 rounded-full bg-stone/90 border border-sand text-[9px] text-warmgray">
                              示例
                            </span>
                          )}
                          {(g.review_reasons || []).length > 0 && (
                            <span
                              className="px-2 py-0.5 rounded-full bg-amber-100 border border-amber-300 text-[9px] text-amber-900"
                              title={g.review_reasons!.join("；")}
                            >
                              待确认
                            </span>
                          )}
                        </div>

                        {/* Top Right Favorite & Delete */}
                        <div className={`absolute top-3.5 right-3.5 flex items-center gap-1.5 ${logMode ? "hidden" : ""}`}>
                          <button
                            onClick={() => toggleFavorite(g)}
                            className={`p-2 rounded-full backdrop-blur-sm border transition ${
                              g.is_favorite
                                ? "bg-terracotta text-white border-terracotta"
                                : "bg-white/85 text-warmgray border-sand hover:text-charcoal"
                            }`}
                            title="收藏"
                          >
                            <Heart
                              className={`w-3.5 h-3.5 ${
                                g.is_favorite ? "fill-current" : ""
                              }`}
                            />
                          </button>
                          <button
                            onClick={() => setEditing(g)}
                            className="p-2 rounded-full bg-white/85 text-warmgray border border-sand opacity-0 group-hover:opacity-100 hover:text-charcoal transition"
                            title="编辑标签"
                          >
                            <Pencil className="w-3.5 h-3.5" />
                          </button>
                          <button
                            onClick={() => handleDeleteGarment(g.id)}
                            className="p-2 rounded-full bg-white/85 text-warmgray border border-sand opacity-0 group-hover:opacity-100 hover:text-red-600 transition"
                            title="删除单品"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>

                        {/* Bottom Hover Bar: Toggle Cutout/Original & Style with it */}
                        <div className={`absolute bottom-3 left-3 right-3 flex items-center justify-between opacity-0 group-hover:opacity-100 transition-opacity ${logMode ? "hidden" : ""}`}>
                          <button
                            onClick={() => toggleImageVersion(g)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-full bg-white/95 border border-sand text-[10px] text-charcoal shadow-sm hover:bg-stone"
                          >
                            {g.prefer_original ? (
                              <>
                                <Scissors className="w-3 h-3 text-terracotta" />
                                切回抠图
                              </>
                            ) : (
                              <>
                                <ImageIcon className="w-3 h-3 text-mocha" />
                                查看原图
                              </>
                            )}
                          </button>

                          <button
                            onClick={() => handleStyleWithGarment(g.id)}
                            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full bg-charcoal text-linen text-[10px] font-medium shadow-sm hover:bg-mocha"
                          >
                            <Sparkles className="w-3 h-3 text-terracotta" />
                            用它搭明日
                            <ArrowUpRight className="w-3 h-3" />
                          </button>
                        </div>
                      </div>

                      {/* Editorial Metadata Footer */}
                      <div className="p-5 space-y-3 flex-1 flex flex-col justify-between">
                        <div>
                          <div className="flex items-center justify-between text-[11px] text-warmgray">
                            <span>
                              {g.material || "精选面料"} · {g.fit_type}版型
                            </span>
                            <span className="flex items-center gap-0.5">
                              <Thermometer className="w-3 h-3 text-terracotta" />
                              {g.temp_min}~{g.temp_max}°C
                            </span>
                          </div>
                          <h3 className="font-serif text-base text-charcoal mt-1 line-clamp-1">
                            {g.name}
                          </h3>
                          {(g.review_reasons || []).length > 0 ? (
                            <div className="mt-2 p-2.5 rounded-xl bg-amber-50 border border-amber-200 text-[11px] text-amber-900 space-y-1.5">
                              {g.review_reasons!.map((r) => (
                                <p key={r}>· {r}</p>
                              ))}
                              <div className="flex gap-2 pt-0.5">
                                <button
                                  onClick={() => confirmTags(g)}
                                  className="px-2.5 py-1 rounded-full bg-white border border-amber-300 hover:bg-amber-100"
                                >
                                  没问题
                                </button>
                                <button
                                  onClick={() => setEditing(g)}
                                  className="px-2.5 py-1 rounded-full bg-charcoal text-linen hover:bg-mocha"
                                >
                                  修改
                                </button>
                              </div>
                            </div>
                          ) : g.ai_description ? (
                            <p className="text-[11px] text-warmgray mt-1.5 line-clamp-2 leading-relaxed">
                              {g.ai_description}
                            </p>
                          ) : null}
                        </div>

                        <div className="pt-3 border-t border-sand/80 flex items-center justify-between">
                          <div className="flex items-center gap-1.5">
                            <span
                              className="w-3.5 h-3.5 rounded-full border border-black/15"
                              style={{ backgroundColor: g.primary_color_hex }}
                            />
                            <span className="text-xs text-charcoal">
                              {g.primary_color}
                            </span>
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-stone text-warmgray">
                              {g.color_temp}
                            </span>
                          </div>
                          <span className="text-[11px] font-serif text-mocha">
                            已穿 {g.wear_count || 0} 次
                          </span>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {activeTab === "stylist" && (
          <TomorrowStylistView
            garments={garments}
            profile={profile}
            weather={weather}
            preselectedGarmentId={preselectedGarmentId}
            onClearPreselected={() => setPreselectedGarmentId(null)}
            onScheduledToCalendar={fetchAllCoreData}
          />
        )}

        {activeTab === "calendar" && (
          <CalendarInsightsView
            onWakeUpGarment={(gid) => {
              setPreselectedGarmentId(gid);
              setActiveTab("stylist");
            }}
          />
        )}

        {activeTab === "settings" && profile && (
          <ProfileAndSettingsView
            profile={profile}
            weather={weather}
            onProfileUpdated={fetchAllCoreData}
          />
        )}
      </main>

      {activeTab === "wardrobe" && logMode && (
        <div className="sticky bottom-0 z-30 border-t border-sand bg-linen/95 backdrop-blur-md">
          <div className="max-w-7xl mx-auto px-4 sm:px-8 py-3 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3 text-xs text-charcoal">
              <span className="font-serif text-sm">已选 {logIds.length} 件</span>
              <label className="inline-flex items-center gap-1.5 text-warmgray">
                日期
                <input
                  type="date"
                  value={logDate}
                  max={todayDate}
                  onChange={(e) => e.target.value && setLogDate(e.target.value)}
                  className="px-2 py-1 rounded-full bg-white border border-sand text-charcoal focus:outline-none focus:border-mocha"
                />
              </label>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={exitLogMode}
                className="px-4 py-2 rounded-full bg-stone border border-sand text-xs text-charcoal"
              >
                取消
              </button>
              <button
                onClick={submitWornLog}
                disabled={!logIds.length || logSaving}
                className="inline-flex items-center gap-1.5 px-5 py-2 rounded-full bg-charcoal text-linen text-xs font-medium disabled:opacity-40 hover:bg-mocha transition"
              >
                <CalendarCheck className="w-3.5 h-3.5 text-terracotta" />
                {logSaving
                  ? "记录中..."
                  : logDate === todayDate
                  ? "记为今天的穿搭"
                  : `记为 ${logDate} 的穿搭`}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Upload & AI Cataloging Modal */}
      {editing && (
        <GarmentEditModal
          garment={editing}
          onClose={() => setEditing(null)}
          onSaved={replaceGarment}
        />
      )}
      <UploadGarmentModal
        isOpen={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onCreated={fetchAllCoreData}
      />
    </div>
  );
}
