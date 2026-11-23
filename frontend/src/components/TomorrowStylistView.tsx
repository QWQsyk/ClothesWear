"use client";

import React, { useState, useEffect } from "react";
import {
  Sparkles,
  CalendarCheck,
  Send,
  CloudSun,
  Thermometer,
  Droplets,
  Check,
  Loader2,
  MessageSquare,
  Palette,
  Ruler,
  Lightbulb,
  X,
} from "lucide-react";
import {
  CanvasItem,
  CATEGORY_NAME_MAP,
  Garment,
  Outfit,
  UserProfile,
  WeatherInfo,
} from "@/types";
import LookbookCanvas from "./LookbookCanvas";

interface TomorrowStylistViewProps {
  garments: Garment[];
  profile: UserProfile | null;
  weather: WeatherInfo | null;
  preselectedGarmentId: number | null;
  onClearPreselected: () => void;
  onScheduledToCalendar: () => void;
}

const OCCASIONS = [
  "日常通勤",
  "重要会议",
  "约会看展",
  "周末休闲",
  "户外旅行",
  "聚餐派对",
];

const QUICK_REFINE_PROMPTS = [
  "换双更舒适休闲的鞋履",
  "明天早晚偏凉，换件更保暖的外套",
  "下装想换成深色系，更显瘦利落",
  "整体风格再智性正式一点",
];

