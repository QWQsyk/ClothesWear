"use client";

import { thumb } from "@/lib/images";
import React, { useState, useEffect } from "react";
import {
  Calendar as CalendarIcon,
  Award,
  Sparkles,
  Trash2,
  Clock,
  ArrowUpRight,
  Layers,
  Stethoscope,
} from "lucide-react";
import { CATEGORY_NAME_MAP, Outfit } from "@/types";

interface CalendarInsightsViewProps {
  onWakeUpGarment: (garmentId: number) => void;
}

interface CalendarLogItem {
  id: number;
  wear_date: string;
  outfit_id: number;
  occasion: string;
  weather_summary: string;
  note: string;
  outfit: Outfit | null;
}

export default function CalendarInsightsView({
  onWakeUpGarment,
}: CalendarInsightsViewProps) {
  const [logs, setLogs] = useState<CalendarLogItem[]>([]);
  const [insights, setInsights] = useState<{
    total_garments: number;
    total_outfits: number;
    scheduled_days: number;
    idle_count: number;
    most_worn: any[];
    idle_garments: any[];
    category_counts: Record<string, number>;
    diagnosis?: { level: "warn" | "info"; title: string; detail: string; suggestion?: string }[];
  } | null>(null);
  const [loading, setLoading] = useState(true);

  const fetchCalendarData = async () => {
    setLoading(true);
    try {
      const resp = await fetch("/api/calendar");
      if (resp.ok) {
        const data = await resp.json();
        setLogs(data.logs || []);
        setInsights(data.insights || null);
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchCalendarData();
  }, []);

  const handleDeleteLog = async (wearDate: string) => {
    const resp = await fetch(`/api/calendar/${wearDate}`, {
      method: "DELETE",
    });
    if (resp.ok) {
      fetchCalendarData();
    }
  };

  return (
    <div className="space-y-8">
      {/* Top KPI Cards */}
      {insights && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="bg-white border border-sand rounded-2xl p-5">
            <p className="text-[10px] tracking-[0.2em] uppercase text-warmgray">
              TOTAL ARCHIVE
            </p>
            <p className="font-serif text-3xl text-charcoal mt-1">
              {insights.total_garments}{" "}
              <span className="text-xs font-sans text-warmgray">件单品</span>
            </p>
          </div>
          <div className="bg-white border border-sand rounded-2xl p-5">
            <p className="text-[10px] tracking-[0.2em] uppercase text-warmgray">
              CURATED LOOKS
            </p>
            <p className="font-serif text-3xl text-charcoal mt-1">
              {insights.total_outfits}{" "}
              <span className="text-xs font-sans text-warmgray">套方案</span>
            </p>
          </div>
          <div className="bg-white border border-sand rounded-2xl p-5">
            <p className="text-[10px] tracking-[0.2em] uppercase text-warmgray">
              CALENDAR LOGS
            </p>
            <p className="font-serif text-3xl text-charcoal mt-1">
              {insights.scheduled_days}{" "}
              <span className="text-xs font-sans text-warmgray">天已排期</span>
            </p>
          </div>
          <div className="bg-white border border-sand rounded-2xl p-5">
            <p className="text-[10px] tracking-[0.2em] uppercase text-warmgray">
              IDLE ITEMS
            </p>
            <p className="font-serif text-3xl text-terracotta mt-1">
              {insights.idle_count}{" "}
              <span className="text-xs font-sans text-warmgray">
                件待唤醒单品
              </span>
            </p>
          </div>
        </div>
      )}

      {/* Wardrobe diagnosis */}
      {insights?.diagnosis && insights.diagnosis.length > 0 && (
        <div className="bg-white border border-sand rounded-3xl p-7">
          <div className="flex items-center gap-3 border-b border-sand pb-4 mb-4">
            <div className="w-10 h-10 rounded-full bg-stone border border-sand flex items-center justify-center">
              <Stethoscope className="w-5 h-5 text-terracotta" />
            </div>
            <div>
              <h3 className="font-serif text-lg text-charcoal">衣橱诊断</h3>
              <p className="text-xs text-warmgray">缺什么、什么买多了、什么一直没穿</p>
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {insights.diagnosis.map((d) => (
              <div
                key={d.title}
                className={`px-4 py-3 rounded-2xl border text-xs leading-relaxed ${
                  d.level === "warn"
                    ? "bg-amber-50 border-amber-200 text-amber-900"
                    : "bg-linen border-sand text-charcoal"
                }`}
              >
                <p className="font-medium">{d.title}</p>
                <p className="mt-1 opacity-80">{d.detail}</p>
                {d.suggestion && (
                  <p className="mt-1.5 font-medium">🛍 购买建议：{d.suggestion}</p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8">
        {/* Left 7 Columns: Outfit Calendar Timeline */}
        <div className="lg:col-span-7 bg-white border border-sand rounded-3xl p-7">
          <div className="flex items-center justify-between border-b border-sand pb-4 mb-6">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-full bg-stone border border-sand flex items-center justify-center">
                <CalendarIcon className="w-5 h-5 text-mocha" />
              </div>
              <div>
                <p className="text-[10px] tracking-[0.22em] uppercase text-warmgray">
                  DAILY OUTFIT CHRONICLE
                </p>
                <h3 className="font-serif text-xl text-charcoal">
                  穿搭日历与历史排期档案
                </h3>
              </div>
            </div>
          </div>

          {loading ? (
            <div className="py-12 text-center text-xs text-warmgray">
              正在读取日历记录...
            </div>
          ) : logs.length === 0 ? (
            <div className="py-16 text-center space-y-2">
              <p className="font-serif text-base text-charcoal">
                日历中暂无排期记录
              </p>
              <p className="text-xs text-warmgray">
                在「明日穿搭造型室」中点击「锁定为明日穿搭」，即可在此追踪每日造型并避免重复穿衣。
              </p>
            </div>
          ) : (
            <div className="space-y-4">
              {logs.map((log) => (
                <div
                  key={log.id}
                  className="p-5 rounded-2xl bg-linen border border-sand flex flex-col sm:flex-row sm:items-center justify-between gap-4"
                >
                  {log.outfit?.tryon_image_path?.includes("/tryons/vto_") && (
                    <a
                      href={log.outfit.tryon_image_path}
                      target="_blank"
                      rel="noreferrer"
                      title="查看试穿大图"
                      className="shrink-0 w-24 aspect-[3/4] rounded-xl overflow-hidden border border-sand bg-white"
                    >
                      <img
                        src={thumb(log.outfit.tryon_image_path, 320)}
                        alt={`${log.outfit.title} 试穿效果`}
                        className="w-full h-full object-cover"
                      />
                    </a>
                  )}
                  <div className="space-y-1.5 flex-1">
                    <div className="flex items-center gap-2.5">
                      <span className="px-3 py-1 rounded-full bg-charcoal text-linen font-mono text-xs">
                        {log.wear_date}
                      </span>
                      <span className="px-2.5 py-0.5 rounded-full bg-stone border border-sand text-xs text-mocha">
                        {log.occasion}
                      </span>
                      {log.weather_summary && (
                        <span className="text-xs text-warmgray">
                          {log.weather_summary}
                        </span>
                      )}
                    </div>

                    <h4 className="font-serif text-base text-charcoal pt-1">
                      {log.outfit ? log.outfit.title : "已归档穿搭方案"}
                    </h4>

                    {log.note && (
                      <p className="text-xs text-warmgray leading-relaxed">
                        心得备注：{log.note}
                      </p>
                    )}

                    {log.outfit && (
                      <div className="flex flex-wrap gap-2 pt-2">
                        {log.outfit.garments.map((g) => (
                          <div
                            key={g.id}
                            className="flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-white border border-sand"
                          >
                            <img
                              src={thumb(g.image_url, 200)}
                              alt={g.name}
                              className="w-6 h-6 object-contain"
                            />
                            <span className="text-[11px] text-charcoal">
                              {g.name}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <button
                    onClick={() => handleDeleteLog(log.wear_date)}
                    className="self-end sm:self-center p-2 rounded-full text-warmgray hover:text-red-600 hover:bg-white transition"
                    title="移除该日排期"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Right 5 Columns: Wardrobe Utilization & Idle Wake-Up */}
        <div className="lg:col-span-5 space-y-6">
          {/* Most Worn Favorites */}
          <div className="bg-white border border-sand rounded-3xl p-6">
            <div className="flex items-center gap-2.5 mb-4">
              <Award className="w-5 h-5 text-terracotta" />
              <div>
                <h4 className="font-serif text-base text-charcoal">
                  高频挚爱单品榜 (CPW 最优)
                </h4>
                <p className="text-[11px] text-warmgray">
                  累计出镜率最高的核心百搭单品
                </p>
              </div>
            </div>
            <div className="space-y-2.5">
              {(insights?.most_worn || []).length === 0 && (
                <p className="text-xs text-warmgray px-1 py-3">
                  还没有穿着记录。在日历里把某套搭配记为当天穿过（或在推荐页「锁定为明日穿搭」），单品的出镜次数就会累计到这里。
                </p>
              )}
              {(insights?.most_worn || []).map((g, idx) => (
                <div
                  key={g.id}
                  className="flex items-center justify-between p-2.5 rounded-2xl bg-linen border border-sand"
                >
                  <div className="flex items-center gap-3">
                    <span className="w-5 text-center font-serif text-xs text-warmgray">
                      0{idx + 1}
                    </span>
                    <div className="w-10 h-12 rounded-xl bg-stone border border-sand flex items-center justify-center p-1">
                      <img
                        src={thumb(g.image_url, 200)}
                        alt={g.name}
                        className="max-h-full max-w-full object-contain"
                      />
                    </div>
                    <div>
                      <p className="text-xs font-medium text-charcoal line-clamp-1">
                        {g.name}
                      </p>
                      <p className="text-[11px] text-warmgray">
                        {CATEGORY_NAME_MAP[g.category] || g.category} ·{" "}
                        {g.primary_color}
                      </p>
                    </div>
                  </div>
                  <span className="px-2.5 py-1 rounded-full bg-white border border-sand text-xs font-serif text-mocha shrink-0">
                    已穿 {g.wear_count} 次
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* Idle Garments Wake-Up List */}
          <div className="bg-white border border-sand rounded-3xl p-6">
            <div className="flex items-center gap-2.5 mb-4">
              <Clock className="w-5 h-5 text-mocha" />
              <div>
                <h4 className="font-serif text-base text-charcoal">
                  压箱底闲置唤醒榜
                </h4>
                <p className="text-[11px] text-warmgray">
                  点击「为它搭一套」，造型师将围绕该闲置单品定制明日穿搭
                </p>
              </div>
            </div>

            {(insights?.idle_garments || []).length === 0 ? (
              <p className="text-xs text-warmgray py-4 text-center">
                太棒了！当前衣橱中的所有单品都已被穿过至少一次。
              </p>
            ) : (
              <div className="space-y-2.5">
                {(insights?.idle_garments || []).map((g) => (
                  <div
                    key={g.id}
                    className="flex items-center justify-between p-2.5 rounded-2xl bg-linen border border-sand"
                  >
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-12 rounded-xl bg-stone border border-sand flex items-center justify-center p-1">
                        <img
                          src={thumb(g.image_url, 200)}
                          alt={g.name}
                          className="max-h-full max-w-full object-contain"
                        />
                      </div>
                      <div>
                        <p className="text-xs font-medium text-charcoal line-clamp-1">
                          {g.name}
                        </p>
                        <p className="text-[11px] text-warmgray">
                          {CATEGORY_NAME_MAP[g.category] || g.category} · 尚未翻牌
                        </p>
                      </div>
                    </div>
                    <button
                      onClick={() => onWakeUpGarment(g.id)}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full bg-charcoal text-linen text-[11px] hover:bg-mocha transition shrink-0"
                    >
                      <Sparkles className="w-3 h-3 text-terracotta" />
                      为它搭一套
                      <ArrowUpRight className="w-3 h-3" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
