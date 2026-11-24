"use client";

import React, { useState, useRef } from "react";
import {
  X,
  Upload,
  Sparkles,
  Check,
  Image as ImageIcon,
  Scissors,
  Loader2,
  Layers,
  MousePointerClick,
  Undo2,
  RefreshCw,
  Plus,
} from "lucide-react";
import { CATEGORY_META, GarmentCategory } from "@/types";

interface UploadGarmentModalProps {
  isOpen: boolean;
  onClose: () => void;
  onCreated: () => void;
}

interface SegmentedItemForm {
  part_key: string;
  part_label: string;
  selectedForSave: boolean;
  name: string;
  category: GarmentCategory;
  sub_category: string;
  original_image_path: string;
  cutout_image_path: string;
  prefer_original: boolean;
  primary_color: string;
  primary_color_hex: string;
  secondary_color: string;
  color_temp: string;
  material: string;
  fit_type: string;
  seasons: string[];
  temp_min: number;
  temp_max: number;
  styleTagsInput: string;
  ai_description: string;
  ai_source: string;
}

const FIT_TYPES = ["修身", "合身", "宽松", "短款", "高腰"];
const SEASONS_LIST = ["春", "夏", "秋", "冬"];
const COLOR_TEMPS = ["暖调", "冷调", "中性"];

interface PickPoint {
  x: number;
  y: number;
  label: 0 | 1;
}

function toForm(it: any, data: any, defaultChecked = true): SegmentedItemForm {
  return {
    part_key: it.part_key || "main",
    part_label: it.part_label || "识别单品",
    selectedForSave: defaultChecked,
    name: it.name || "未命名单品",
    category: (it.category as GarmentCategory) || "tops",
    sub_category: it.sub_category || "",
    original_image_path: it.original_image_path || data.original_image_path,
    cutout_image_path: it.cutout_image_path || data.cutout_image_path,
    prefer_original: false,
    primary_color: it.primary_color || "燕麦米白",
    primary_color_hex: it.primary_color_hex || "#EAE5DC",
    secondary_color: it.secondary_color || "",
    color_temp: it.color_temp || "中性",
    material: it.material || "精选混纺",
    fit_type: it.fit_type || "合身",
    seasons: it.seasons || ["春", "秋"],
    temp_min: it.temp_min ?? 12,
    temp_max: it.temp_max ?? 24,
    styleTagsInput: (it.style_tags || ["极简智性", "日常百搭"]).join(", "),
    ai_description: it.ai_description || "",
    ai_source: it.ai_source || "SegFormer-B2 服饰语义分割神经网络",
  };
}

