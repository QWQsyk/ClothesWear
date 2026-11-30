"use client";

import React, { useCallback, useEffect, useState } from "react";
import { KeyRound, Plus, Pencil, Trash2, Check, X } from "lucide-react";
import { AISettings } from "@/types";
import { readError } from "@/lib/tryonJobs";

export interface SavedKey {
  id: number;
  label: string;
  base_url: string;
  service: string;
  api_key: string; // masked
  in_use: ("vision" | "text" | "tryon")[];
  created_at: string | null;
  last_used_at: string | null;
}

const SLOT_NAMES: Record<string, string> = { vision: "视觉打标", text: "穿搭推理", tryon: "AI 试穿" };

const QUICK_URLS = [
  { name: "智谱 GLM", url: "https://open.bigmodel.cn/api/paas/v4" },
  { name: "DeepSeek", url: "https://api.deepseek.com" },
  { name: "Gemini", url: "https://generativelanguage.googleapis.com/v1beta" },
  { name: "火山方舟", url: "https://ark.cn-beijing.volces.com/api/v3" },
  { name: "硅基流动", url: "https://api.siliconflow.cn/v1" },
];

interface Props {
  /** bump to re-fetch (e.g. after the AI or try-on settings were saved) */
  refreshToken?: number;
  onApplied: (r: { ai_settings: AISettings | null; tryon_settings: unknown }) => void;
}

function ago(iso: string | null): string {
  if (!iso) return "未使用";
  const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
  const days = Math.floor((Date.now() - d.getTime()) / 86400000);
  if (days <= 0) return "今天用过";
  if (days < 30) return `${days} 天前用过`;
  return `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()} 用过`;
}

