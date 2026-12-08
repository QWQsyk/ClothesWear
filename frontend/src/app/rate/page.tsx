"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ArrowLeft, BarChart3, Heart, Minus, RefreshCw, Sparkles, X } from "lucide-react";
import DislikeReasonPicker, { DislikeReason, DISLIKE_REASON_LABEL } from "@/components/DislikeReasonPicker";

interface RateGarment {
  id: number;
  name: string;
  category: string;
  primary_color: string;
  image_url: string;
}

interface RateLook {
  id: string;
  scenario: { occasion: string; temp_min: number; temp_max: number; wind_kmh?: number };
  title: string;
  garments: RateGarment[];
  rating: number | null;
  reason?: string;
  reason_garment_ids?: number[];
}

interface Summary {
  total: number;
  rated: number;
  like: number;
  so_so: number;
  no: number;
  no_with_reason?: number;
}

interface EvalResult {
  n: number;
  n_reasons?: number;
  configs: Record<string, number>;
  message?: string;
  thermal_bias?: number;
  thermal_bias_sweep?: Record<string, number>;
  thermal_bias_best?: number;
  wind?: { n_windy: number; with_wind: number; without_wind: number };
}

const biasLabel = (b: number) =>
  b === 0 ? "正常" : b < 0 ? `怕冷 ${Math.abs(b)}°` : `怕热 ${b}°`;

const CONFIG_LABELS: Record<string, string> = {
  rules: "只用规则",
  style: "+ FashionCLIP 风格",
  taste: "+ 你的口味向量（不看原因）",
  reasons: "+ 口味向量 + 点踩原因",
};

const CHOICES: { value: number; label: string; icon: React.ReactNode; active: string }[] = [
  { value: 1, label: "喜欢", icon: <Heart className="w-3.5 h-3.5" />, active: "bg-terracotta text-white border-terracotta" },
  { value: 0, label: "一般", icon: <Minus className="w-3.5 h-3.5" />, active: "bg-mocha text-white border-mocha" },
  { value: -1, label: "不要", icon: <X className="w-3.5 h-3.5" />, active: "bg-charcoal text-white border-charcoal" },
];