export default function TomorrowStylistView({
  garments,
  profile,
  weather,
  preselectedGarmentId,
  onClearPreselected,
  onScheduledToCalendar,
}: TomorrowStylistViewProps) {
  const [occasion, setOccasion] = useState("日常通勤");
  const [mood, setMood] = useState("");
  const [mustIncludeIds, setMustIncludeIds] = useState<number[]>([]);
  const [wakeUpIdle, setWakeUpIdle] = useState(false);

  const [outfits, setOutfits] = useState<Outfit[]>([]);
  const [activeIdx, setActiveIdx] = useState(0);
  const [generating, setGenerating] = useState(false);
  const [refining, setRefining] = useState(false);
  const [refineInput, setRefineInput] = useState("");
  const [tryOnLoading, setTryOnLoading] = useState(false);
  const [scheduleToast, setScheduleToast] = useState("");
  const [wardrobeNotes, setWardrobeNotes] = useState<string[]>([]);

  useEffect(() => {
    if (
      preselectedGarmentId &&
      !mustIncludeIds.includes(preselectedGarmentId)
    ) {
      setMustIncludeIds([preselectedGarmentId]);
      onClearPreselected();
    }
  }, [preselectedGarmentId]);

  const fetchSavedOutfits = async () => {
    try {
      const resp = await fetch("/api/stylist/outfits");
      if (resp.ok) {
        const data = await resp.json();
        setOutfits(data);
      }
    } catch {}
  };

  useEffect(() => {
    fetchSavedOutfits();
  }, []);

  const toggleMustInclude = (id: number) => {
    setMustIncludeIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleGenerate = async () => {
    setGenerating(true);
    setScheduleToast("");
    try {
      const resp = await fetch("/api/stylist/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          occasion,
          mood,
          must_include_ids: mustIncludeIds,
          wake_up_idle: wakeUpIdle,
        }),
      });
      if (resp.ok) {
        const data = await resp.json();
        setWardrobeNotes(data.wardrobe_notes || []);
        if (data.outfits?.length) {
          setOutfits((prev) => [...data.outfits, ...prev]);
          setActiveIdx(0);
        }
      }
    } finally {
      setGenerating(false);
    }
  };

  const handleRefineOutfit = async (instructionText?: string) => {
    const activeOutfit = outfits[activeIdx];
    const text = (instructionText ?? refineInput).trim();
    if (!activeOutfit || !text) return;

    setRefining(true);
    try {
      const resp = await fetch(
        `/api/stylist/outfits/${activeOutfit.id}/refine`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ instruction: text }),
        }
      );
      if (resp.ok) {
        const updated: Outfit = await resp.json();
        setOutfits((prev) =>
          prev.map((o) => (o.id === updated.id ? updated : o))
        );
        setRefineInput("");
      }
    } finally {
      setRefining(false);
    }
  };

  const handleSaveCanvasLayout = async (
    outfitId: number,
    layout: CanvasItem[]
  ) => {
    const resp = await fetch(`/api/stylist/outfits/${outfitId}/canvas`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ canvas_layout: layout }),
    });
    if (resp.ok) {
      const updated: Outfit = await resp.json();
      setOutfits((prev) =>
        prev.map((o) => (o.id === updated.id ? updated : o))
      );
    }
  };

  const handleGenerateTryOn = async (outfitId: number) => {
    setTryOnLoading(true);
    try {
      const resp = await fetch(`/api/stylist/outfits/${outfitId}/tryon`, {
        method: "POST",
      });
      if (resp.ok) {
        const data = await resp.json();
        if (data.outfit) {
          setOutfits((prev) =>
            prev.map((o) => (o.id === data.outfit.id ? data.outfit : o))
          );
        }
      }
    } finally {
      setTryOnLoading(false);
    }
  };

  const handleLockForTomorrow = async (outfit: Outfit) => {
    const tomorrow =
      weather?.date ||
      new Date(Date.now() + 86400000).toISOString().slice(0, 10);
    const weatherSummary = weather
      ? `${weather.temp_min}°C~${weather.temp_max}°C ${weather.weather_desc}`
      : "适宜温度";

    const resp = await fetch("/api/calendar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        wear_date: tomorrow,
        outfit_id: outfit.id,
        occasion: outfit.occasion || occasion,
        weather_summary: weatherSummary,
        note: `已锁定明日穿搭：${outfit.title}`,
      }),
    });
    if (resp.ok) {
      setScheduleToast(
        `已将「${outfit.title}」锁定为明天 (${tomorrow}) 的专属穿搭，并更新单品穿着次数！`
      );
      onScheduledToCalendar();
    }
  };

  const activeOutfit = outfits[activeIdx] || null;

  return (
    <div className="space-y-8">
      {/* Top Curation Control Panel */}
      <div className="bg-white border border-sand rounded-3xl p-7 shadow-sm">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Weather Banner (4 cols) */}
          <div className="lg:col-span-4 bg-linen border border-sand rounded-2xl p-5 flex flex-col justify-between">
            <div className="flex items-start justify-between">
              <div>
                <span className="text-[10px] tracking-[0.2em] uppercase text-warmgray">
                  TOMORROW&apos;S FORECAST · {weather?.city || "上海"}
                </span>
                <div className="flex items-baseline gap-2 mt-1">
                  <span className="font-serif text-3xl text-charcoal">
                    {weather ? `${weather.temp_min}° ~ ${weather.temp_max}°C` : "13° ~ 20°C"}
                  </span>
                  <span className="text-sm text-mocha">
                    {weather?.weather_icon || "🌤️"}{" "}
                    {weather?.weather_desc || "秋高气爽"}
                  </span>
                </div>
              </div>
              <CloudSun className="w-7 h-7 text-terracotta shrink-0" />
            </div>

            <div className="flex items-center gap-4 mt-3 pt-3 border-t border-sand text-xs text-warmgray">
              <span className="flex items-center gap-1">
                <Thermometer className="w-3.5 h-3.5 text-mocha" />
                温差{" "}
                {weather
                  ? `${weather.temp_max - weather.temp_min}°C`
                  : "7°C"}
              </span>
              <span className="flex items-center gap-1">
                <Droplets className="w-3.5 h-3.5 text-mocha" />
                降水概率 {weather?.rain_prob ?? 10}%
              </span>
              <span className="font-mono text-[11px]">
                {weather?.date || "明日"}
              </span>
            </div>

            <p className="text-xs text-mocha mt-3 leading-relaxed bg-stone/70 px-3 py-2 rounded-xl border border-sand/80">
              {weather?.advice ||
                "体感微凉舒适，非常适合风衣、西装外套与羊绒针织的层次叠穿。"}
            </p>
          </div>

          {/* Styling Request Controls (8 cols) */}
          <div className="lg:col-span-8 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <p className="text-[10px] tracking-[0.22em] uppercase text-warmgray">
                  AI PERSONAL STYLIST STUDIO
                </p>
                <h3 className="font-serif text-xl text-charcoal">
                  明日穿什么 · 定制高审美穿搭方案
                </h3>
              </div>
              {profile && (
                <span className="text-xs text-warmgray bg-stone px-3 py-1 rounded-full border border-sand">
                  已关联档案：{profile.height_cm}cm · {profile.body_shape} ·{" "}
                  {profile.skin_tone}
                </span>
              )}
            </div>

            {/* Occasion Chips */}
            <div>
              <label className="block text-xs text-warmgray mb-2">
                1. 选择明日主要场合
              </label>
              <div className="flex flex-wrap gap-2">
                {OCCASIONS.map((occ) => (
                  <button
                    key={occ}
                    type="button"
                    onClick={() => setOccasion(occ)}
                    className={`px-4 py-1.5 rounded-full text-xs font-medium border transition ${
                      occasion === occ
                        ? "bg-charcoal text-linen border-charcoal shadow-sm"
                        : "bg-linen text-warmgray border-sand hover:text-charcoal"
                    }`}
                  >
                    {occ}
                  </button>
                ))}
              </div>
            </div>

            {/* Mood Input + Wake Up Idle Toggle */}
            <div className="grid grid-cols-1 sm:grid-cols-12 gap-3 items-center">
              <div className="sm:col-span-8">
                <label className="block text-xs text-warmgray mb-1">
                  2. 明日心情或特别审美诉求 (可选)
                </label>
                <input
                  value={mood}
                  onChange={(e) => setMood(e.target.value)}
                  placeholder="例如：想穿出松弛老钱风、或者需要见客户显得干练温柔..."
                  className="w-full px-3.5 py-2 rounded-xl bg-linen border border-sand text-xs text-charcoal focus:outline-none focus:border-mocha"
                />
              </div>
              <div className="sm:col-span-4 pt-4">
                <label className="flex items-center gap-2 cursor-pointer select-none px-3 py-2 rounded-xl bg-linen border border-sand">
                  <input
                    type="checkbox"
                    checked={wakeUpIdle}
                    onChange={(e) => setWakeUpIdle(e.target.checked)}
                    className="rounded accent-charcoal"
                  />
                  <span className="text-xs text-charcoal">
                    优先唤醒闲置未穿单品
                  </span>
                </label>
              </div>
            </div>

            {/* Optional: Pick Must-Include Garments from Wardrobe */}
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label className="text-xs text-warmgray">
                  3. 指定明天想穿的主角单品 (可选，点击衣橱缩略图即可围绕它搭配)
                </label>
                {mustIncludeIds.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setMustIncludeIds([])}
                    className="text-[11px] text-terracotta hover:underline flex items-center gap-0.5"
                  >
                    <X className="w-3 h-3" /> 清空指定 ({mustIncludeIds.length})
                  </button>
                )}
              </div>
              <div className="flex items-center gap-2 overflow-x-auto pb-2">
                {garments.map((g) => {
                  const selected = mustIncludeIds.includes(g.id);
                  const imgUrl = g.prefer_original
                    ? g.original_image_path
                    : g.cutout_image_path || g.original_image_path;
                  return (
                    <button
                      key={g.id}
                      type="button"
                      onClick={() => toggleMustInclude(g.id)}
                      className={`group relative shrink-0 flex items-center gap-2 px-2.5 py-1.5 rounded-xl border text-left transition ${
                        selected
                          ? "bg-mocha text-linen border-mocha shadow-sm"
                          : "bg-linen/80 text-charcoal border-sand hover:border-warmgray"
                      }`}
                    >
                      <img
                        src={imgUrl}
                        alt={g.name}
                        className="w-7 h-8 object-contain rounded bg-white/80 p-0.5"
                      />
                      <div className="max-w-[110px]">
                        <p className="text-[11px] font-medium truncate">
                          {g.name}
                        </p>
                        <p
                          className={`text-[10px] ${
                            selected ? "text-stone" : "text-warmgray"
                          }`}
                        >
                          {CATEGORY_NAME_MAP[g.category]}
                        </p>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="pt-1 flex justify-end">
              <button
                type="button"
                onClick={handleGenerate}
                disabled={generating}
                className="inline-flex items-center gap-2 px-7 py-3 rounded-full bg-charcoal text-linen text-xs font-medium hover:bg-mocha transition shadow-md"
              >
                {generating ? (
                  <>
                    <Loader2 className="w-4 h-4 text-terracotta animate-spin" />
                    造型师正在结合天气与三色法则为您搭配...
                  </>
                ) : (
                  <>
                    <Sparkles className="w-4 h-4 text-terracotta" />
                    为我生成明日高审美穿搭方案 (3套灵感)
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      </div>

      {scheduleToast && (
        <div className="px-5 py-3.5 rounded-2xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-900 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Check className="w-4 h-4 text-emerald-600" />
            <span>{scheduleToast}</span>
          </div>
          <button
            onClick={() => setScheduleToast("")}
            className="text-emerald-700 hover:underline"
          >
            知道了
          </button>
        </div>
      )}

      {/* Wardrobe gap notes from the stylist engine */}
      {wardrobeNotes.length > 0 && (
        <div className="rounded-2xl border border-amber-200 bg-amber-50 px-5 py-3 text-xs text-amber-900 space-y-1">
          <div className="font-medium">衣橱缺口提示</div>
          {wardrobeNotes.map((n) => (
            <div key={n}>· {n}</div>
          ))}
        </div>
      )}

      {/* Outfits Switcher & Editorial Workspace */}
      {outfits.length > 0 && activeOutfit && (
        <div className="space-y-5">
          {/* Look Selector Tabs */}
          <div className="flex items-center gap-3 overflow-x-auto pb-1">
            {outfits.slice(0, 6).map((o, idx) => (
              <button
                key={o.id}
                onClick={() => setActiveIdx(idx)}
                className={`shrink-0 px-5 py-3 rounded-2xl border text-left transition ${
                  activeIdx === idx
                    ? "bg-charcoal text-linen border-charcoal shadow-md"
                    : "bg-white text-charcoal border-sand hover:border-mocha/50"
                }`}
              >
                <div className="flex items-center justify-between gap-4">
                  <span className="text-[10px] tracking-[0.18em] uppercase opacity-75">
                    PROPOSAL 0{idx + 1}
                  </span>
                  <span
                    className={`text-[10px] px-2 py-0.5 rounded-full ${
                      activeIdx === idx
                        ? "bg-terracotta text-white"
                        : "bg-stone text-mocha"
                    }`}
                  >
                    审美分 {o.aesthetic_score}
                  </span>
                </div>
                <p className="font-serif text-sm mt-1 line-clamp-1">
                  {o.title}
                </p>
              </button>
            ))}
          </div>

          {/* Main Active Outfit Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
            {/* Left 5 Columns: Interactive Lookbook Collage & Virtual Try-On */}
            <div className="lg:col-span-5">
              <LookbookCanvas
                outfit={activeOutfit}
                onSaveLayout={handleSaveCanvasLayout}
                onGenerateTryOn={handleGenerateTryOn}
                tryOnLoading={tryOnLoading}
              />
            </div>

            {/* Right 7 Columns: Styling Breakdown & Conversational Refinement */}
            <div className="lg:col-span-7 space-y-6">
              <div className="bg-white border border-sand rounded-3xl p-7 shadow-sm space-y-6">
                {/* Title & Lock Button */}
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 border-b border-sand pb-5">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="px-2.5 py-0.5 rounded-full bg-stone border border-sand text-[11px] text-mocha">
                        {activeOutfit.occasion}
                      </span>
                      <span className="text-xs text-warmgray">
                        审美契合度 {activeOutfit.aesthetic_score}%
                      </span>
                    </div>
                    <h2 className="font-serif text-2xl text-charcoal mt-2">
                      {activeOutfit.title}
                    </h2>
                    <p className="text-xs text-warmgray mt-1">
                      {activeOutfit.subtitle}
                    </p>
                  </div>

                  <button
                    onClick={() => handleLockForTomorrow(activeOutfit)}
                    className="shrink-0 inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-terracotta text-white text-xs font-medium hover:opacity-95 transition shadow-sm"
                  >
                    <CalendarCheck className="w-4 h-4" />
                    锁定为明日穿搭
                  </button>
                </div>

                {/* Selected Wardrobe Garments Strip */}
                <div>
                  <h4 className="text-xs tracking-[0.15em] uppercase text-warmgray mb-3">
                    本套搭配选用的衣橱真品 ({activeOutfit.garments?.length || 0} 件)
                  </h4>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                    {(activeOutfit.garments || []).map((g) => (
                      <div
                        key={g.id}
                        className="flex items-center gap-3 p-2.5 rounded-2xl bg-linen border border-sand"
                      >
                        <div className="w-12 h-14 rounded-xl bg-white border border-sand flex items-center justify-center p-1 shrink-0">
                          <img
                            src={g.image_url}
                            alt={g.name}
                            className="max-h-full max-w-full object-contain"
                          />
                        </div>
                        <div className="min-w-0">
                          <p className="text-[10px] text-warmgray">
                            {CATEGORY_NAME_MAP[g.category] || g.category}
                          </p>
                          <p className="text-xs font-medium text-charcoal truncate">
                            {g.name}
                          </p>
                          <div className="flex items-center gap-1.5 mt-1">
                            <span
                              className="w-2.5 h-2.5 rounded-full border border-black/15"
                              style={{ backgroundColor: g.primary_color_hex }}
                            />
                            <span className="text-[10px] text-warmgray">
                              {g.primary_color}
                            </span>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* 3 Golden Styling Pillars */}
                <div className="grid grid-cols-1 gap-4">
                  <div className="p-4 rounded-2xl bg-linen border border-sand">
                    <div className="flex items-center gap-2 text-xs font-medium text-mocha mb-1.5">
                      <Palette className="w-4 h-4 text-terracotta" />
                      色彩呼应与材质肌理美学 (Color & Texture Harmony)
                    </div>
                    <p className="text-xs text-charcoal leading-relaxed">
                      {activeOutfit.styling_reason}
                    </p>
                  </div>

                  {activeOutfit.proportion_analysis && (
                    <div className="p-4 rounded-2xl bg-linen border border-sand">
                      <div className="flex items-center gap-2 text-xs font-medium text-mocha mb-1.5">
                        <Ruler className="w-4 h-4 text-terracotta" />
                        身材修饰与廓形比例分析 (Silhouette Balance)
                      </div>
                      <p className="text-xs text-charcoal leading-relaxed">
                        {activeOutfit.proportion_analysis}
                      </p>
                    </div>
                  )}

                  {activeOutfit.styling_tips && (
                    <div className="p-4 rounded-2xl bg-stone/70 border border-sand">
                      <div className="flex items-center gap-2 text-xs font-medium text-mocha mb-1.5">
                        <Lightbulb className="w-4 h-4 text-terracotta" />
                        造型师穿法细节小贴士 (Stylist&apos;s Secret Tips)
                      </div>
                      <p className="text-xs text-charcoal leading-relaxed">
                        {activeOutfit.styling_tips}
                      </p>
                    </div>
                  )}
                </div>

                {/* Conversational Refinement Box */}
                <div className="pt-4 border-t border-sand space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <MessageSquare className="w-4 h-4 text-terracotta" />
                      <h4 className="font-serif text-sm text-charcoal">
                        对话式微调（对某件单品不满意？直接让造型师从衣橱换一件）
                      </h4>
                    </div>
                  </div>

                  {/* Quick Refine Chips */}
                  <div className="flex flex-wrap gap-1.5">
                    {QUICK_REFINE_PROMPTS.map((q) => (
                      <button
                        key={q}
                        type="button"
                        disabled={refining}
                        onClick={() => handleRefineOutfit(q)}
                        className="px-3 py-1 rounded-full bg-linen border border-sand text-[11px] text-mocha hover:border-mocha transition"
                      >
                        “{q}”
                      </button>
                    ))}
                  </div>

                  {/* Chat History */}
                  {(activeOutfit.chat_history || []).length > 0 && (
                    <div className="space-y-2 max-h-40 overflow-y-auto p-3 rounded-2xl bg-linen border border-sand">
                      {activeOutfit.chat_history.map((msg, idx) => (
                        <div
                          key={idx}
                          className={`text-xs leading-relaxed ${
                            msg.role === "user"
                              ? "text-warmgray"
                              : "text-charcoal font-medium"
                          }`}
                        >
                          <span className="font-serif mr-1.5">
                            {msg.role === "user" ? "你：" : "造型师："}
                          </span>
                          {msg.content}
                        </div>
                      ))}
                    </div>
                  )}

                  {/* Input Bar */}
                  <div className="flex gap-2">
                    <input
                      value={refineInput}
                      onChange={(e) => setRefineInput(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") handleRefineOutfit();
                      }}
                      placeholder="告诉造型师你的微调想法，如：把皮鞋换成运动鞋、或者换件浅色上衣..."
                      className="flex-1 px-4 py-2.5 rounded-full bg-linen border border-sand text-xs text-charcoal focus:outline-none focus:border-mocha"
                    />
                    <button
                      type="button"
                      disabled={refining || !refineInput.trim()}
                      onClick={() => handleRefineOutfit()}
                      className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-charcoal text-linen text-xs font-medium hover:bg-mocha disabled:opacity-50 transition"
                    >
                      <Send className="w-3.5 h-3.5" />
                      {refining ? "调整中..." : "微调方案"}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
