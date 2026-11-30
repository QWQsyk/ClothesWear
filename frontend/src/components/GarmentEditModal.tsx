"use client";

import React, { useState } from "react";
import { X, Check, AlertCircle } from "lucide-react";
import { CATEGORY_NAME_MAP, Garment, GarmentCategory } from "@/types";
import { FASHION_PALETTE } from "@/lib/palette";

interface Props {
  garment: Garment;
  onClose: () => void;
  onSaved: (g: Garment) => void;
}

const CATEGORIES: GarmentCategory[] = ["tops", "outerwear", "bottoms", "one_piece", "shoes", "accessories"];
const SEASONS = ["春", "夏", "秋", "冬"];
const FITS = ["修身", "合身", "宽松", "短款", "高腰", "oversize"];

export default function GarmentEditModal({ garment, onClose, onSaved }: Props) {
  const [form, setForm] = useState({
    name: garment.name,
    category: garment.category,
    sub_category: garment.sub_category || "",
    primary_color: garment.primary_color,
    material: garment.material || "",
    fit_type: garment.fit_type || "合身",
    temp_min: garment.temp_min,
    temp_max: garment.temp_max,
    seasons: garment.seasons || [],
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const imgUrl = garment.prefer_original
    ? garment.original_image_path
    : garment.cutout_image_path || garment.original_image_path;

  const save = async () => {
    if (form.temp_min >= form.temp_max) {
      setError("最低温度要低于最高温度");
      return;
    }
    setSaving(true);
    setError("");
    const color = FASHION_PALETTE.find((c) => c.name === form.primary_color);
    const body: Record<string, unknown> = { ...form, tags_confirmed: true };
    if (color && color.name !== garment.primary_color) {
      body.primary_color_hex = color.hex;
      body.color_temp = color.temp;
    }
    try {
      const resp = await fetch(`/api/wardrobe/${garment.id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!resp.ok) throw new Error(`保存失败（${resp.status}）`);
      onSaved(await resp.json());
      onClose();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const input = "mt-1 w-full px-3 py-2 rounded-xl border border-sand bg-linen text-sm";

  return (
    <div className="fixed inset-0 z-50 bg-charcoal/40 flex items-center justify-center p-4" onClick={onClose}>
      <div
        className="bg-white rounded-3xl w-full max-w-2xl max-h-[90vh] overflow-y-auto p-6 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between mb-4">
          <h3 className="font-serif text-lg text-charcoal">核对单品标签</h3>
          <button onClick={onClose} className="p-1.5 rounded-full hover:bg-stone">
            <X className="w-4 h-4" />
          </button>
        </div>

        {(garment.review_reasons || []).length > 0 && (
          <div className="mb-4 px-4 py-3 rounded-2xl bg-amber-50 border border-amber-200 text-xs text-amber-900">
            <p className="font-medium flex items-center gap-1.5">
              <AlertCircle className="w-3.5 h-3.5" /> 系统觉得这几处可能识别错了：
            </p>
            <ul className="list-disc pl-5 mt-1">
              {garment.review_reasons!.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-[180px_1fr] gap-5">
          <div className="aspect-[3/4] rounded-2xl bg-[#F4F1EA] flex items-center justify-center p-3">
            <img src={imgUrl} alt={garment.name} className="max-h-full max-w-full object-contain" />
          </div>
          <div className="space-y-3">
            <div>
              <label className="text-xs text-warmgray">名称</label>
              <input className={input} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-warmgray">类别</label>
                <select
                  className={input}
                  value={form.category}
                  onChange={(e) => setForm({ ...form, category: e.target.value as GarmentCategory })}
                >
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {CATEGORY_NAME_MAP[c]}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-xs text-warmgray">细分品类</label>
                <input
                  className={input}
                  value={form.sub_category}
                  placeholder="如 羽绒服、阔腿裤"
                  onChange={(e) => setForm({ ...form, sub_category: e.target.value })}
                />
              </div>
            </div>
            <div>
              <label className="text-xs text-warmgray">主色</label>
              <div className="mt-1 flex flex-wrap gap-1.5">
                {FASHION_PALETTE.map((c) => (
                  <button
                    key={c.name}
                    type="button"
                    title={c.name}
                    onClick={() => setForm({ ...form, primary_color: c.name })}
                    className={`flex items-center gap-1 px-2 py-1 rounded-full border text-[11px] ${
                      form.primary_color === c.name ? "border-charcoal bg-stone" : "border-sand"
                    }`}
                  >
                    <span className="w-3 h-3 rounded-full border border-black/15" style={{ backgroundColor: c.hex }} />
                    {c.name}
                  </button>
                ))}
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-warmgray">材质</label>
                <input className={input} value={form.material} onChange={(e) => setForm({ ...form, material: e.target.value })} />
              </div>
              <div>
                <label className="text-xs text-warmgray">版型</label>
                <select className={input} value={form.fit_type} onChange={(e) => setForm({ ...form, fit_type: e.target.value })}>
                  {Array.from(new Set([form.fit_type, ...FITS])).map((f) => (
                    <option key={f}>{f}</option>
                  ))}
                </select>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-warmgray">适宜最低温 °C</label>
                <input
                  type="number"
                  className={input}
                  value={form.temp_min}
                  onChange={(e) => setForm({ ...form, temp_min: Number(e.target.value) })}
                />
              </div>
              <div>
                <label className="text-xs text-warmgray">适宜最高温 °C</label>
                <input
                  type="number"
                  className={input}
                  value={form.temp_max}
                  onChange={(e) => setForm({ ...form, temp_max: Number(e.target.value) })}
                />
              </div>
            </div>
            <div>
              <label className="text-xs text-warmgray">适合季节</label>
              <div className="mt-1 flex gap-1.5">
                {SEASONS.map((s) => {
                  const on = form.seasons.includes(s);
                  return (
                    <button
                      key={s}
                      type="button"
                      onClick={() =>
                        setForm({ ...form, seasons: on ? form.seasons.filter((x) => x !== s) : [...form.seasons, s] })
                      }
                      className={`px-3 py-1 rounded-full border text-xs ${on ? "bg-mocha text-linen border-mocha" : "border-sand"}`}
                    >
                      {s}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>

        {error && <p className="mt-3 text-xs text-terracotta">{error}</p>}
        <div className="mt-5 flex justify-end gap-2">
          <button onClick={onClose} className="px-4 py-2 rounded-full bg-stone border border-sand text-xs">
            取消
          </button>
          <button
            onClick={save}
            disabled={saving}
            className="inline-flex items-center gap-1.5 px-5 py-2 rounded-full bg-charcoal text-linen text-xs hover:bg-mocha"
          >
            <Check className="w-3.5 h-3.5" />
            {saving ? "保存中..." : "保存并标为已确认"}
          </button>
        </div>
      </div>
    </div>
  );
}
