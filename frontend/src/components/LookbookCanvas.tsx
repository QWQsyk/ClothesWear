"use client";

import { thumb } from "@/lib/images";
import React, { useState, useRef, useEffect } from "react";
import {
  Sparkles,
  ZoomIn,
  ZoomOut,
  RotateCcw,
  RotateCw,
  Layers,
  Save,
  RefreshCw,
  UserCheck,
  LayoutGrid,
} from "lucide-react";
import { CanvasItem, Outfit } from "@/types";

export interface TryOnInfo {
  outfitId: number;
  elapsed: number;
  warnings: string[];
  message: string;
  error: string;
}

interface LookbookCanvasProps {
  outfit: Outfit;
  onSaveLayout: (outfitId: number, layout: CanvasItem[]) => Promise<void>;
  onGenerateTryOn: (outfitId: number, force?: boolean) => Promise<void>;
  tryOnLoading: boolean;
  tryOnReady?: boolean;
  tryOnInfo?: TryOnInfo | null;
}

export default function LookbookCanvas({
  outfit,
  onSaveLayout,
  onGenerateTryOn,
  tryOnLoading,
  tryOnReady = false,
  tryOnInfo = null,
}: LookbookCanvasProps) {
  const isRealTryOn = (outfit.tryon_image_path || "").includes("/tryons/vto_");
  const busyText = tryOnReady
    ? `AI 模特试穿中… ${Math.round(tryOnInfo?.elapsed || 0)} 秒`
    : "正在排版画报...";
  const [viewMode, setViewMode] = useState<"collage" | "tryon">("collage");
  const [items, setItems] = useState<CanvasItem[]>(outfit.canvas_layout || []);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [draggingId, setDraggingId] = useState<number | null>(null);
  const [dragOffset, setDragOffset] = useState<{ dx: number; dy: number }>({
    dx: 0,
    dy: 0,
  });
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);

  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setItems(outfit.canvas_layout || []);
    setDirty(false);
    setSelectedId(null);
  }, [outfit.id, outfit.canvas_layout]);

  const handleMouseDown = (
    e: React.MouseEvent,
    item: CanvasItem
  ) => {
    e.stopPropagation();
    setSelectedId(item.garment_id);
    setDraggingId(item.garment_id);
    const rect = containerRef.current?.getBoundingClientRect();
    if (!rect) return;
    const scaleX = 600 / rect.width;
    const scaleY = 720 / rect.height;
    const mouseX = (e.clientX - rect.left) * scaleX;
    const mouseY = (e.clientY - rect.top) * scaleY;
    setDragOffset({ dx: mouseX - item.x, dy: mouseY - item.y });
  };

  const handleMouseMove = (e: React.MouseEvent) => {
    if (draggingId === null) return;
    const rect = containerRef.current?.getBoundingClientRect();
    if (!rect) return;
    const scaleX = 600 / rect.width;
    const scaleY = 720 / rect.height;
    const mouseX = (e.clientX - rect.left) * scaleX;
    const mouseY = (e.clientY - rect.top) * scaleY;

    const newX = Math.max(-20, Math.min(460, Math.round(mouseX - dragOffset.dx)));
    const newY = Math.max(-10, Math.min(580, Math.round(mouseY - dragOffset.dy)));

    setItems((prev) =>
      prev.map((it) =>
        it.garment_id === draggingId ? { ...it, x: newX, y: newY } : it
      )
    );
    setDirty(true);
  };

  const handleMouseUp = () => {
    setDraggingId(null);
  };

  const adjustSelectedItem = (
    deltaScale = 0,
    deltaRot = 0,
    bringFront = false
  ) => {
    if (selectedId === null) return;
    const maxZ = Math.max(1, ...items.map((i) => i.z_index || 1));
    setItems((prev) =>
      prev.map((it) => {
        if (it.garment_id !== selectedId) return it;
        return {
          ...it,
          scale: Math.max(0.45, Math.min(1.65, Number((it.scale + deltaScale).toFixed(2)))),
          rotation: it.rotation + deltaRot,
          z_index: bringFront ? maxZ + 1 : it.z_index,
        };
      })
    );
    setDirty(true);
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      await onSaveLayout(outfit.id, items);
      setDirty(false);
    } finally {
      setSaving(false);
    }
  };

  const sortedItems = [...items].sort(
    (a, b) => (a.z_index || 1) - (b.z_index || 1)
  );

  return (
    <div className="flex flex-col">
      {/* Mode Switcher Bar */}
      <div className="flex items-center justify-between mb-3">
        <div className="inline-flex rounded-full bg-stone p-1 border border-sand">
          <button
            onClick={() => setViewMode("collage")}
            className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-medium transition-all ${
              viewMode === "collage"
                ? "bg-charcoal text-linen shadow-sm"
                : "text-warmgray hover:text-charcoal"
            }`}
          >
            <LayoutGrid className="w-3.5 h-3.5" />
            Lookbook 杂志拼贴画布
          </button>
          <button
            onClick={() => setViewMode("tryon")}
            className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-medium transition-all ${
              viewMode === "tryon"
                ? "bg-charcoal text-linen shadow-sm"
                : "text-warmgray hover:text-charcoal"
            }`}
          >
            <UserCheck className="w-3.5 h-3.5" />
            {tryOnReady ? "AI 模特试穿" : "同框比例画报"}
          </button>
        </div>

        {viewMode === "collage" && dirty && (
          <button
            onClick={handleSave}
            disabled={saving}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-terracotta text-white text-xs font-medium hover:opacity-95 transition"
          >
            <Save className="w-3.5 h-3.5" />
            {saving ? "保存中..." : "保存画布排版"}
          </button>
        )}
      </div>

      {viewMode === "collage" ? (
        <div
          ref={containerRef}
          onMouseMove={handleMouseMove}
          onMouseUp={handleMouseUp}
          onMouseLeave={handleMouseUp}
          onClick={() => setSelectedId(null)}
          className="relative w-full aspect-[5/6] bg-[#F7F4EE] border border-sand rounded-2xl overflow-hidden select-none shadow-inner"
        >
          {/* Subtle Editorial Magazine Frame */}
          <div className="absolute inset-3 border border-[#E6E1D6] pointer-events-none z-0" />

          {/* Editorial Header Watermark */}
          <div className="absolute top-6 left-7 right-7 flex items-start justify-between pointer-events-none z-10">
            <div>
              <p className="text-[10px] tracking-[0.25em] uppercase text-warmgray">
                ATELIER LOOKBOOK · ARCHIVE
              </p>
              <h4 className="font-serif text-sm text-charcoal mt-0.5 line-clamp-1">
                {outfit.title}
              </h4>
            </div>
            <div className="text-right">
              <span className="inline-block px-2.5 py-0.5 rounded-full bg-white/80 border border-sand text-[11px] font-serif text-mocha">
                SCORE · {outfit.aesthetic_score}
              </span>
            </div>
          </div>

          {/* Draggable Garment Cutouts */}
          {sortedItems.map((item) => {
            const isSelected = selectedId === item.garment_id;
            const leftPct = (item.x / 600) * 100;
            const topPct = (item.y / 720) * 100;
            const widthPct = 36 * (item.scale || 1);

            return (
              <div
                key={item.garment_id}
                onMouseDown={(e) => handleMouseDown(e, item)}
                onClick={(e) => {
                  e.stopPropagation();
                  setSelectedId(item.garment_id);
                }}
                style={{
                  left: `${leftPct}%`,
                  top: `${topPct}%`,
                  width: `${widthPct}%`,
                  zIndex: item.z_index || 2,
                  transform: `rotate(${item.rotation || 0}deg)`,
                }}
                className={`absolute cursor-grab active:cursor-grabbing transition-shadow group ${
                  isSelected
                    ? "ring-2 ring-terracotta/80 rounded-xl bg-white/25"
                    : "hover:ring-1 hover:ring-mocha/30 rounded-xl"
                }`}
              >
                <img
                  src={thumb(item.image_url, 800)}
                  alt={item.name}
                  draggable={false}
                  className="w-full h-auto object-contain drop-shadow-[0_10px_18px_rgba(28,27,25,0.12)] pointer-events-none"
                />
                <div className="opacity-0 group-hover:opacity-100 transition-opacity absolute -bottom-5 left-1/2 -translate-x-1/2 whitespace-nowrap px-2 py-0.5 rounded bg-charcoal/85 text-linen text-[10px]">
                  {item.name}
                </div>
              </div>
            );
          })}

          {/* Bottom Color Harmony Swatches & Hint */}
          <div className="absolute bottom-5 left-7 right-7 flex items-center justify-between pointer-events-none z-10">
            <div className="flex items-center gap-2">
              {(outfit.color_palette || []).map((sw, i) => (
                <div
                  key={i}
                  className="flex items-center gap-1 bg-white/85 backdrop-blur-sm px-2 py-1 rounded-full border border-sand shadow-sm"
                >
                  <span
                    className="w-3 h-3 rounded-full border border-black/10"
                    style={{ backgroundColor: sw.hex }}
                  />
                  <span className="text-[10px] text-charcoal">{sw.name}</span>
                </div>
              ))}
            </div>
            <span className="text-[10px] text-warmgray bg-white/70 px-2.5 py-1 rounded-full">
              可拖拽单品自由微调排版
            </span>
          </div>

          {/* Floating Control Bar when an item is selected */}
          {selectedId !== null && (
            <div
              onClick={(e) => e.stopPropagation()}
              className="absolute top-16 left-1/2 -translate-x-1/2 z-30 flex items-center gap-1 bg-charcoal text-linen px-3 py-1.5 rounded-full shadow-lg text-xs"
            >
              <button
                onClick={() => adjustSelectedItem(0.08, 0, false)}
                className="p-1 hover:text-terracotta transition"
                title="放大"
              >
                <ZoomIn className="w-3.5 h-3.5" />
              </button>
              <button
                onClick={() => adjustSelectedItem(-0.08, 0, false)}
                className="p-1 hover:text-terracotta transition"
                title="缩小"
              >
                <ZoomOut className="w-3.5 h-3.5" />
              </button>
              <button
                onClick={() => adjustSelectedItem(0, -4, false)}
                className="p-1 hover:text-terracotta transition"
                title="左旋"
              >
                <RotateCcw className="w-3.5 h-3.5" />
              </button>
              <button
                onClick={() => adjustSelectedItem(0, 4, false)}
                className="p-1 hover:text-terracotta transition"
                title="右旋"
              >
                <RotateCw className="w-3.5 h-3.5" />
              </button>
              <button
                onClick={() => adjustSelectedItem(0, 0, true)}
                className="p-1 hover:text-terracotta transition"
                title="置于顶层"
              >
                <Layers className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
        </div>
      ) : (
        <div className="relative w-full aspect-[5/6] bg-[#F7F4EE] border border-sand rounded-2xl overflow-hidden flex flex-col items-center justify-center p-6">
          {outfit.tryon_image_path ? (
            <div className="relative w-full h-full flex flex-col items-center">
              <img
                src={thumb(outfit.tryon_image_path, 1200)}
                alt={isRealTryOn ? "AI 模特试穿效果" : "全身照与单品同框画报"}
                className={`w-full h-full object-contain rounded-xl ${tryOnLoading ? "opacity-40" : ""}`}
              />
              <span className="absolute top-3 left-3 text-[10px] px-2 py-0.5 rounded-full bg-white/85 border border-sand text-warmgray">
                {isRealTryOn ? "AI 生成效果，细节可能与实物有出入" : "同框比例画报"}
              </span>
              {tryOnLoading && (
                <div className="absolute inset-0 flex items-center justify-center">
                  <span className="px-4 py-2 rounded-full bg-white/90 border border-sand text-xs text-charcoal flex items-center gap-2">
                    <RefreshCw className="w-3.5 h-3.5 animate-spin" /> {busyText}
                  </span>
                </div>
              )}
              <button
                onClick={() => onGenerateTryOn(outfit.id, isRealTryOn)}
                disabled={tryOnLoading}
                className="absolute bottom-3 right-3 flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-charcoal/90 text-linen text-xs hover:bg-charcoal transition shadow-md"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${tryOnLoading ? "animate-spin" : ""}`}
                />
                {tryOnLoading
                  ? "生成中..."
                  : tryOnReady
                  ? isRealTryOn ? "重新试穿" : "AI 模特试穿"
                  : "重新生成画报"}
              </button>
            </div>
          ) : (
            <div className="text-center max-w-xs space-y-4">
              <div className="w-14 h-14 rounded-full bg-stone border border-sand flex items-center justify-center mx-auto">
                <Sparkles className="w-6 h-6 text-terracotta" />
              </div>
              <div>
                <h4 className="font-serif text-base text-charcoal">
                  {tryOnReady ? "AI 模特试穿" : "生成同框比例画报"}
                </h4>
                <p className="text-xs text-warmgray mt-1.5 leading-relaxed">
                  {tryOnReady
                    ? "把这套单品穿到你设置的试穿模特身上，生成一张全身效果照。大约需要 15–60 秒，会自动检查单品是否齐全、颜色是否走样。"
                    : "还没有配置 AI 试穿：现在会把全身照和单品抠图并排排成画报。到「个人审美档案」里填写图像模型 Key 并设置模特后，就能生成真人上身效果。"}
                </p>
              </div>
              <button
                onClick={() => onGenerateTryOn(outfit.id)}
                disabled={tryOnLoading}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-charcoal text-linen text-xs font-medium hover:bg-mocha transition shadow-sm"
              >
                <Sparkles
                  className={`w-4 h-4 ${tryOnLoading ? "animate-spin" : ""}`}
                />
                {tryOnLoading ? busyText : tryOnReady ? "生成试穿效果" : "生成同框画报"}
              </button>
            </div>
          )}
          {tryOnInfo && !tryOnLoading && (tryOnInfo.error || tryOnInfo.warnings.length > 0 || tryOnInfo.message) && (
            <div className="absolute bottom-14 left-3 right-3 p-3 rounded-xl bg-white/95 border border-sand text-[11px] leading-relaxed shadow-sm">
              {tryOnInfo.error ? (
                <p className="text-terracotta">{tryOnInfo.error}</p>
              ) : tryOnInfo.warnings.length > 0 ? (
                <>
                  <p className="text-charcoal font-medium">自动检查发现可能的偏差（已自动重试过一次）：</p>
                  <ul className="list-disc pl-4 text-warmgray">
                    {tryOnInfo.warnings.map((w) => <li key={w}>{w}</li>)}
                  </ul>
                </>
              ) : (
                <p className="text-warmgray">{tryOnInfo.message}</p>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
