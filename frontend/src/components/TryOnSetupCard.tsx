"use client";

import { thumb } from "@/lib/images";
import React, { useEffect, useState } from "react";
import { Shirt, Check, RefreshCw, Trash2, Sparkles, AlertCircle } from "lucide-react";
import { readError, waitForJob } from "@/lib/tryonJobs";

interface TryOnPreset {
  id: string;
  name: string;
  base_url: string;
  model: string;
  max_refs: number;
  desc: string;
}

interface TryOnSettings {
  provider: string;
  base_url: string;
  api_key: string;
  model: string;
  model_image_path: string;
  model_source: string;
  ready: boolean;
  uses_platform?: boolean;
}

interface Props {
  bodyPhotos: { id: string; url: string; label: string }[];
  onSaved?: () => void;
}

export default function TryOnSetupCard({ bodyPhotos, onSaved }: Props) {
  const [presets, setPresets] = useState<TryOnPreset[]>([]);
  const [form, setForm] = useState<TryOnSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [modelBusy, setModelBusy] = useState("");

  useEffect(() => {
    fetch("/api/tryon/settings")
      .then((r) => r.json())
      .then((d) => {
        setPresets(d.presets || []);
        setForm(d.settings);
      })
      .catch(() => undefined);
  }, []);

  if (!form) return null;
  const preset = presets.find((p) => p.id === form.provider);

  const save = async () => {
    setSaving(true);
    setMsg(null);
    try {
      const resp = await fetch("/api/tryon/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          provider: form.provider,
          base_url: form.base_url,
          api_key: form.api_key,
          model: form.model,
        }),
      });
      if (!resp.ok) throw new Error(await readError(resp));
      const d = await resp.json();
      setForm(d.settings);
      setMsg({ ok: true, text: "已保存" });
      onSaved?.();
    } catch (e: any) {
      setMsg({ ok: false, text: e.message });
    } finally {
      setSaving(false);
    }
  };

  const setModel = async (source: "photo" | "virtual", photoId?: string) => {
    setMsg(null);
    setModelBusy(source === "photo" ? "正在处理全身照..." : "正在生成虚拟模特，约 10–60 秒...");
    try {
      if (source === "virtual") await save();
      const resp = await fetch("/api/tryon/model", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source, photo_id: photoId }),
      });
      if (!resp.ok) throw new Error(await readError(resp));
      let d = await resp.json();
      if (d.job_id) {
        const job = await waitForJob(d.job_id, (s) =>
          setModelBusy(`正在生成虚拟模特，已等待 ${Math.round(s)} 秒...`)
        );
        if (job.status === "lost") {
          // backend restarted mid-job: the new model may already be saved
          const cur = (await (await fetch("/api/tryon/settings")).json()).settings;
          if (cur.model_source !== "virtual" || cur.model_image_path === form?.model_image_path)
            throw new Error(job.error);
          d = { settings: cur };
        } else if (job.status !== "done") throw new Error(job.error || "生成失败");
        else d = job.result;
      }
      setForm((f) => (f ? { ...f, ...d.settings, api_key: f.api_key } : d.settings));
    } catch (e: any) {
      setMsg({ ok: false, text: e.message });
    } finally {
      setModelBusy("");
    }
  };

  const clearModel = async () => {
    const resp = await fetch("/api/tryon/model", { method: "DELETE" });
    if (resp.ok) {
      const d = await resp.json();
      setForm((f) => (f ? { ...f, ...d.settings, api_key: f.api_key } : d.settings));
    }
  };

  return (
    <div className="bg-white border border-sand rounded-3xl p-7 shadow-sm">
      <div className="flex items-center gap-3 border-b border-sand pb-4 mb-5">
        <div className="w-10 h-10 rounded-full bg-stone border border-sand flex items-center justify-center">
          <Shirt className="w-5 h-5 text-terracotta" />
        </div>
        <div>
          <p className="text-[10px] tracking-[0.22em] uppercase text-warmgray">VIRTUAL TRY-ON</p>
          <h3 className="font-serif text-xl text-charcoal">AI 模特试穿</h3>
        </div>
        <span
          className={`ml-auto text-[11px] px-2.5 py-1 rounded-full border ${
            form.ready ? "bg-terracotta/10 border-terracotta/40 text-charcoal" : "bg-stone border-sand text-warmgray"
          }`}
        >
          {form.ready ? "已就绪" : "未就绪"}
        </span>
      </div>
      {form.uses_platform && (
        <p className="mb-4 px-3.5 py-2.5 rounded-2xl bg-terracotta/5 border border-terracotta/30 text-[11px] text-charcoal">
          你还没有填自己的图像模型 Key，试穿会用站点提供的服务，每天有次数限制；设置好试穿模特就能用。填自己的 Key 后不限次数。
        </p>
      )}

      <div className="space-y-4">
        <div>
          <label className="text-xs text-warmgray">图像生成服务</label>
          <select
            value={form.provider}
            onChange={(e) => {
              const p = presets.find((x) => x.id === e.target.value);
              setForm({ ...form, provider: e.target.value, base_url: p?.base_url || "", model: p?.model || "" });
            }}
            className="mt-1 w-full px-3 py-2 rounded-xl border border-sand bg-linen text-sm"
          >
            {presets.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          {preset && <p className="text-[11px] text-warmgray mt-1 leading-relaxed">{preset.desc}</p>}
        </div>
        <div>
          <label className="text-xs text-warmgray">API Key（与上面文字模型的 Key 分开）</label>
          <input
            type="password"
            value={form.api_key}
            onChange={(e) => setForm({ ...form, api_key: e.target.value })}
            placeholder="填写该服务的 API Key"
            className="mt-1 w-full px-3 py-2 rounded-xl border border-sand bg-linen text-sm"
          />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="text-xs text-warmgray">模型</label>
            <input
              value={form.model}
              onChange={(e) => setForm({ ...form, model: e.target.value })}
              className="mt-1 w-full px-3 py-2 rounded-xl border border-sand bg-linen text-sm"
            />
          </div>
          <div>
            <label className="text-xs text-warmgray">Base URL</label>
            <input
              value={form.base_url}
              onChange={(e) => setForm({ ...form, base_url: e.target.value })}
              className="mt-1 w-full px-3 py-2 rounded-xl border border-sand bg-linen text-sm"
            />
          </div>
        </div>
        <button
          type="button"
          onClick={save}
          disabled={saving}
          className="w-full inline-flex justify-center items-center gap-2 px-4 py-2.5 rounded-full bg-charcoal text-linen text-xs hover:bg-mocha transition"
        >
          <Check className="w-3.5 h-3.5" />
          {saving ? "保存中..." : "保存试穿服务设置"}
        </button>

        <div className="pt-4 border-t border-sand">
          <h4 className="font-serif text-sm text-charcoal">试穿模特</h4>
          <p className="text-[11px] text-warmgray mt-0.5 leading-relaxed">
            每套搭配都穿在同一个模特身上，方便对比。用自己的全身照效果最贴近真实，但照片会发送给上面选择的图像服务；介意的话用虚拟模特（按身高、体重、体型、肤色生成）。
          </p>

          <div className="flex gap-4 mt-3">
            <div className="w-28 aspect-[3/4] rounded-xl bg-linen border border-sand overflow-hidden flex items-center justify-center shrink-0">
              {form.model_image_path ? (
                <img src={thumb(form.model_image_path, 320)} alt="试穿模特" className="w-full h-full object-cover" />
              ) : (
                <span className="text-[11px] text-warmgray">未设置</span>
              )}
            </div>
            <div className="flex-1 space-y-2">
              {bodyPhotos.length > 0 ? (
                <div className="flex flex-wrap gap-2">
                  {bodyPhotos.map((p, i) => (
                    <button
                      key={p.id}
                      type="button"
                      disabled={!!modelBusy}
                      onClick={() => setModel("photo", p.id)}
                      className="px-3 py-1.5 rounded-full bg-stone border border-sand text-xs hover:bg-sand/60"
                    >
                      用全身照 {i + 1}
                    </button>
                  ))}
                </div>
              ) : (
                <p className="text-[11px] text-warmgray">左侧上传全身照后，可以直接用作模特。</p>
              )}
              <button
                type="button"
                disabled={!!modelBusy}
                onClick={() => setModel("virtual")}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-stone border border-sand text-xs hover:bg-sand/60"
              >
                <Sparkles className="w-3.5 h-3.5 text-terracotta" />
                {form.model_source === "virtual" ? "重新生成虚拟模特" : "生成虚拟模特"}
              </button>
              {form.model_image_path && (
                <button
                  type="button"
                  disabled={!!modelBusy}
                  onClick={clearModel}
                  className="ml-2 inline-flex items-center gap-1 text-[11px] text-warmgray hover:text-terracotta"
                >
                  <Trash2 className="w-3 h-3" /> 清除
                </button>
              )}
              {modelBusy && (
                <p className="text-[11px] text-warmgray flex items-center gap-1.5">
                  <RefreshCw className="w-3 h-3 animate-spin" /> {modelBusy}
                </p>
              )}
            </div>
          </div>
        </div>

        {msg && (
          <p className={`text-xs flex items-start gap-1.5 ${msg.ok ? "text-charcoal" : "text-terracotta"}`}>
            {msg.ok ? <Check className="w-3.5 h-3.5 mt-0.5" /> : <AlertCircle className="w-3.5 h-3.5 mt-0.5" />}
            {msg.text}
          </p>
        )}
      </div>
    </div>
  );
}