export default function ApiKeyManager({ refreshToken, onApplied }: Props) {
  const [keys, setKeys] = useState<SavedKey[]>([]);
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState({ label: "", base_url: QUICK_URLS[0].url, api_key: "" });
  const [editing, setEditing] = useState<{ id: number; label: string; base_url: string } | null>(null);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = useCallback(() => {
    fetch("/api/keys")
      .then((r) => r.json())
      .then((d) => setKeys(d.keys || []))
      .catch(() => undefined);
  }, []);

  useEffect(load, [load, refreshToken]);

  const call = async (label: string, url: string, init: RequestInit) => {
    setBusy(label);
    setMsg(null);
    try {
      const resp = await fetch(url, { headers: { "Content-Type": "application/json" }, ...init });
      if (!resp.ok) throw new Error(await readError(resp));
      const d = await resp.json();
      setKeys(d.keys || []);
      return d;
    } catch (e: any) {
      setMsg({ ok: false, text: e.message });
      return null;
    } finally {
      setBusy("");
    }
  };

  const add = async () => {
    const d = await call("add", "/api/keys", { method: "POST", body: JSON.stringify(draft) });
    if (d) {
      setAdding(false);
      setDraft({ label: "", base_url: QUICK_URLS[0].url, api_key: "" });
      setMsg({ ok: true, text: "已保存。点「用于…」即可切换过去。" });
    }
  };

  const apply = async (k: SavedKey, slot: string) => {
    const d = await call(`apply-${k.id}-${slot}`, `/api/keys/${k.id}/apply`, {
      method: "POST",
      body: JSON.stringify({ slot }),
    });
    if (d) {
      onApplied(d);
      const notes = (d.notes || []).join("；");
      setMsg({ ok: true, text: `「${SLOT_NAMES[slot]}」已切换到「${k.label}」并保存${notes ? `。${notes}` : ""}` });
    }
  };

  const saveEdit = async () => {
    if (!editing) return;
    const d = await call("edit", `/api/keys/${editing.id}`, {
      method: "PATCH",
      body: JSON.stringify({ label: editing.label, base_url: editing.base_url }),
    });
    if (d) setEditing(null);
  };

  const remove = async (k: SavedKey) => {
    if (!window.confirm(`从列表中删除「${k.label}」（${k.api_key}）？删除后无法恢复，需要时得重新粘贴。`)) return;
    await call(`del-${k.id}`, `/api/keys/${k.id}`, { method: "DELETE" });
  };

  const input = "w-full px-3 py-2 rounded-xl bg-linen border border-sand text-xs font-mono text-charcoal";

  return (
    <div className="bg-white border border-sand rounded-3xl p-7 shadow-sm">
      <div className="flex items-start justify-between gap-3 mb-4">
        <div className="flex items-center gap-2">
          <KeyRound className="w-5 h-5 text-terracotta" />
          <div>
            <h3 className="font-serif text-base text-charcoal">API Key 管理</h3>
            <p className="text-[11px] text-warmgray">
              保存过的 Key 都在这里，一键切换给视觉打标、穿搭推理或 AI 试穿使用
            </p>
          </div>
        </div>
        {!adding && (
          <button
            type="button"
            onClick={() => setAdding(true)}
            className="shrink-0 inline-flex items-center gap-1 px-3 py-1.5 rounded-full border border-sand bg-stone text-[11px] text-charcoal hover:bg-sand/60"
          >
            <Plus className="w-3.5 h-3.5" /> 添加 Key
          </button>
        )}
      </div>

      {adding && (
        <div className="mb-4 p-3.5 rounded-2xl border border-sand bg-linen/50 space-y-2.5">
          <div className="flex flex-wrap gap-1.5">
            {QUICK_URLS.map((q) => (
              <button
                key={q.name}
                type="button"
                onClick={() => setDraft({ ...draft, base_url: q.url })}
                className={`px-2.5 py-1 rounded-full border text-[11px] ${
                  draft.base_url === q.url ? "border-charcoal bg-stone" : "border-sand bg-white"
                }`}
              >
                {q.name}
              </button>
            ))}
          </div>
          <input
            className={input}
            placeholder="Base URL"
            value={draft.base_url}
            onChange={(e) => setDraft({ ...draft, base_url: e.target.value })}
          />
          <input
            className={input}
            type="password"
            placeholder="API Key"
            value={draft.api_key}
            onChange={(e) => setDraft({ ...draft, api_key: e.target.value })}
          />
          <input
            className={input.replace("font-mono ", "")}
            placeholder="备注名（可选，例如：Gemini 赠金）"
            value={draft.label}
            onChange={(e) => setDraft({ ...draft, label: e.target.value })}
          />
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setAdding(false)} className="px-3 py-1.5 rounded-full border border-sand text-[11px]">
              取消
            </button>
            <button
              type="button"
              onClick={add}
              disabled={!draft.api_key.trim() || busy === "add"}
              className="px-4 py-1.5 rounded-full bg-charcoal text-linen text-[11px] disabled:opacity-40"
            >
              {busy === "add" ? "保存中..." : "保存"}
            </button>
          </div>
        </div>
      )}

      {keys.length === 0 && !adding && (
        <p className="text-xs text-warmgray py-2">还没有保存的 Key。在上面的 AI 设置或试穿设置里保存过的 Key 会自动出现在这里。</p>
      )}

      <div className="space-y-2.5">
        {keys.map((k) => (
          <div key={k.id} className="p-3 rounded-2xl bg-linen border border-sand">
            {editing?.id === k.id ? (
              <div className="space-y-2">
                <input
                  className={input.replace("font-mono ", "")}
                  value={editing.label}
                  onChange={(e) => setEditing({ ...editing, label: e.target.value })}
                />
                <input
                  className={input}
                  value={editing.base_url}
                  onChange={(e) => setEditing({ ...editing, base_url: e.target.value })}
                />
                <div className="flex justify-end gap-1.5">
                  <button type="button" onClick={() => setEditing(null)} className="p-1.5 rounded-full hover:bg-stone" title="取消">
                    <X className="w-3.5 h-3.5" />
                  </button>
                  <button type="button" onClick={saveEdit} className="p-1.5 rounded-full hover:bg-stone" title="保存">
                    <Check className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ) : (
              <>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-medium text-charcoal truncate">{k.label || k.service}</p>
                    <p className="text-[11px] text-warmgray font-mono truncate">
                      {k.service} · {k.api_key}
                    </p>
                  </div>
                  <div className="flex items-center gap-0.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => setEditing({ id: k.id, label: k.label, base_url: k.base_url })}
                      className="p-1.5 rounded-full hover:bg-stone text-warmgray"
                      title="改备注名 / Base URL"
                    >
                      <Pencil className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => remove(k)}
                      disabled={k.in_use.length > 0}
                      className="p-1.5 rounded-full hover:bg-stone text-warmgray disabled:opacity-30 disabled:cursor-not-allowed"
                      title={k.in_use.length ? "正在使用，先切换到别的 Key 再删除" : "删除"}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
                <div className="mt-2 flex flex-wrap items-center gap-1.5">
                  {(["vision", "text", "tryon"] as const).map((slot) =>
                    k.in_use.includes(slot) ? (
                      <span
                        key={slot}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-charcoal text-linen text-[11px]"
                      >
                        <Check className="w-3 h-3" /> {SLOT_NAMES[slot]}中
                      </span>
                    ) : (
                      <button
                        key={slot}
                        type="button"
                        onClick={() => apply(k, slot)}
                        disabled={!!busy}
                        className="px-2.5 py-1 rounded-full border border-sand bg-white text-[11px] text-charcoal hover:bg-stone disabled:opacity-50"
                      >
                        {busy === `apply-${k.id}-${slot}` ? "切换中..." : `用于${SLOT_NAMES[slot]}`}
                      </button>
                    )
                  )}
                  <span className="ml-auto text-[10px] text-warmgray">{ago(k.last_used_at)}</span>
                </div>
              </>
            )}
          </div>
        ))}
      </div>

      {msg && <p className={`mt-3 text-[11px] ${msg.ok ? "text-emerald-700" : "text-terracotta"}`}>{msg.text}</p>}
    </div>
  );
}