export default function UploadGarmentModal({
  isOpen,
  onClose,
  onCreated,
}: UploadGarmentModalProps) {
  const [analyzing, setAnalyzing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [step, setStep] = useState<"upload" | "review">("upload");
  const [error, setError] = useState("");

  const [items, setItems] = useState<SegmentedItemForm[]>([]);
  const [duplicateNotice, setDuplicateNotice] = useState("");
  const [progress, setProgress] = useState<{ done: number; total: number; name: string } | null>(null);
  const [activeIdx, setActiveIdx] = useState(0);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Point-click segmentation (MobileSAM)
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pickPoints, setPickPoints] = useState<PickPoint[]>([]);
  const [pickMode, setPickMode] = useState<0 | 1>(1);
  const [maskPng, setMaskPng] = useState("");
  const [variant, setVariant] = useState(0);
  const [numVariants, setNumVariants] = useState(1);
  const [previewing, setPreviewing] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [pickSource, setPickSource] = useState("");
  const pickImgRef = useRef<HTMLImageElement | null>(null);

  if (!isOpen) return null;

  const analyzeOne = async (file: File, fileIdx: number, multi: boolean) => {
    const formData = new FormData();
    formData.append("file", file);
    const resp = await fetch("/api/wardrobe/analyze", {
      method: "POST",
      body: formData,
    });
    if (!resp.ok) {
      throw new Error(`「${file.name}」解析失败`);
    }
    const data = await resp.json();
    const rawList: any[] = data.segmented_items?.length
      ? data.segmented_items
      : [data];
    const hasPureOuter = rawList.some((it) => it.part_key === "outerwear_pure");
    const mapped = rawList.map((it) => {
      // if pure outerwear exists, uncheck the combined upper so it isn't saved twice
      const form = toForm(it, data, !(hasPureOuter && it.part_key === "upper"));
      if (multi) {
        form.part_key = `${fileIdx}-${form.part_key}`;
        form.part_label = `图${fileIdx + 1} · ${form.part_label}`;
      }
      return form;
    });
    const dup: string = data.duplicate_notice?.message
      ? (multi ? `图${fileIdx + 1}：` : "") + data.duplicate_notice.message
      : "";
    return { mapped, dup };
  };

  const handleFiles = async (files: File[]) => {
    const images = files.filter((f) => f.type.startsWith("image/")).slice(0, 20);
    if (!images.length) return;
    setError("");
    setAnalyzing(true);
    const multi = images.length > 1;
    const all: SegmentedItemForm[] = [];
    const dups: string[] = [];
    const failed: string[] = [];
    try {
      for (let i = 0; i < images.length; i++) {
        setProgress({ done: i, total: images.length, name: images[i].name });
        try {
          const { mapped, dup } = await analyzeOne(images[i], i, multi);
          all.push(...mapped);
          if (dup) dups.push(dup);
        } catch (err: any) {
          failed.push(err.message || images[i].name);
        }
      }
      if (failed.length) setError(failed.join("；") + "，其余照片已正常识别。");
      if (all.length) {
        setItems(all);
        setDuplicateNotice(dups.join("\n"));
        setActiveIdx(0);
        setStep("review");
      }
    } finally {
      setAnalyzing(false);
      setProgress(null);
    }
  };

  const activeItem = items[activeIdx] || null;

  const updateActiveItem = (patch: Partial<SegmentedItemForm>) => {
    setItems((prev) =>
      prev.map((it, idx) => (idx === activeIdx ? { ...it, ...patch } : it))
    );
  };

  // point-click works on the photo the current item came from (batch uploads have
  // several); it is pinned when the picker opens so switching items can't move it
  const sourceImage =
    pickSource || items[activeIdx]?.original_image_path || items[0]?.original_image_path || "";

  const resetPicker = () => {
    setPickPoints([]);
    setMaskPng("");
    setVariant(0);
    setNumVariants(1);
  };

  const runPreview = async (pts: PickPoint[], v: number) => {
    if (!pts.some((p) => p.label === 1)) {
      setMaskPng("");
      return;
    }
    setPreviewing(true);
    try {
      const resp = await fetch("/api/wardrobe/segment/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ original_image_path: sourceImage, points: pts, variant: v }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "预览失败");
      setMaskPng(data.mask_png);
      setNumVariants(data.num_variants || 1);
    } catch (err: any) {
      setError(err.message || "点选预览失败");
    } finally {
      setPreviewing(false);
    }
  };

  const addPickPoint = (e: React.MouseEvent<HTMLImageElement>, label: 0 | 1) => {
    e.preventDefault();
    const rect = pickImgRef.current?.getBoundingClientRect();
    if (!rect) return;
    const x = (e.clientX - rect.left) / rect.width;
    const y = (e.clientY - rect.top) / rect.height;
    if (x < 0 || x > 1 || y < 0 || y > 1) return;
    const pts = [...pickPoints, { x, y, label }];
    setPickPoints(pts);
    setVariant(0);
    runPreview(pts, 0);
  };

  const undoPickPoint = () => {
    const pts = pickPoints.slice(0, -1);
    setPickPoints(pts);
    setVariant(0);
    runPreview(pts, 0);
  };

  const cycleVariant = () => {
    const v = (variant + 1) % Math.max(1, numVariants);
    setVariant(v);
    runPreview(pickPoints, v);
  };

  const extractPicked = async () => {
    setExtracting(true);
    setError("");
    try {
      const resp = await fetch("/api/wardrobe/segment/extract", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ original_image_path: sourceImage, points: pickPoints, variant }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "提取失败");
      const newItem = toForm(data, { original_image_path: sourceImage });
      setItems((prev) => [...prev, newItem]);
      setActiveIdx(items.length);
      resetPicker();
      setPickerOpen(false);
      setPickSource("");
    } catch (err: any) {
      setError(err.message || "提取单品失败");
    } finally {
      setExtracting(false);
    }
  };

  const toggleItemChecked = (idx: number, e: React.MouseEvent) => {
    e.stopPropagation();
    setItems((prev) =>
      prev.map((it, i) =>
        i === idx ? { ...it, selectedForSave: !it.selectedForSave } : it
      )
    );
  };

  const toggleSeason = (s: string) => {
    if (!activeItem) return;
    const next = activeItem.seasons.includes(s)
      ? activeItem.seasons.filter((x) => x !== s)
      : [...activeItem.seasons, s];
    updateActiveItem({ seasons: next });
  };

  const selectedItemsToSave = items.filter((it) => it.selectedForSave);

  const handleConfirmSave = async () => {
    const targets =
      selectedItemsToSave.length > 0
        ? selectedItemsToSave
        : activeItem
        ? [activeItem]
        : [];
    if (targets.length === 0) return;

    setSaving(true);
    setError("");
    try {
      for (const item of targets) {
        const tags = item.styleTagsInput
          .split(/[,，、]/)
          .map((s) => s.trim())
          .filter(Boolean);

        const resp = await fetch("/api/wardrobe", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: item.name,
            category: item.category,
            sub_category: item.sub_category,
            original_image_path: item.original_image_path,
            cutout_image_path: item.cutout_image_path,
            prefer_original: item.prefer_original,
            primary_color: item.primary_color,
            primary_color_hex: item.primary_color_hex,
            secondary_color: item.secondary_color,
            color_temp: item.color_temp,
            material: item.material,
            fit_type: item.fit_type,
            seasons: item.seasons,
            temp_min: Number(item.temp_min),
            temp_max: Number(item.temp_max),
            style_tags: tags,
            occasions: ["日常通勤", "周末休闲"],
            ai_description: item.ai_description,
            is_favorite: false,
          }),
        });
        if (!resp.ok) throw new Error(`保存 ${item.name} 失败`);
      }
      onCreated();
      setStep("upload");
      onClose();
    } catch (err: any) {
      setError(err.message || "保存失败");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-charcoal/50 backdrop-blur-sm p-4">
      <div className="bg-linen border border-sand rounded-3xl max-w-4xl w-full max-h-[92vh] overflow-y-auto shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between px-7 py-5 border-b border-sand">
          <div>
            <p className="text-[10px] tracking-[0.22em] uppercase text-warmgray">
              NEURAL CLOTHING PARSING & ARCHIVING
            </p>
            <h3 className="font-serif text-xl text-charcoal mt-0.5">
              上传现实衣物 / 全身穿搭照 · AI 语义分割与多单品自动拆分
            </h3>
          </div>
          <button
            onClick={onClose}
            className="p-2 rounded-full hover:bg-stone text-warmgray hover:text-charcoal transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-7">
          {error && (
            <div className="mb-4 px-4 py-3 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700">
              {error}
            </div>
          )}

          {step === "upload" ? (
            <div
              onClick={() => !analyzing && fileInputRef.current?.click()}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                if (!analyzing && e.dataTransfer.files?.length) {
                  handleFiles(Array.from(e.dataTransfer.files));
                }
              }}
              className="border-2 border-dashed border-sand hover:border-terracotta/70 bg-stone/60 rounded-2xl p-12 text-center cursor-pointer transition flex flex-col items-center justify-center min-h-[300px]"
            >
              <input
                ref={fileInputRef}
                type="file"
                accept="image/*"
                multiple
                className="hidden"
                onChange={(e) => {
                  if (e.target.files?.length) {
                    handleFiles(Array.from(e.target.files));
                  }
                  e.target.value = "";
                }}
              />

              {analyzing ? (
                <div className="space-y-4 flex flex-col items-center">
                  <Loader2 className="w-10 h-10 text-terracotta animate-spin" />
                  <div>
                    <p className="font-serif text-base text-charcoal">
                      {progress && progress.total > 1
                        ? `正在识别第 ${progress.done + 1}/${progress.total} 张：${progress.name}`
                        : "正在分割照片里的单品..."}
                    </p>
                    <p className="text-xs text-warmgray mt-1">
                      自动剔除街景与人脸手部 · 拆分上衣/外套/裤装/鞋包 · 逐件提取真实色值
                    </p>
                  </div>
                </div>
              ) : (
                <>
                  <div className="w-16 h-16 rounded-full bg-linen border border-sand flex items-center justify-center mb-4 shadow-sm">
                    <Upload className="w-7 h-7 text-mocha" />
                  </div>
                  <p className="font-serif text-lg text-charcoal">
                    点击或拖拽上传「单件衣物照」或「真人全身街拍穿搭照」（可一次选多张）
                  </p>
                  <p className="text-xs text-warmgray mt-2 max-w-lg leading-relaxed">
                    内置 18 类人体服饰语义分割神经网络（SegFormer-B2）：无论是单件平铺照，还是站在街头的真人全身穿搭照，系统都能自动剔除背景与人脸皮肤，并将你身上的【外套】、【上衣】、【裤子/裙装】自动拆成独立透明单品！
                  </p>
                  <span className="mt-5 inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-charcoal text-linen text-xs font-medium">
                    <Sparkles className="w-3.5 h-3.5 text-terracotta" />
                    选择本地图片文件 (JPG / PNG / WEBP)
                  </span>
                </>
              )}
            </div>
          ) : (
            activeItem && (
              <div className="space-y-6">
                {duplicateNotice && (
                  <div className="px-4 py-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 whitespace-pre-line">
                    {duplicateNotice}
                  </div>
                )}
                {/* Multi-Garment Split Selector Bar (when >1 items detected in photo) */}
                {items.length > 1 && (
                  <div className="p-4 rounded-2xl bg-stone/80 border border-sand space-y-3">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <Layers className="w-4 h-4 text-terracotta" />
                        <span className="font-serif text-sm text-charcoal">
                          AI 从该穿搭照中自动识别并拆分出 {items.length} 个服饰图层
                        </span>
                      </div>
                      <span className="text-xs text-warmgray">
                        点击卡片可切换编辑，勾选右上角框即可一键批量入库
                      </span>
                    </div>

                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                      {items.map((it, idx) => {
                        const isCurrent = idx === activeIdx;
                        return (
                          <div
                            key={it.part_key}
                            onClick={() => setActiveIdx(idx)}
                            className={`relative flex items-center gap-3 p-2.5 rounded-2xl border cursor-pointer transition ${
                              isCurrent
                                ? "bg-white border-charcoal ring-1 ring-charcoal shadow-sm"
                                : "bg-linen/80 border-sand hover:border-mocha/50"
                            }`}
                          >
                            <div className="w-12 h-14 rounded-xl bg-[#F4F1EA] border border-sand flex items-center justify-center p-1 shrink-0">
                              <img
                                src={it.cutout_image_path}
                                alt={it.name}
                                className="max-h-full max-w-full object-contain"
                              />
                            </div>
                            <div className="min-w-0 flex-1 pr-5">
                              <span className="inline-block px-2 py-0.5 rounded bg-stone text-[10px] text-mocha font-medium">
                                {it.part_label}
                              </span>
                              <p className="text-xs font-medium text-charcoal truncate mt-1">
                                {it.name}
                              </p>
                              <div className="flex items-center gap-1.5 mt-0.5">
                                <span
                                  className="w-2.5 h-2.5 rounded-full border border-black/15"
                                  style={{
                                    backgroundColor: it.primary_color_hex,
                                  }}
                                />
                                <span className="text-[10px] text-warmgray">
                                  {it.primary_color}
                                </span>
                              </div>
                            </div>

                            {/* Checkbox to include in batch save */}
                            <button
                              type="button"
                              onClick={(e) => toggleItemChecked(idx, e)}
                              className={`absolute top-2.5 right-2.5 w-5 h-5 rounded-full flex items-center justify-center border transition ${
                                it.selectedForSave
                                  ? "bg-terracotta text-white border-terracotta"
                                  : "bg-white text-transparent border-sand"
                              }`}
                              title="勾选入库"
                            >
                              <Check className="w-3 h-3" />
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* Point-click segmentation panel */}
                {!pickerOpen ? (
                  <button
                    type="button"
                    onClick={() => {
                      resetPicker();
                      setPickSource(items[activeIdx]?.original_image_path || items[0]?.original_image_path || "");
                      setPickerOpen(true);
                    }}
                    className="w-full flex items-center justify-center gap-2 py-2.5 rounded-xl border border-dashed border-sand hover:border-terracotta/70 bg-white text-xs text-mocha transition"
                  >
                    <MousePointerClick className="w-4 h-4 text-terracotta" />
                    识别得不对？在原图上点选补拆单品（外套和内搭分不开、包没拆出来时用）
                  </button>
                ) : (
                  <div className="p-4 rounded-2xl bg-stone/80 border border-sand space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="text-xs text-charcoal leading-relaxed">
                        <span className="font-serif text-sm">点选分割</span>
                        <span className="text-warmgray ml-2">
                          左键点要的衣物，右键（或切到「排除」）点不要的部分；叠穿时在内搭上点一下「排除」即可分开
                        </span>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <div className="inline-flex rounded-full bg-white p-0.5 border border-sand">
                          <button
                            type="button"
                            onClick={() => setPickMode(1)}
                            className={`px-3 py-1 rounded-full text-[11px] ${pickMode === 1 ? "bg-emerald-600 text-white" : "text-warmgray"}`}
                          >
                            选中
                          </button>
                          <button
                            type="button"
                            onClick={() => setPickMode(0)}
                            className={`px-3 py-1 rounded-full text-[11px] ${pickMode === 0 ? "bg-red-500 text-white" : "text-warmgray"}`}
                          >
                            排除
                          </button>
                        </div>
                        <button
                          type="button"
                          onClick={undoPickPoint}
                          disabled={!pickPoints.length}
                          className="p-1.5 rounded-full bg-white border border-sand text-warmgray hover:text-charcoal disabled:opacity-40"
                          title="撤销上一个点"
                        >
                          <Undo2 className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={cycleVariant}
                          disabled={numVariants < 2 || !maskPng}
                          className="flex items-center gap-1 px-2.5 py-1.5 rounded-full bg-white border border-sand text-[11px] text-warmgray hover:text-charcoal disabled:opacity-40"
                          title="在不同大小的选区之间切换"
                        >
                          <RefreshCw className="w-3 h-3" />
                          换个范围{numVariants > 1 ? ` ${variant + 1}/${numVariants}` : ""}
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            resetPicker();
                            setPickerOpen(false);
                          }}
                          className="p-1.5 rounded-full bg-white border border-sand text-warmgray hover:text-charcoal"
                          title="关闭"
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>

                    <div className="flex justify-center">
                      <div className="relative inline-block select-none">
                        <img
                          ref={pickImgRef}
                          src={sourceImage}
                          alt="原图"
                          draggable={false}
                          onClick={(e) => addPickPoint(e, pickMode)}
                          onContextMenu={(e) => addPickPoint(e, 0)}
                          className="block max-h-[52vh] w-auto rounded-xl cursor-crosshair"
                        />
                        {maskPng && (
                          <img
                            src={maskPng}
                            alt=""
                            className="absolute inset-0 w-full h-full pointer-events-none rounded-xl"
                          />
                        )}
                        {pickPoints.map((p, i) => (
                          <span
                            key={i}
                            className={`absolute w-3 h-3 -ml-1.5 -mt-1.5 rounded-full border-2 border-white shadow pointer-events-none ${p.label ? "bg-emerald-500" : "bg-red-500"}`}
                            style={{ left: `${p.x * 100}%`, top: `${p.y * 100}%` }}
                          />
                        ))}
                        {previewing && (
                          <Loader2 className="absolute top-2 right-2 w-4 h-4 text-terracotta animate-spin" />
                        )}
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={extractPicked}
                      disabled={extracting || !maskPng}
                      className="w-full flex items-center justify-center gap-1.5 py-2.5 rounded-xl bg-charcoal text-linen text-xs font-medium disabled:opacity-40"
                    >
                      {extracting ? (
                        <>
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          正在抠图、补全遮挡并识别属性...
                        </>
                      ) : (
                        <>
                          <Plus className="w-3.5 h-3.5" />
                          添加为新单品
                        </>
                      )}
                    </button>
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-12 gap-7">
                  {/* Left Column: Cutout vs Original Preview */}
                  <div className="md:col-span-5 flex flex-col">
                    <div className="relative aspect-[3/4] w-full rounded-2xl bg-[#F4F1EA] border border-sand flex items-center justify-center p-4 overflow-hidden">
                      <img
                        src={
                          activeItem.prefer_original
                            ? activeItem.original_image_path
                            : activeItem.cutout_image_path
                        }
                        alt={activeItem.name}
                        className="max-h-full max-w-full object-contain drop-shadow-md"
                      />
                      <span className="absolute top-3 left-3 px-2.5 py-1 rounded-full bg-white/90 backdrop-blur-sm border border-sand text-[10px] text-mocha">
                        {activeItem.prefer_original
                          ? "原始拍照图"
                          : `透明抠图 · ${activeItem.part_label}`}
                      </span>
                    </div>

                    {/* Cutout / Original Switcher */}
                    <div className="grid grid-cols-2 gap-2 mt-3">
                      <button
                        type="button"
                        onClick={() =>
                          updateActiveItem({ prefer_original: false })
                        }
                        className={`flex items-center justify-center gap-1.5 py-2 rounded-xl text-xs border transition ${
                          !activeItem.prefer_original
                            ? "bg-charcoal text-linen border-charcoal"
                            : "bg-white text-warmgray border-sand hover:text-charcoal"
                        }`}
                      >
                        <Scissors className="w-3.5 h-3.5" />
                        使用透明抠图
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          updateActiveItem({ prefer_original: true })
                        }
                        className={`flex items-center justify-center gap-1.5 py-2 rounded-xl text-xs border transition ${
                          activeItem.prefer_original
                            ? "bg-charcoal text-linen border-charcoal"
                            : "bg-white text-warmgray border-sand hover:text-charcoal"
                        }`}
                      >
                        <ImageIcon className="w-3.5 h-3.5" />
                        保留原始照片
                      </button>
                    </div>

                    <button
                      type="button"
                      onClick={() => {
                        resetPicker();
                        setPickerOpen(false);
                        setStep("upload");
                      }}
                      className="mt-3 text-xs text-warmgray hover:text-charcoal underline text-center"
                    >
                      重新选择另一张照片
                    </button>
                  </div>

                  {/* Right Column: Editable AI Tags for Active Split Item */}
                  <div className="md:col-span-7 space-y-4">
                    <div className="flex items-center justify-between">
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-stone border border-sand text-[11px] text-mocha">
                        <Sparkles className="w-3 h-3 text-terracotta" />
                        正在编辑：{activeItem.part_label}
                      </span>
                      <span className="text-[11px] text-warmgray">
                        引擎: {activeItem.ai_source}
                      </span>
                    </div>

                    <div>
                      <label className="block text-xs text-warmgray mb-1">
                        单品名称
                      </label>
                      <input
                        value={activeItem.name}
                        onChange={(e) =>
                          updateActiveItem({ name: e.target.value })
                        }
                        className="w-full px-3.5 py-2 rounded-xl bg-white border border-sand text-sm text-charcoal focus:outline-none focus:border-mocha"
                      />
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="block text-xs text-warmgray mb-1">
                          一级品类
                        </label>
                        <select
                          value={activeItem.category}
                          onChange={(e) =>
                            updateActiveItem({
                              category: e.target.value as GarmentCategory,
                            })
                          }
                          className="w-full px-3 py-2 rounded-xl bg-white border border-sand text-sm text-charcoal"
                        >
                          {CATEGORY_META.filter((c) => c.id !== "all").map(
                            (c) => (
                              <option key={c.id} value={c.id}>
                                {c.label} ({c.en})
                              </option>
                            )
                          )}
                        </select>
                      </div>
                      <div>
                        <label className="block text-xs text-warmgray mb-1">
                          二级款式 (如: 衬衫/风衣/阔腿裤)
                        </label>
                        <input
                          value={activeItem.sub_category}
                          onChange={(e) =>
                            updateActiveItem({ sub_category: e.target.value })
                          }
                          className="w-full px-3 py-2 rounded-xl bg-white border border-sand text-sm text-charcoal"
                        />
                      </div>
                    </div>

                    {/* Color & Color Temp */}
                    <div className="grid grid-cols-3 gap-3">
                      <div>
                        <label className="block text-xs text-warmgray mb-1">
                          主色调名称
                        </label>
                        <input
                          value={activeItem.primary_color}
                          onChange={(e) =>
                            updateActiveItem({ primary_color: e.target.value })
                          }
                          className="w-full px-3 py-2 rounded-xl bg-white border border-sand text-sm text-charcoal"
                        />
                      </div>
                      <div>
                        <label className="block text-xs text-warmgray mb-1">
                          掩码提取色值
                        </label>
                        <div className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-white border border-sand">
                          <input
                            type="color"
                            value={activeItem.primary_color_hex}
                            onChange={(e) =>
                              updateActiveItem({
                                primary_color_hex: e.target.value,
                              })
                            }
                            className="w-6 h-6 rounded cursor-pointer border-0"
                          />
                          <span className="text-xs font-mono text-charcoal">
                            {activeItem.primary_color_hex}
                          </span>
                        </div>
                      </div>
                      <div>
                        <label className="block text-xs text-warmgray mb-1">
                          色彩冷暖调
                        </label>
                        <select
                          value={activeItem.color_temp}
                          onChange={(e) =>
                            updateActiveItem({ color_temp: e.target.value })
                          }
                          className="w-full px-3 py-2 rounded-xl bg-white border border-sand text-sm text-charcoal"
                        >
                          {COLOR_TEMPS.map((t) => (
                            <option key={t} value={t}>
                              {t}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    {/* Material & Fit */}
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="block text-xs text-warmgray mb-1">
                          面料材质
                        </label>
                        <input
                          value={activeItem.material}
                          onChange={(e) =>
                            updateActiveItem({ material: e.target.value })
                          }
                          className="w-full px-3 py-2 rounded-xl bg-white border border-sand text-sm text-charcoal"
                        />
                      </div>
                      <div>
                        <label className="block text-xs text-warmgray mb-1">
                          版型廓形
                        </label>
                        <select
                          value={activeItem.fit_type}
                          onChange={(e) =>
                            updateActiveItem({ fit_type: e.target.value })
                          }
                          className="w-full px-3 py-2 rounded-xl bg-white border border-sand text-sm text-charcoal"
                        >
                          {FIT_TYPES.map((f) => (
                            <option key={f} value={f}>
                              {f}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    {/* Seasons & Temperature */}
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="block text-xs text-warmgray mb-1">
                          适用季节
                        </label>
                        <div className="flex gap-1.5">
                          {SEASONS_LIST.map((s) => (
                            <button
                              key={s}
                              type="button"
                              onClick={() => toggleSeason(s)}
                              className={`flex-1 py-1.5 rounded-lg text-xs border transition ${
                                activeItem.seasons.includes(s)
                                  ? "bg-mocha text-linen border-mocha"
                                  : "bg-white text-warmgray border-sand"
                              }`}
                            >
                              {s}
                            </button>
                          ))}
                        </div>
                      </div>
                      <div>
                        <label className="block text-xs text-warmgray mb-1">
                          适宜温度区间 (°C)
                        </label>
                        <div className="flex items-center gap-2">
                          <input
                            type="number"
                            value={activeItem.temp_min}
                            onChange={(e) =>
                              updateActiveItem({
                                temp_min: Number(e.target.value),
                              })
                            }
                            className="w-full px-2.5 py-1.5 rounded-xl bg-white border border-sand text-sm text-center"
                          />
                          <span className="text-warmgray text-xs">~</span>
                          <input
                            type="number"
                            value={activeItem.temp_max}
                            onChange={(e) =>
                              updateActiveItem({
                                temp_max: Number(e.target.value),
                              })
                            }
                            className="w-full px-2.5 py-1.5 rounded-xl bg-white border border-sand text-sm text-center"
                          />
                        </div>
                      </div>
                    </div>

                    <div>
                      <label className="block text-xs text-warmgray mb-1">
                        风格标签 (逗号分隔)
                      </label>
                      <input
                        value={activeItem.styleTagsInput}
                        onChange={(e) =>
                          updateActiveItem({ styleTagsInput: e.target.value })
                        }
                        className="w-full px-3.5 py-2 rounded-xl bg-white border border-sand text-sm text-charcoal"
                      />
                    </div>

                    <div>
                      <label className="block text-xs text-warmgray mb-1">
                        AI 审美特征与搭配笔记
                      </label>
                      <textarea
                        rows={2}
                        value={activeItem.ai_description}
                        onChange={(e) =>
                          updateActiveItem({ ai_description: e.target.value })
                        }
                        className="w-full px-3.5 py-2 rounded-xl bg-white border border-sand text-xs text-charcoal leading-relaxed"
                      />
                    </div>

                    <div className="pt-2 flex justify-end gap-3">
                      <button
                        type="button"
                        onClick={onClose}
                        className="px-5 py-2.5 rounded-full border border-sand text-xs text-warmgray hover:text-charcoal"
                      >
                        取消
                      </button>
                      <button
                        type="button"
                        onClick={handleConfirmSave}
                        disabled={saving}
                        className="inline-flex items-center gap-2 px-6 py-2.5 rounded-full bg-charcoal text-linen text-xs font-medium hover:bg-mocha transition shadow-md"
                      >
                        <Check className="w-4 h-4 text-terracotta" />
                        {saving
                          ? "正在入库..."
                          : items.length > 1
                          ? `确认将勾选的 ${
                              selectedItemsToSave.length || 1
                            } 件单品收入衣橱`
                          : "确认收入私人衣橱"}
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            )
          )}
        </div>
      </div>
    </div>
  );
}