export default function RatePage() {
  const [looks, setLooks] = useState<RateLook[]>([]);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [evalRes, setEvalRes] = useState<EvalResult | null>(null);
  const [onlyUnrated, setOnlyUnrated] = useState(true);
  const [reasonFor, setReasonFor] = useState<string | null>(null); // look showing the "why not" picker

  const load = useCallback(async () => {
    const d = await (await fetch("/api/rating", { cache: "no-store" })).json();
    setLooks(d.looks || []);
    setSummary(d.summary);
  }, []);

  useEffect(() => {
    load().catch(() => setError("加载失败，请确认后端已启动"));
  }, [load]);

  const newBatch = async () => {
    setBusy("正在生成约 30 套搭配，大约 1 分钟...");
    setError("");
    try {
      const r = await fetch("/api/rating/batch?n_scenarios=10", { method: "POST" });
      if (!r.ok) throw new Error(await r.text());
      await load();
      setOnlyUnrated(true);
    } catch (e: any) {
      setError(`生成失败：${e.message}`);
    } finally {
      setBusy("");
    }
  };

  const post = async (id: string, body: Record<string, unknown>) => {
    const r = await fetch(`/api/rating/${id}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (r.ok) setSummary((await r.json()).summary);
  };

  const rate = async (id: string, value: number) => {
    const current = looks.find((l) => l.id === id)?.rating;
    const next = current === value ? null : value;
    setLooks((ls) => ls.map((l) => (l.id === id ? { ...l, rating: next, reason: "" } : l)));
    setReasonFor(next === -1 ? id : null);
    await post(id, { rating: next });
  };

  const rateReason = async (id: string, reason: DislikeReason, garmentIds?: number[]) => {
    setLooks((ls) => ls.map((l) => (l.id === id ? { ...l, reason, reason_garment_ids: garmentIds || [] } : l)));
    setReasonFor(null);
    await post(id, { rating: -1, reason, garment_ids: garmentIds });
  };

  const runEval = async () => {
    setBusy("正在评估...");
    try {
      setEvalRes(await (await fetch("/api/rating/eval", { cache: "no-store" })).json());
    } finally {
      setBusy("");
    }
  };

  const shown = onlyUnrated ? looks.filter((l) => l.rating === null || l.id === reasonFor) : looks;

  return (
    <main className="max-w-6xl mx-auto px-4 sm:px-6 py-8 space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-sand pb-5">
        <div>
          <a href="/" className="inline-flex items-center gap-1 text-xs text-warmgray hover:text-terracotta">
            <ArrowLeft className="w-3.5 h-3.5" /> 返回衣橱
          </a>
          <p className="text-[10px] tracking-[0.22em] uppercase text-warmgray mt-3">TASTE CALIBRATION</p>
          <h1 className="font-serif text-3xl text-charcoal">给搭配打分</h1>
          <p className="text-xs text-warmgray mt-1 max-w-xl leading-relaxed">
            按第一眼感觉打分即可。你的评分会让推荐学习你的口味（包括没被评过、但风格相近的单品），也用来检验每次算法改动是不是真的更合你心意。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {summary && (
            <span className="text-xs text-warmgray">
              已评 {summary.rated} / {summary.total} · 喜欢 {summary.like} · 一般 {summary.so_so} · 不要 {summary.no}
              {summary.no > 0 && `（${summary.no_with_reason ?? 0} 条带原因）`}
            </span>
          )}
          <button
            type="button"
            onClick={newBatch}
            disabled={!!busy}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-charcoal text-linen text-xs hover:bg-mocha transition disabled:opacity-50"
          >
            <Sparkles className="w-3.5 h-3.5" /> 再来一批（约 30 套）
          </button>
          <button
            type="button"
            onClick={runEval}
            disabled={!!busy || !summary || summary.rated < 6}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-stone border border-sand text-xs hover:bg-sand/60 disabled:opacity-50"
          >
            <BarChart3 className="w-3.5 h-3.5" /> 评估算法
          </button>
        </div>
      </header>

      {busy && (
        <p className="text-xs text-warmgray flex items-center gap-1.5">
          <RefreshCw className="w-3.5 h-3.5 animate-spin" /> {busy}
        </p>
      )}
      {error && <p className="text-xs text-terracotta">{error}</p>}

      {evalRes && (
        <section className="bg-white border border-sand rounded-3xl p-6 shadow-sm">
          <h2 className="font-serif text-lg text-charcoal">算法和你的口味有多一致</h2>
          {evalRes.message ? (
            <p className="text-xs text-warmgray mt-2">{evalRes.message}</p>
          ) : (
            <>
              <p className="text-[11px] text-warmgray mt-1">
                基于 {evalRes.n} 条评分（其中 {evalRes.n_reasons ?? 0} 条「不要」带原因）：在「你更喜欢 A 而不是 B」的所有组合里，算法也给 A 打了更高分的比例。50% 等于随机。口味向量用交叉验证，不会拿一套搭配的评分去给它自己打分。
              </p>
              <div className="mt-4 space-y-2">
                {Object.entries(evalRes.configs).map(([k, v]) => (
                  <div key={k} className="flex items-center gap-3">
                    <span className="w-40 text-xs text-charcoal">{CONFIG_LABELS[k] || k}</span>
                    <div className="flex-1 h-2 rounded-full bg-stone overflow-hidden">
                      <div className="h-full bg-terracotta" style={{ width: `${Math.round(v * 100)}%` }} />
                    </div>
                    <span className="w-12 text-right text-xs tabular-nums">{Math.round(v * 100)}%</span>
                  </div>
                ))}
              </div>
              {evalRes.thermal_bias_sweep && (
                <div className="mt-5 pt-4 border-t border-sand">
                  <h3 className="text-xs text-charcoal">怕冷 / 怕热校准</h3>
                  <p className="text-[11px] text-warmgray mt-1">
                    把「只用规则」的打分按不同的体感偏移重算一遍。和你评分最一致的是
                    「{biasLabel(evalRes.thermal_bias_best ?? 0)}」，你现在设置的是「{biasLabel(evalRes.thermal_bias ?? 0)}」，可在「我的档案」里调整。
                  </p>
                  <div className="mt-3 flex items-end gap-1.5 h-20">
                    {Object.entries(evalRes.thermal_bias_sweep).map(([k, v]) => {
                      const b = Number(k);
                      const best = b === evalRes.thermal_bias_best;
                      return (
                        <div key={k} className="flex-1 flex flex-col items-center gap-1" title={`${biasLabel(b)}：${Math.round(v * 100)}%`}>
                          <span className="text-[10px] tabular-nums text-warmgray">{Math.round(v * 100)}</span>
                          <div
                            className={`w-full rounded-t ${best ? "bg-terracotta" : "bg-sand"}`}
                            style={{ height: `${Math.max(4, (v - 0.4) * 100)}%` }}
                          />
                          <span className="text-[10px] text-warmgray tabular-nums">{b > 0 ? `+${b}` : b}</span>
                        </div>
                      );
                    })}
                  </div>
                  {evalRes.wind && (
                    <p className="text-[11px] text-warmgray mt-3">
                      风寒修正（{evalRes.wind.n_windy} 条带风速的评分）：考虑风 {Math.round(evalRes.wind.with_wind * 100)}% ·
                      不考虑风 {Math.round(evalRes.wind.without_wind * 100)}%
                    </p>
                  )}
                </div>
              )}
            </>
          )}
        </section>
      )}

      <div className="flex items-center gap-3 text-xs">
        <button
          type="button"
          onClick={() => setOnlyUnrated(true)}
          className={`px-3 py-1 rounded-full border ${onlyUnrated ? "bg-charcoal text-linen border-charcoal" : "border-sand"}`}
        >
          未评分 {looks.filter((l) => l.rating === null).length}
        </button>
        <button
          type="button"
          onClick={() => setOnlyUnrated(false)}
          className={`px-3 py-1 rounded-full border ${!onlyUnrated ? "bg-charcoal text-linen border-charcoal" : "border-sand"}`}
        >
          全部 {looks.length}
        </button>
      </div>

      {looks.length === 0 && !busy && (
        <div className="text-center py-16 text-sm text-warmgray">还没有待评分的搭配，点「再来一批」开始。</div>
      )}
      {looks.length > 0 && shown.length === 0 && (
        <div className="text-center py-16 text-sm text-warmgray">这一批都评完了，可以点「评估算法」看看结果。</div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {shown.map((l) => (
          <article key={l.id} className="bg-white border border-sand rounded-3xl p-4 shadow-sm flex flex-col">
            <div className="flex items-center justify-between text-[11px] text-warmgray">
              <span className="px-2 py-0.5 rounded-full bg-stone border border-sand text-mocha">{l.scenario.occasion}</span>
              <span>
                {l.scenario.temp_min}~{l.scenario.temp_max}°C
                {l.scenario.wind_kmh ? ` · 风 ${l.scenario.wind_kmh}km/h` : ""}
              </span>
            </div>
            <div className="grid grid-cols-3 gap-2 mt-3 flex-1">
              {l.garments.map((g) => (
                <div key={g.id} className="aspect-square rounded-xl bg-linen border border-sand/60 overflow-hidden" title={g.name}>
                  {g.image_url ? (
                    <img src={g.image_url} alt={g.name} className="w-full h-full object-contain" />
                  ) : (
                    <span className="text-[10px] p-1 block">{g.name}</span>
                  )}
                </div>
              ))}
            </div>
            <p className="text-[11px] text-warmgray mt-2 line-clamp-2">{l.garments.map((g) => g.name).join(" · ")}</p>
            <div className="grid grid-cols-3 gap-2 mt-3">
              {CHOICES.map((c) => (
                <button
                  key={c.value}
                  type="button"
                  onClick={() => rate(l.id, c.value)}
                  className={`inline-flex justify-center items-center gap-1 py-1.5 rounded-full border text-xs transition ${
                    l.rating === c.value ? c.active : "border-sand hover:bg-stone"
                  }`}
                >
                  {c.icon}
                  {c.label}
                </button>
              ))}
            </div>
            {l.rating === -1 &&
              (reasonFor === l.id ? (
                <div className="mt-3">
                  <DislikeReasonPicker
                    compact
                    garments={l.garments}
                    current={l.reason}
                    onPick={(r, ids) => rateReason(l.id, r, ids)}
                    onSkip={() => setReasonFor(null)}
                  />
                </div>
              ) : (
                <p className="text-[11px] text-warmgray mt-2">
                  {l.reason ? `原因：${DISLIKE_REASON_LABEL[l.reason] || l.reason}` : "没写原因"}
                  <button type="button" onClick={() => setReasonFor(l.id)} className="ml-2 underline hover:text-charcoal">
                    {l.reason ? "改" : "补一个"}
                  </button>
                </p>
              ))}
          </article>
        ))}
      </div>
    </main>
  );
}
