"use client";

import React, { useState } from "react";
import { thumb } from "@/lib/images";

export type DislikeReason = "too_cold" | "too_hot" | "colors" | "item" | "occasion";

export const DISLIKE_REASONS: { value: DislikeReason; label: string; hint: string }[] = [
  { value: "too_cold", label: "太冷了", hint: "以后按更冷的体感给你搭" },
  { value: "too_hot", label: "太热了", hint: "以后按更热的体感给你搭" },
  { value: "colors", label: "配色不搭", hint: "只记住这几件放一起不好看" },
  { value: "item", label: "不喜欢某一件", hint: "只少推你选中的那件" },
  { value: "occasion", label: "不适合场合", hint: "只在这个场合少推这些单品" },
];

export const DISLIKE_REASON_LABEL: Record<string, string> = Object.fromEntries(
  DISLIKE_REASONS.map((r) => [r.value, r.label])
);

interface PickerGarment {
  id: number;
  name: string;
  image_url: string;
}

/**
 * Shown right after a 👎: one tap says *why*, so the engine learns the right thing
 * (warmth, colour pairing, one piece, or the occasion) instead of blaming the whole look.
 */
export default function DislikeReasonPicker({
  garments,
  current,
  onPick,
  onSkip,
  compact = false,
}: {
  garments: PickerGarment[];
  current?: string | null;
  onPick: (reason: DislikeReason, garmentIds?: number[]) => void;
  onSkip?: () => void;
  compact?: boolean;
}) {
  const [pickingItem, setPickingItem] = useState(current === "item");
  const [chosen, setChosen] = useState<number[]>([]);

  const toggle = (id: number) =>
    setChosen((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));

  return (
    <div className={`rounded-2xl border border-sand bg-linen ${compact ? "p-2.5" : "p-3.5"} space-y-2.5`}>
      <div className="flex items-center justify-between gap-2">
        <p className="text-[11px] text-charcoal">哪里不对？选一个，推荐会学得更准</p>
        {onSkip && (
          <button type="button" onClick={onSkip} className="text-[11px] text-warmgray hover:text-charcoal">
            跳过
          </button>
        )}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {DISLIKE_REASONS.map((r) => {
          const active = r.value === "item" ? pickingItem || current === "item" : current === r.value;
          return (
            <button
              key={r.value}
              type="button"
              title={r.hint}
              onClick={() => {
                if (r.value === "item") {
                  setPickingItem(true);
                  return;
                }
                setPickingItem(false);
                onPick(r.value);
              }}
              className={`px-2.5 py-1 rounded-full border text-[11px] transition ${
                active ? "bg-charcoal text-linen border-charcoal" : "bg-white border-sand hover:bg-stone"
              }`}
            >
              {r.label}
            </button>
          );
        })}
      </div>
      {pickingItem && (
        <div className="space-y-2">
          <p className="text-[11px] text-warmgray">点选不喜欢的那件（可多选）</p>
          <div className="flex flex-wrap gap-2">
            {garments.map((g) => (
              <button
                key={g.id}
                type="button"
                onClick={() => toggle(g.id)}
                title={g.name}
                className={`w-12 h-14 rounded-xl bg-white border-2 p-1 flex items-center justify-center transition ${
                  chosen.includes(g.id) ? "border-red-500" : "border-sand hover:border-mocha"
                }`}
              >
                {g.image_url ? (
                  <img src={thumb(g.image_url, 200)} alt={g.name} className="max-h-full max-w-full object-contain" />
                ) : (
                  <span className="text-[9px] leading-tight">{g.name}</span>
                )}
              </button>
            ))}
          </div>
          <button
            type="button"
            disabled={!chosen.length}
            onClick={() => onPick("item", chosen)}
            className="px-3 py-1 rounded-full bg-charcoal text-linen text-[11px] disabled:opacity-40"
          >
            确定
          </button>
        </div>
      )}
    </div>
  );
}
