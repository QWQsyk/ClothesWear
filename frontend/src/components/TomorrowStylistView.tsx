"use client";

import { thumb } from "@/lib/images";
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
  ThumbsUp,
  ThumbsDown,
} from "lucide-react";
import {
  CanvasItem,
  CATEGORY_NAME_MAP,
  Garment,
  Outfit,
  UserProfile,
  WeatherInfo,
} from "@/types";
import LookbookCanvas, { TryOnInfo } from "./LookbookCanvas";
import DislikeReasonPicker, { DislikeReason, DISLIKE_REASON_LABEL } from "./DislikeReasonPicker";
import { readError, waitForJob } from "@/lib/tryonJobs";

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

const WEEKDAYS = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];

function addDays(isoDate: string, days: number): string {
  // pure calendar arithmetic in UTC, so the browser's timezone can't shift it
  const d = new Date(isoDate + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/**
 * The 7 plannable days, starting at "tomorrow" *in the profile city's timezone*
 * (the backend's forecast date), not the browser's clock.
 */
function buildPlanDays(cityTomorrow: string) {
  return Array.from({ length: 7 }, (_, i) => {
    const date = addDays(cityTomorrow, i);
    const wd = WEEKDAYS[new Date(date + "T00:00:00Z").getUTCDay()];
    const label = i === 0 ? "明天" : i === 1 ? "后天" : wd;
    return { date, label, sub: `${date.slice(5)} ${wd}` };
  });
}

function browserTomorrow(): string {
  const d = new Date(Date.now() + 86400000);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

const QUICK_REFINE_PROMPTS = [
  "换双更舒适休闲的鞋履",
  "明天早晚偏凉，换件更保暖的外套",
  "下装想换成深色系，更显瘦利落",
  "整体风格再智性正式一点",
];

type TryOnState = TryOnInfo & { loading: boolean };
const EMPTY_TRYON: TryOnState = {
  outfitId: 0, elapsed: 0, warnings: [], message: "", error: "", loading: false,
};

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
  const [reasonFor, setReasonFor] = useState<number | null>(null); // outfit showing the 👎 reason picker
  const [activeIdx, setActiveIdx] = useState(0);
  const [generating, setGenerating] = useState(false);
  const [refining, setRefining] = useState(false);
  const [refineInput, setRefineInput] = useState("");
  // try-on state per outfit, so one look generating doesn't block the others
  const [tryOn, setTryOn] = useState<Record<number, TryOnState>>({});
  const patchTryOn = (id: number, patch: Partial<TryOnState>) =>
    setTryOn((prev) => ({
      ...prev,
      [id]: { ...EMPTY_TRYON, ...prev[id], outfitId: id, ...patch },
    }));
  const [tryOnReady, setTryOnReady] = useState(false);
  const [pricePerImage, setPricePerImage] = useState<number | null>(null);
  const [compareOpen, setCompareOpen] = useState(false);
  const [latestIds, setLatestIds] = useState<number[]>([]);
  // phase-2 looks waiting for the user, when they were already working on phase-1 looks
  const [pendingFull, setPendingFull] = useState<Outfit[] | null>(null);
  const touchedRef = React.useRef(false);
  const [prefSummary, setPrefSummary] = useState<{
    n_signals: number; liked: string[]; disliked: string[];
  } | null>(null);
  const loadPrefs = () =>
    fetch("/api/stylist/preferences")
      .then((r) => r.json())
      .then(setPrefSummary)
      .catch(() => undefined);
  useEffect(() => {
    fetch("/api/tryon/settings")
      .then((r) => r.json())
      .then((d) => {
        setTryOnReady(!!d.settings?.ready);
        setPricePerImage(d.settings?.price_per_image ?? null);
      })
      .catch(() => undefined);
    loadPrefs();
  }, []);
  const [scheduleToast, setScheduleToast] = useState("");
  const PLAN_DAYS = React.useMemo(
    () => buildPlanDays(weather?.date || browserTomorrow()),
    [weather?.date]
  );
  const [targetDate, setTargetDate] = useState(PLAN_DAYS[0].date);
  // when the city forecast arrives (or the city changes), snap to its tomorrow
  useEffect(() => {
    if (!PLAN_DAYS.some((d) => d.date === targetDate)) setTargetDate(PLAN_DAYS[0].date);
  }, [PLAN_DAYS]);
  const [planWeather, setPlanWeather] = useState<WeatherInfo | null>(null);
  const [polishing, setPolishing] = useState(false);
  // Forecast for the chosen day (falls back to the page-level tomorrow forecast)
  const shownWeather: WeatherInfo | null =
    planWeather && planWeather.date === targetDate
      ? planWeather
      : targetDate === PLAN_DAYS[0].date
      ? weather
      : planWeather;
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

  const generateRequest = (mode: "fast" | "full", replaceIds: number[] = []) =>
    fetch("/api/stylist/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        occasion,
        mood,
        must_include_ids: mustIncludeIds,
        wake_up_idle: wakeUpIdle,
        target_date: targetDate,
        mode,
        replace_ids: replaceIds,
      }),
    });

  const replaceOutfits = (fresh: Outfit[], dropIds: number[]) => {
    setOutfits((prev) => [...fresh, ...prev.filter((o) => !dropIds.includes(o.id))]);
    setLatestIds(fresh.map((o) => o.id));
    setActiveIdx(0);
  };
  const discard = (ids: number[]) =>
    ids.length &&
    fetch("/api/stylist/outfits/discard", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids }),
    }).catch(() => undefined);

  const handleGenerate = async () => {
    setGenerating(true);
    setScheduleToast("");
    setPendingFull(null);
    setCompareOpen(false);
    touchedRef.current = false;
    let fastIds: number[] = [];
    try {
      // Phase 1: rule engine only — shows looks within a second or two
      const resp = await generateRequest("fast");
      if (resp.ok) {
        const data = await resp.json();
        setWardrobeNotes(data.wardrobe_notes || []);
        setPlanWeather(data.weather || null);
        if (data.outfits?.length) {
          fastIds = data.outfits.map((o: Outfit) => o.id);
          replaceOutfits(data.outfits, []);
        }
      }
    } finally {
      setGenerating(false);
    }
    if (!fastIds.length) return;

    // Phase 2: LLM curation. Swap in silently only if the user hasn't started on the
    // phase-1 looks; otherwise offer it, so nothing changes under their eyes.
    setPolishing(true);
    try {
      const resp = await generateRequest("full");
      if (resp.ok) {
        const data = await resp.json();
        if (data.outfits?.length) {
          if (touchedRef.current) {
            setPendingFull(data.outfits);
          } else {
            replaceOutfits(data.outfits, fastIds);
            discard(fastIds);
          }
        }
      }
    } finally {
      setPolishing(false);
    }
  };

  const acceptPendingFull = () => {
    if (!pendingFull) return;
    const old = latestIds;
    replaceOutfits(pendingFull, old);
    discard(old);
    setPendingFull(null);
  };
  const keepCurrent = () => {
    if (!pendingFull) return;
    discard(pendingFull.map((o) => o.id));
    setPendingFull(null);
  };

  const sendFeedback = async (outfit: Outfit, body: Record<string, unknown>) => {
    const resp = await fetch(`/api/stylist/outfits/${outfit.id}/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    touchedRef.current = true;
    if (resp.ok) {
      const updated: Outfit = await resp.json();
      setOutfits((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
      loadPrefs();
    }
    return resp.ok;
  };

  const handleFeedback = async (outfit: Outfit, signal: "like" | "dislike") => {
    const next = outfit.user_feedback === signal ? "clear" : signal;
    // 👎 counts right away; the reason picker then refines what it teaches
    const ok = await sendFeedback(outfit, { signal: next });
    setReasonFor(ok && next === "dislike" ? outfit.id : null);
  };

  const handleDislikeReason = async (outfit: Outfit, reason: DislikeReason, garmentIds?: number[]) => {
    if (await sendFeedback(outfit, { signal: "dislike", reason, garment_ids: garmentIds })) setReasonFor(null);
  };

  const handleRefineOutfit = async (instructionText?: string) => {
    const activeOutfit = outfits[activeIdx];
    const text = (instructionText ?? refineInput).trim();
    if (!activeOutfit || !text) return;

    setRefining(true);
    touchedRef.current = true;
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
        if (updated.tryon_cleared) {
          patchTryOn(updated.id, {
            warnings: [], error: "",
            message: "单品已更换，旧的试穿图对不上了，已清除。点「生成试穿效果」重新试穿。",
          });
        }
        setRefineInput("");
        loadPrefs();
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

  const applyTryOnResult = (outfitId: number, data: any) => {
    if (data.outfit) {
      setOutfits((prev) => prev.map((o) => (o.id === data.outfit.id ? data.outfit : o)));
    }
    patchTryOn(outfitId, {
      loading: false,
      warnings: data.warnings || [],
      message: data.stale
        ? "生成期间单品被更换了，这张图没有采用，请重新试穿。"
        : data.message || "",
    });
  };

  const followJob = async (outfitId: number, jobId: string) => {
    const before = outfits.find((o) => o.id === outfitId)?.tryon_image_path || "";
    const job = await waitForJob(jobId, (elapsed) => patchTryOn(outfitId, { elapsed }));
    if (job.status === "lost") {
      // the job record is gone, but the picture may already be saved on the outfit
      try {
        const list: Outfit[] = await (await fetch("/api/stylist/outfits")).json();
        const saved = list.find((o) => o.id === outfitId);
        const path = saved?.tryon_image_path || "";
        if (saved && path.includes("/tryons/vto_") && path !== before) {
          applyTryOnResult(outfitId, { outfit: saved });
          return;
        }
      } catch {}
    }
    if (job.status !== "done") {
      patchTryOn(outfitId, { loading: false, error: job.error || "试穿生成失败" });
      return;
    }
    applyTryOnResult(outfitId, job.result);
  };

  const handleGenerateTryOn = async (outfitId: number, force = false) => {
    touchedRef.current = true;
    patchTryOn(outfitId, { loading: true, elapsed: 0, warnings: [], message: "", error: "" });
    try {
      const resp = await fetch(
        `/api/tryon/outfits/${outfitId}${force ? "?force=true" : ""}`,
        { method: "POST" }
      );
      if (!resp.ok) throw new Error(await readError(resp));
      const data = await resp.json();
      if (data.job_id) await followJob(outfitId, data.job_id);
      else applyTryOnResult(outfitId, data);
    } catch (e: any) {
      patchTryOn(outfitId, { loading: false, error: e.message || "试穿生成失败" });
    }
  };

  // looks of the latest generation (fallback: the first three shown)
  const batchOutfits = (latestIds.length
    ? outfits.filter((o) => latestIds.includes(o.id))
    : outfits.slice(0, 3)
  ).slice(0, 6);
  const isRealTryOn = (o: Outfit) => (o.tryon_image_path || "").includes("/tryons/vto_");
  const batchTodo = batchOutfits.filter((o) => !isRealTryOn(o) && !tryOn[o.id]?.loading);

  const handleTryOnAll = async () => {
    touchedRef.current = true;
    setCompareOpen(true);
    const ids = batchTodo.map((o) => o.id);
    if (!ids.length) return;
    ids.forEach((id) =>
      patchTryOn(id, { loading: true, elapsed: 0, warnings: [], message: "", error: "" })
    );
    try {
      const resp = await fetch("/api/tryon/batch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ outfit_ids: ids }),
      });
      if (!resp.ok) throw new Error(await readError(resp));
      const data = await resp.json();
      (data.skipped || []).forEach((id: number) => patchTryOn(id, { loading: false }));
      await Promise.all(
        Object.entries(data.jobs as Record<string, string>).map(([oid, jid]) =>
          followJob(Number(oid), jid)
        )
      );
    } catch (e: any) {
      ids.forEach((id) => patchTryOn(id, { loading: false, error: e.message || "批量试穿失败" }));
    }
  };

  const handleLockForTomorrow = async (outfit: Outfit) => {
    const tomorrow = outfit.weather_snapshot?.date || targetDate;
    const w = outfit.weather_snapshot?.date ? outfit.weather_snapshot : shownWeather;
    const weatherSummary = w
      ? `${w.temp_min}°C~${w.temp_max}°C ${w.weather_desc}`
      : "适宜温度";
    const dayLabel = PLAN_DAYS.find((d) => d.date === tomorrow)?.label || tomorrow;

    const resp = await fetch("/api/calendar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        wear_date: tomorrow,
        outfit_id: outfit.id,
        occasion: outfit.occasion || occasion,
        weather_summary: weatherSummary,
        note: `已锁定${dayLabel}穿搭：${outfit.title}`,
      }),
    });
    if (resp.ok) {
      setScheduleToast(
        `已将「${outfit.title}」锁定为${dayLabel} (${tomorrow}) 的穿搭，并更新单品穿着次数！`
      );
      setOutfits((prev) => prev.map((o) => (o.id === outfit.id ? { ...o, is_saved: true } : o)));
      onScheduledToCalendar();
    }
  };

  const activeOutfit = outfits[activeIdx] || null;
  const dayInfo = PLAN_DAYS.find((d) => d.date === targetDate) || PLAN_DAYS[0];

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
                  FORECAST · {shownWeather?.city || "上海"}
                </span>
                <div className="flex items-baseline gap-2 mt-1">
                  <span className="font-serif text-3xl text-charcoal">
                    {shownWeather ? `${shownWeather.temp_min}° ~ ${shownWeather.temp_max}°C` : "13° ~ 20°C"}
                  </span>
                  <span className="text-sm text-mocha">
                    {shownWeather?.weather_icon || "🌤️"}{" "}
                    {shownWeather?.weather_desc || "秋高气爽"}
                  </span>
                </div>
              </div>
              <CloudSun className="w-7 h-7 text-terracotta shrink-0" />
            </div>

            <div className="flex items-center gap-4 mt-3 pt-3 border-t border-sand text-xs text-warmgray">
              <span className="flex items-center gap-1">
                <Thermometer className="w-3.5 h-3.5 text-mocha" />
                温差{" "}
                {shownWeather
                  ? `${shownWeather.temp_max - shownWeather.temp_min}°C`
                  : "7°C"}
              </span>
              <span className="flex items-center gap-1">
                <Droplets className="w-3.5 h-3.5 text-mocha" />
                降水概率 {shownWeather?.rain_prob ?? 10}%
              </span>
              {shownWeather?.feels_min !== undefined &&
                shownWeather.feels_max !== undefined &&
                (shownWeather.feels_min !== shownWeather.temp_min ||
                  shownWeather.feels_max !== shownWeather.temp_max) && (
                  <span
                    className="flex items-center gap-1 text-mocha"
                    title={`已计入风速 ${shownWeather.wind_kmh ?? 0}km/h 和你的怕冷/怕热设置`}
                  >
                    体感 {shownWeather.feels_min}°~{shownWeather.feels_max}°
                  </span>
                )}
              <span className="font-mono text-[11px]">
                {shownWeather?.date || "明日"}
              </span>
            </div>

            <p className="text-xs text-mocha mt-3 leading-relaxed bg-stone/70 px-3 py-2 rounded-xl border border-sand/80">
              {shownWeather?.advice ||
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

            {/* Target date */}
            <div>
              <label className="block text-xs text-warmgray mb-2">
                为哪一天搭配（天气按当天预报）
              </label>
              <div className="flex flex-wrap gap-2">
                {PLAN_DAYS.map((d) => (
                  <button
                    key={d.date}
                    type="button"
                    onClick={() => {
                      setTargetDate(d.date);
                      setPlanWeather(null);
                      if (d.date !== PLAN_DAYS[0].date) {
                        fetch(`/api/settings/weather?date=${d.date}`)
                          .then((r) => (r.ok ? r.json() : null))
                          .then((w) => w && setPlanWeather(w))
                          .catch(() => {});
                      }
                    }}
                    className={`px-3 py-1.5 rounded-xl text-left border transition ${
                      targetDate === d.date
                        ? "bg-charcoal text-linen border-charcoal shadow-sm"
                        : "bg-linen text-warmgray border-sand hover:text-charcoal"
                    }`}
                  >
                    <span className="block text-xs font-medium">{d.label}</span>
                    <span className="block text-[10px] opacity-70">{d.sub}</span>
                  </button>
                ))}
              </div>
            </div>

            {/* Occasion Chips */}
            <div>
              <label className="block text-xs text-warmgray mb-2">
                1. 选择{dayInfo.label}的主要场合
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
                        src={thumb(imgUrl, 200)}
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

            <div className="pt-1 flex flex-wrap items-center justify-end gap-3">
              {prefSummary && prefSummary.n_signals > 0 && (
                <p className="text-[11px] text-warmgray flex-1 min-w-[220px]">
                  推荐会参考你的 {prefSummary.n_signals} 条反馈
                  {prefSummary.liked?.length ? `，偏爱：${prefSummary.liked.slice(0, 3).join("、")}` : ""}
                  {prefSummary.disliked?.length ? `；少推：${prefSummary.disliked.slice(0, 2).join("、")}` : ""}
                </p>
              )}
              <button
                type="button"
                onClick={handleGenerate}
                disabled={generating}
                className="inline-flex items-center gap-2 px-7 py-3 rounded-full bg-charcoal text-linen text-xs font-medium hover:bg-mocha transition shadow-md"
              >
                {generating ? (
                  <>
                    <Loader2 className="w-4 h-4 text-terracotta animate-spin" />
                    正在按天气与搭配法则组合衣橱单品...
                  </>
                ) : (
                  <>
                    <Sparkles className="w-4 h-4 text-terracotta" />
                    为{dayInfo.label}生成穿搭方案
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      </div>

      {polishing && (
        <div className="px-5 py-3 rounded-2xl bg-stone border border-sand text-xs text-mocha flex items-center gap-2">
          <Loader2 className="w-3.5 h-3.5 animate-spin text-terracotta" />
          已先给出规则引擎的方案，AI 造型师正在结合场合与你的偏好精修。你还没动这些方案的话，完成后会自动换上；已经在看或试穿的话，会先问你。
        </div>
      )}

      {pendingFull && (
        <div className="px-5 py-3 rounded-2xl bg-white border border-terracotta/40 text-xs text-charcoal flex flex-wrap items-center gap-3">
          <Sparkles className="w-4 h-4 text-terracotta" />
          <span className="flex-1 min-w-[200px]">
            AI 造型师精修好了 {pendingFull.length} 套新方案：
            {pendingFull.map((o) => o.title).join("、")}
          </span>
          <button
            onClick={acceptPendingFull}
            className="px-4 py-1.5 rounded-full bg-charcoal text-linen hover:bg-mocha"
          >
            换成精修版
          </button>
          <button
            onClick={keepCurrent}
            className="px-4 py-1.5 rounded-full bg-stone border border-sand hover:bg-sand/60"
          >
            保留当前方案
          </button>
        </div>
      )}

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
          <div className="-mx-4 px-4 sm:mx-0 sm:px-0 flex items-center gap-3 overflow-x-auto pb-1 snap-x snap-mandatory sm:snap-none [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            {outfits.slice(0, 6).map((o, idx) => (
              <button
                key={o.id}
                onClick={() => {
                  touchedRef.current = true;
                  setActiveIdx(idx);
                  setCompareOpen(false);
                }}
                className={`shrink-0 snap-start max-w-[78vw] sm:max-w-none px-5 py-3 rounded-2xl border text-left transition ${
                  activeIdx === idx
                    ? "bg-charcoal text-linen border-charcoal shadow-md"
                    : "bg-white text-charcoal border-sand hover:border-mocha/50"
                }`}
              >
                <div className="flex items-center justify-between gap-4">
                  <span className="text-[10px] tracking-[0.18em] uppercase opacity-75">
                    PROPOSAL 0{idx + 1}
                    {o.source === "stylist" && <span className="ml-1.5 normal-case tracking-normal">· 造型师提案</span>}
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
                {(tryOn[o.id]?.loading || isRealTryOn(o)) && (
                  <p className="text-[10px] mt-1 flex items-center gap-1 opacity-80">
                    {tryOn[o.id]?.loading ? (
                      <>
                        <Loader2 className="w-3 h-3 animate-spin" /> 试穿生成中 {Math.round(tryOn[o.id]?.elapsed || 0)}s
                      </>
                    ) : (
                      <>
                        <Check className="w-3 h-3" /> 已试穿
                      </>
                    )}
                  </p>
                )}
              </button>
            ))}
          </div>

          {/* Try-on all looks + comparison */}
          {tryOnReady && batchOutfits.length > 1 && (
            <div className="flex flex-wrap items-center gap-3">
              <button
                onClick={handleTryOnAll}
                disabled={!batchTodo.length && batchOutfits.every((o) => isRealTryOn(o))}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-charcoal text-linen text-xs hover:bg-mocha transition disabled:opacity-60"
              >
                <Sparkles className="w-3.5 h-3.5 text-terracotta" />
                {batchTodo.length
                  ? `一键试穿这 ${batchTodo.length} 套` +
                    (pricePerImage ? `（约 ¥${(pricePerImage * batchTodo.length).toFixed(2)}，自动重试时最多翻倍）` : "")
                  : "都已试穿"}
              </button>
              <button
                onClick={() => setCompareOpen((v) => !v)}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-stone border border-sand text-xs text-charcoal hover:bg-sand/60"
              >
                {compareOpen ? "收起对比" : "并排对比试穿效果"}
              </button>
            </div>
          )}

          {compareOpen && (
            <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
              {batchOutfits.map((o) => {
                const st = tryOn[o.id];
                const idx = outfits.findIndex((x) => x.id === o.id);
                return (
                  <button
                    key={o.id}
                    onClick={() => {
                      setActiveIdx(idx);
                      setCompareOpen(false);
                    }}
                    className="text-left bg-white border border-sand rounded-2xl overflow-hidden hover:border-mocha/60 hover:shadow-md transition"
                  >
                    <div className="aspect-[3/4] bg-[#F7F4EE] flex items-center justify-center">
                      {st?.loading ? (
                        <span className="text-xs text-warmgray flex items-center gap-1.5">
                          <Loader2 className="w-3.5 h-3.5 animate-spin" /> 生成中 {Math.round(st.elapsed)}s
                        </span>
                      ) : isRealTryOn(o) ? (
                        <img src={thumb(o.tryon_image_path, 800)} alt={o.title} loading="lazy" className="w-full h-full object-cover" />
                      ) : (
                        <span className="text-xs text-warmgray px-4 text-center">
                          {st?.error || "还没试穿"}
                        </span>
                      )}
                    </div>
                    <div className="p-3">
                      <p className="font-serif text-sm text-charcoal line-clamp-1">{o.title}</p>
                      <p className="text-[11px] text-warmgray mt-0.5">审美分 {o.aesthetic_score} · 点击查看详情</p>
                    </div>
                  </button>
                );
              })}
            </div>
          )}

          {/* Main Active Outfit Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
            {/* Left 5 Columns: Interactive Lookbook Collage & Virtual Try-On */}
            <div className="lg:col-span-5">
              <LookbookCanvas
                outfit={activeOutfit}
                onSaveLayout={handleSaveCanvasLayout}
                onGenerateTryOn={handleGenerateTryOn}
                tryOnLoading={!!tryOn[activeOutfit.id]?.loading}
                tryOnReady={tryOnReady}
                tryOnInfo={tryOn[activeOutfit.id] || null}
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
                      {activeOutfit.source === "stylist" && (
                        <span className="inline-flex items-center gap-1 whitespace-nowrap px-2.5 py-0.5 rounded-full bg-terracotta/10 border border-terracotta/40 text-[11px] text-charcoal">
                          <Sparkles className="w-3 h-3 text-terracotta" /> 造型师提案
                        </span>
                      )}
                      <span className="text-xs text-warmgray">
                        审美契合度 {activeOutfit.aesthetic_score}%
                      </span>
                    </div>
                    <h2 className="font-serif text-2xl text-charcoal mt-2">
                      {activeOutfit.title}
                    </h2>
                    <p className="text-xs text-warmgray mt-1">
                      {activeOutfit.source === "stylist" && activeOutfit.theme && activeOutfit.theme !== activeOutfit.subtitle && (
                        <span className="block mb-1 text-charcoal">创意主题：{activeOutfit.theme}</span>
                      )}
                      {activeOutfit.subtitle}
                      {activeOutfit.taste_note && (
                        <span className="block mt-1.5 text-[11px] text-terracotta">
                          {activeOutfit.taste_note}
                        </span>
                      )}
                    </p>
                  </div>

                  <div className="shrink-0 flex items-center gap-2">
                    <button
                      onClick={() => handleFeedback(activeOutfit, "like")}
                      title="喜欢：收藏这套，并让推荐更懂你"
                      className={`p-2.5 rounded-full border transition ${
                        activeOutfit.user_feedback === "like"
                          ? "bg-emerald-600 text-white border-emerald-600"
                          : "bg-white text-warmgray border-sand hover:text-charcoal"
                      }`}
                    >
                      <ThumbsUp className="w-4 h-4" />
                    </button>
                    <button
                      onClick={() => handleFeedback(activeOutfit, "dislike")}
                      title="不喜欢：以后少推荐这类组合"
                      className={`p-2.5 rounded-full border transition ${
                        activeOutfit.user_feedback === "dislike"
                          ? "bg-red-500 text-white border-red-500"
                          : "bg-white text-warmgray border-sand hover:text-charcoal"
                      }`}
                    >
                      <ThumbsDown className="w-4 h-4" />
                    </button>
                    <button
                      onClick={() => handleLockForTomorrow(activeOutfit)}
                      className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-terracotta text-white text-xs font-medium hover:opacity-95 transition shadow-sm"
                    >
                      <CalendarCheck className="w-4 h-4" />
                      锁定为
                      {PLAN_DAYS.find((d) => d.date === (activeOutfit.weather_snapshot?.date || targetDate))?.label ||
                        activeOutfit.weather_snapshot?.date}
                      穿搭
                    </button>
                  </div>
                </div>

                {activeOutfit.user_feedback === "dislike" &&
                  (reasonFor === activeOutfit.id ? (
                    <DislikeReasonPicker
                      key={activeOutfit.id}
                      garments={activeOutfit.garments || []}
                      current={activeOutfit.user_feedback_reason}
                      onPick={(r, ids) => handleDislikeReason(activeOutfit, r, ids)}
                      onSkip={() => setReasonFor(null)}
                    />
                  ) : (
                    <p className="text-[11px] text-warmgray -mt-2">
                      已点踩
                      {activeOutfit.user_feedback_reason
                        ? `：${DISLIKE_REASON_LABEL[activeOutfit.user_feedback_reason] || ""}`
                        : ""}
                      <button
                        type="button"
                        onClick={() => setReasonFor(activeOutfit.id)}
                        className="ml-2 underline hover:text-charcoal"
                      >
                        {activeOutfit.user_feedback_reason ? "改原因" : "说说原因"}
                      </button>
                    </p>
                  ))}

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
                            src={thumb(g.image_url, 200)}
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
                      placeholder="说说想怎么改，如：皮鞋换成运动鞋"
                      className="flex-1 min-w-0 px-4 py-2.5 rounded-full bg-linen border border-sand text-base sm:text-xs text-charcoal focus:outline-none focus:border-mocha"
                    />
                    <button
                      type="button"
                      disabled={refining || !refineInput.trim()}
                      onClick={() => handleRefineOutfit()}
                      className="shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 px-4 sm:px-5 py-2.5 rounded-full bg-charcoal text-linen text-xs font-medium hover:bg-mocha disabled:opacity-50 transition"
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
