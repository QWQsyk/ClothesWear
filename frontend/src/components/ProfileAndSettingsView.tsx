"use client";

import { thumb } from "@/lib/images";
import { useAuth } from "@/components/AuthGate";
import AccountSecurityCard from "@/components/AccountSecurityCard";
import UserManagementCard from "@/components/UserManagementCard";
import React, { useState, useEffect, useRef } from "react";
import {
  User,
  Cpu,
  MapPin,
  Camera,
  Trash2,
  Check,
  Sparkles,
  RefreshCw,
  Server,
  Cloud,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";
import { AISettings, ProviderPreset, UserProfile, WeatherInfo } from "@/types";
import TryOnSetupCard from "./TryOnSetupCard";
import ApiKeyManager from "./ApiKeyManager";

interface ProfileAndSettingsViewProps {
  profile: UserProfile;
  weather: WeatherInfo | null;
  onProfileUpdated: () => void;
}

const BODY_SHAPES = [
  "H型（匀称直筒）",
  "梨形 / A型（肩窄腰细胯宽）",
  "沙漏型 / X型（肩臀同宽腰细）",
  "苹果型 / O型（腰腹偏圆四肢纤细）",
  "倒三角 / V型（肩宽骨感下肢修长）",
];

const THERMAL_BIAS_OPTIONS = [
  { value: -3, label: "很怕冷（按比天气预报低 3°C 来穿）" },
  { value: -1.5, label: "有点怕冷（低 1.5°C）" },
  { value: 0, label: "正常" },
  { value: 1.5, label: "有点怕热（高 1.5°C）" },
  { value: 3, label: "很怕热（按比天气预报高 3°C 来穿）" },
];

const SKIN_TONES = [
  "暖调自然偏白（秋季暖柔型）",
  "冷白皮（冬季冷亮型）",
  "清透冷调肤色（夏季冷柔型）",
  "阳光暖金肤色（春季暖亮型）",
  "橄榄皮（冷暖平衡中性皮）",
];

const STYLE_TAG_OPTIONS = [
  "极简智性 (Clean Fit)",
  "法式松弛感",
  "静奢老钱风 (Quiet Luxury)",
  "都市雅痞通勤",
  "知识分子风",
  "日系 CityBoy/Girl",
  "温暖复古质感",
  "韩系简约氛围",
];

export default function ProfileAndSettingsView({
  profile: initialProfile,
  weather,
  onProfileUpdated,
}: ProfileAndSettingsViewProps) {
  const [formProfile, setFormProfile] = useState<UserProfile>(initialProfile);
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileSavedMsg, setProfileSavedMsg] = useState("");
  const [cities, setCities] = useState<
    { name: string; display: string; lat: number; lon: number }[]
  >([]);
  const [uploadingPhoto, setUploadingPhoto] = useState(false);
  const photoInputRef = useRef<HTMLInputElement | null>(null);

  const [usesPlatform, setUsesPlatform] = useState(false);
  const auth = useAuth();

  // AI Settings state
  const [aiSettings, setAiSettings] = useState<AISettings>({
    active_provider: "cloud_openai",
    openai_preset: "siliconflow",
    openai_base_url: "https://api.siliconflow.cn/v1",
    openai_api_key: "",
    openai_vision_model: "Qwen/Qwen2.5-VL-72B-Instruct",
    openai_text_model: "Qwen/Qwen2.5-72B-Instruct",
    openai_image_model: "Kwai-Kolors/Kolors",
    text_base_url: "",
    text_api_key: "",
    ollama_base_url: "http://localhost:11434",
    ollama_vision_model: "qwen2.5vl:7b",
    cooldown_days: 3,
  });
  const [presets, setPresets] = useState<ProviderPreset[]>([]);
  const [ollamaModels, setOllamaModels] = useState<string[]>([]);
  const [ollamaReachable, setOllamaReachable] = useState<boolean | null>(null);
  const [savingAi, setSavingAi] = useState(false);
  const [testingAi, setTestingAi] = useState(false);
  const [testResult, setTestResult] = useState<{
    ok: boolean;
    message: string;
  } | null>(null);

  useEffect(() => {
    setFormProfile(initialProfile);
  }, [initialProfile]);

  useEffect(() => {
    fetch("/api/settings/cities")
      .then((r) => r.json())
      .then((d) => setCities(d))
      .catch(() => {});

    fetch("/api/settings/ai")
      .then((r) => r.json())
      .then((d) => {
        if (d.settings) setAiSettings(d.settings);
        if (d.presets) setPresets(d.presets);
        setUsesPlatform(!!d.uses_platform);
      })
      .catch(() => {});
  }, []);

  const togglePreferredStyle = (tag: string) => {
    const current = formProfile.preferred_styles || [];
    const updated = current.includes(tag)
      ? current.filter((t) => t !== tag)
      : [...current, tag];
    setFormProfile({ ...formProfile, preferred_styles: updated });
  };

  const handleCitySelect = (cityDisplay: string) => {
    const found = cities.find((c) => c.display === cityDisplay);
    if (found) {
      setFormProfile({
        ...formProfile,
        city_name: found.name,
        city_display: found.display,
        city_lat: found.lat,
        city_lon: found.lon,
      });
    }
  };

  const saveProfile = async () => {
    setSavingProfile(true);
    setProfileSavedMsg("");
    try {
      const resp = await fetch("/api/settings/profile", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(formProfile),
      });
      if (resp.ok) {
        setProfileSavedMsg("个人审美与身材档案已保存，明日天气与穿搭参数已同步更新");
        onProfileUpdated();
      }
    } finally {
      setSavingProfile(false);
    }
  };

  const handleUploadBodyPhoto = async (file: File) => {
    setUploadingPhoto(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("label", "个人标准全身照");
      const resp = await fetch("/api/settings/profile/photo", {
        method: "POST",
        body: fd,
      });
      if (resp.ok) {
        const data = await resp.json();
        setFormProfile({ ...formProfile, body_photos: data.body_photos });
        onProfileUpdated();
      }
    } finally {
      setUploadingPhoto(false);
    }
  };

  const handleDeleteBodyPhoto = async (photoId: string) => {
    const resp = await fetch(`/api/settings/profile/photo/${photoId}`, {
      method: "DELETE",
    });
    if (resp.ok) {
      const data = await resp.json();
      setFormProfile({ ...formProfile, body_photos: data.body_photos });
      onProfileUpdated();
    }
  };

  const applyPreset = (preset: ProviderPreset) => {
    setAiSettings({
      ...aiSettings,
      openai_preset: preset.id,
      openai_base_url: preset.base_url,
      openai_vision_model: preset.vision_model,
      // with a separate text service the text model belongs to that service, keep it
      openai_text_model: (aiSettings.text_base_url || "").trim() ? aiSettings.openai_text_model : preset.text_model,
      openai_image_model: preset.image_model,
    });
    setTestResult(null);
  };

  const scanOllama = async () => {
    try {
      const resp = await fetch(
        `/api/settings/ollama/models?base_url=${encodeURIComponent(
          aiSettings.ollama_base_url
        )}`
      );
      const data = await resp.json();
      setOllamaReachable(data.reachable);
      setOllamaModels(data.models || []);
      if (data.models?.length && !aiSettings.ollama_vision_model) {
        setAiSettings({ ...aiSettings, ollama_vision_model: data.models[0] });
      }
    } catch {
      setOllamaReachable(false);
    }
  };

  // bump to re-fetch the saved-key list; bump tryOnCardKey to reload the try-on card after a key switch
  const [keyListToken, setKeyListToken] = useState(0);
  const [tryOnCardKey, setTryOnCardKey] = useState(0);

  const saveAiConfig = async () => {
    setSavingAi(true);
    try {
      const resp = await fetch("/api/settings/ai", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(aiSettings),
      });
      if (resp.ok) {
        setTestResult({
          ok: true,
          message: "AI 引擎配置已成功保存！",
        });
        setKeyListToken((t) => t + 1);
      }
    } finally {
      setSavingAi(false);
    }
  };

  const testAiConnection = async () => {
    setTestingAi(true);
    setTestResult(null);
    try {
      const resp = await fetch("/api/settings/ai/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(aiSettings),
      });
      const data = await resp.json();
      setTestResult(data);
    } finally {
      setTestingAi(false);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-8">
      {/* Left 7 Columns: Personal Aesthetic & Body Profile */}
      <div className="lg:col-span-7 space-y-6">
        <div className="bg-white border border-sand rounded-3xl p-7 shadow-sm">
          <div className="flex items-center justify-between border-b border-sand pb-4 mb-6">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-full bg-stone border border-sand flex items-center justify-center">
                <User className="w-5 h-5 text-mocha" />
              </div>
              <div>
                <p className="text-[10px] tracking-[0.22em] uppercase text-warmgray">
                  PERSONAL AESTHETIC & SILHOUETTE ARCHIVE
                </p>
                <h3 className="font-serif text-xl text-charcoal">
                  个人审美、身材特征与色彩季型档案
                </h3>
              </div>
            </div>
            <button
              onClick={saveProfile}
              disabled={savingProfile}
              className="inline-flex items-center gap-1.5 px-5 py-2 rounded-full bg-charcoal text-linen text-xs font-medium hover:bg-mocha transition"
            >
              <Check className="w-3.5 h-3.5 text-terracotta" />
              {savingProfile ? "保存中..." : "保存个人档案"}
            </button>
          </div>

          {profileSavedMsg && (
            <div className="mb-5 px-4 py-3 rounded-xl bg-stone border border-terracotta/40 text-xs text-mocha flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-terracotta shrink-0" />
              {profileSavedMsg}
            </div>
          )}

          <div className="space-y-5">
            {/* Row 1: Basic Info & Gender & City */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div>
                <label className="block text-xs text-warmgray mb-1">
                  称呼 / 档案名
                </label>
                <input
                  value={formProfile.nickname}
                  onChange={(e) =>
                    setFormProfile({ ...formProfile, nickname: e.target.value })
                  }
                  className="w-full px-3.5 py-2 rounded-xl bg-linen border border-sand text-sm text-charcoal"
                />
              </div>
              <div>
                <label className="block text-xs text-warmgray mb-1">
                  个人性别（过滤男女装边界）
                </label>
                <select
                  value={formProfile.gender || "unisex"}
                  onChange={(e) => {
                    const g = e.target.value as "male" | "female" | "unisex";
                    let nextStyle = formProfile.gender_style;
                    if (g === "male" && nextStyle.includes("女")) {
                      nextStyle = "智性极简男装";
                    } else if (g === "female" && nextStyle.includes("男") && !nextStyle.includes("女")) {
                      nextStyle = "都市质感中性/女装";
                    }
                    setFormProfile({
                      ...formProfile,
                      gender: g,
                      gender_style: nextStyle,
                    });
                  }}
                  className="w-full px-3 py-2 rounded-xl bg-linen border border-sand text-sm text-charcoal"
                >
                  <option value="male">男性（排除裙装/高跟鞋等女款）</option>
                  <option value="female">女性（排除纯男装专属单品）</option>
                  <option value="unisex">不限性别（全衣橱混搭）</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-warmgray mb-1">
                  穿搭风格取向
                </label>
                <select
                  value={formProfile.gender_style}
                  onChange={(e) =>
                    setFormProfile({
                      ...formProfile,
                      gender_style: e.target.value,
                    })
                  }
                  className="w-full px-3 py-2 rounded-xl bg-linen border border-sand text-sm text-charcoal"
                >
                  <option value="都市质感中性/女装">都市质感中性 / 女装</option>
                  <option value="精致优雅女装">精致优雅女装</option>
                  <option value="智性极简男装">智性极简男装</option>
                  <option value="无性别松弛感穿搭 (Unisex)">
                    无性别松弛感穿搭 (Unisex)
                  </option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-warmgray mb-1 flex items-center gap-1">
                  <MapPin className="w-3.5 h-3.5 text-terracotta" />
                  常驻城市 (自动拉取明日天气)
                </label>
                <select
                  value={formProfile.city_display}
                  onChange={(e) => handleCitySelect(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-linen border border-sand text-sm text-charcoal"
                >
                  {cities.map((c) => (
                    <option key={c.name} value={c.display}>
                      {c.display}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {/* Row 2: Height, Weight, Body Shape, Skin Tone */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              <div>
                <label className="block text-xs text-warmgray mb-1">
                  身高 (cm)
                </label>
                <input
                  type="number"
                  value={formProfile.height_cm}
                  onChange={(e) =>
                    setFormProfile({
                      ...formProfile,
                      height_cm: Number(e.target.value),
                    })
                  }
                  className="w-full px-3.5 py-2 rounded-xl bg-linen border border-sand text-sm text-charcoal"
                />
              </div>
              <div>
                <label className="block text-xs text-warmgray mb-1">
                  体重 (kg)
                </label>
                <input
                  type="number"
                  value={formProfile.weight_kg}
                  onChange={(e) =>
                    setFormProfile({
                      ...formProfile,
                      weight_kg: Number(e.target.value),
                    })
                  }
                  className="w-full px-3.5 py-2 rounded-xl bg-linen border border-sand text-sm text-charcoal"
                />
              </div>
              <div className="col-span-2">
                <label className="block text-xs text-warmgray mb-1">
                  身形特征 (用于 AI 比例扬长避短)
                </label>
                <select
                  value={formProfile.body_shape}
                  onChange={(e) =>
                    setFormProfile({
                      ...formProfile,
                      body_shape: e.target.value,
                    })
                  }
                  className="w-full px-3 py-2 rounded-xl bg-linen border border-sand text-sm text-charcoal"
                >
                  {BODY_SHAPES.map((b) => (
                    <option key={b} value={b}>
                      {b}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs text-warmgray mb-1">
                  肤色冷暖与色彩季型
                </label>
                <select
                  value={formProfile.skin_tone}
                  onChange={(e) =>
                    setFormProfile({
                      ...formProfile,
                      skin_tone: e.target.value,
                    })
                  }
                  className="w-full px-3 py-2 rounded-xl bg-linen border border-sand text-sm text-charcoal"
                >
                  {SKIN_TONES.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs text-warmgray mb-1">
                  体感偏好（怕冷 / 怕热）
                </label>
                <select
                  value={formProfile.thermal_bias ?? 0}
                  onChange={(e) =>
                    setFormProfile({
                      ...formProfile,
                      thermal_bias: Number(e.target.value),
                    })
                  }
                  className="w-full px-3 py-2 rounded-xl bg-linen border border-sand text-sm text-charcoal"
                >
                  {!THERMAL_BIAS_OPTIONS.some((o) => o.value === (formProfile.thermal_bias ?? 0)) && (
                    <option value={formProfile.thermal_bias}>自定义（{formProfile.thermal_bias}°C）</option>
                  )}
                  {THERMAL_BIAS_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
                <p className="text-[11px] text-warmgray mt-1">推荐会按体感温度挑衣服，风大时也会自动按风寒调低。</p>
              </div>
              <div>
                <label className="block text-xs text-warmgray mb-1">
                  身材修饰诉求 (如: 显高、遮胯宽、优化肩颈)
                </label>
                <input
                  value={formProfile.body_notes}
                  onChange={(e) =>
                    setFormProfile({
                      ...formProfile,
                      body_notes: e.target.value,
                    })
                  }
                  className="w-full px-3.5 py-2 rounded-xl bg-linen border border-sand text-sm text-charcoal"
                />
              </div>
            </div>

            {/* Preferred Styles */}
            <div>
              <label className="block text-xs text-warmgray mb-2">
                偏好的穿搭审美风格 (多选)
              </label>
              <div className="flex flex-wrap gap-2">
                {STYLE_TAG_OPTIONS.map((tag) => {
                  const active = (formProfile.preferred_styles || []).includes(
                    tag
                  );
                  return (
                    <button
                      key={tag}
                      type="button"
                      onClick={() => togglePreferredStyle(tag)}
                      className={`px-3.5 py-1.5 rounded-full text-xs border transition ${
                        active
                          ? "bg-mocha text-linen border-mocha"
                          : "bg-linen text-warmgray border-sand hover:text-charcoal"
                      }`}
                    >
                      {tag}
                    </button>
                  );
                })}
              </div>
            </div>

            <div>
              <label className="block text-xs text-warmgray mb-1">
                穿搭避雷项 (AI 在搭配时将严格规避)
              </label>
              <input
                value={formProfile.avoid_elements}
                onChange={(e) =>
                  setFormProfile({
                    ...formProfile,
                    avoid_elements: e.target.value,
                  })
                }
                placeholder="例如：不喜欢荧光色、不穿紧身皮裤..."
                className="w-full px-3.5 py-2 rounded-xl bg-linen border border-sand text-sm text-charcoal"
              />
            </div>

            {/* Standard Full-Body Reference Photos for Virtual Try-On */}
            <div className="pt-3 border-t border-sand">
              <div className="flex items-center justify-between mb-3">
                <div>
                  <h4 className="font-serif text-sm text-charcoal">
                    个人标准全身照管理（用于 AI 虚拟试穿底图）
                  </h4>
                  <p className="text-[11px] text-warmgray">
                    可上传 1~3 张光线自然、站姿端正的全身照，可在右侧「AI 模特试穿」里选作试穿模特
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => photoInputRef.current?.click()}
                  disabled={uploadingPhoto}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-stone border border-sand text-xs text-charcoal hover:bg-sand/60 transition"
                >
                  <Camera className="w-3.5 h-3.5 text-terracotta" />
                  {uploadingPhoto ? "上传中..." : "上传全身照"}
                </button>
                <input
                  ref={photoInputRef}
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => {
                    if (e.target.files?.[0]) {
                      handleUploadBodyPhoto(e.target.files[0]);
                    }
                  }}
                />
              </div>

              {(formProfile.body_photos || []).length === 0 ? (
                <div className="p-6 rounded-2xl bg-linen border border-dashed border-sand text-center text-xs text-warmgray">
                  暂未上传个人全身照。未上传时系统将以高清无背景「Lookbook 杂志拼贴画布」展示穿搭方案。
                </div>
              ) : (
                <div className="grid grid-cols-3 sm:grid-cols-4 gap-3">
                  {formProfile.body_photos.map((p) => (
                    <div
                      key={p.id}
                      className="relative group aspect-[3/4] rounded-2xl overflow-hidden bg-linen border border-sand"
                    >
                      <img
                        src={thumb(p.url, 500)}
                        alt={p.label}
                        className="w-full h-full object-cover"
                      />
                      <button
                        type="button"
                        onClick={() => handleDeleteBodyPhoto(p.id)}
                        className="absolute top-2 right-2 p-1.5 rounded-full bg-charcoal/80 text-white opacity-0 group-hover:opacity-100 transition"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Right 5 Columns: Dual-Mode AI Engine Switcher */}
      <div className="lg:col-span-5 space-y-6">
        <div className="bg-white border border-sand rounded-3xl p-7 shadow-sm">
          <div className="flex items-center gap-3 border-b border-sand pb-4 mb-5">
            <div className="w-10 h-10 rounded-full bg-stone border border-sand flex items-center justify-center">
              <Cpu className="w-5 h-5 text-terracotta" />
            </div>
            <div>
              <p className="text-[10px] tracking-[0.22em] uppercase text-warmgray">
                HYBRID AI ENGINE ROUTER
              </p>
              <h3 className="font-serif text-xl text-charcoal">
                双模 AI 驱动引擎自由切换
              </h3>
            </div>
          </div>

          {/* Provider Mode Switcher */}
          <div className="grid grid-cols-2 gap-2.5 p-1.5 rounded-2xl bg-stone border border-sand mb-6">
            <button
              type="button"
              onClick={() =>
                setAiSettings({ ...aiSettings, active_provider: "cloud_openai" })
              }
              className={`flex items-center justify-center gap-2 py-2.5 rounded-xl text-xs font-medium transition ${
                aiSettings.active_provider === "cloud_openai"
                  ? "bg-charcoal text-linen shadow-sm"
                  : "text-warmgray hover:text-charcoal"
              }`}
            >
              <Cloud className="w-4 h-4" />
              通用 OpenAI 兼容接口
            </button>
            <button
              type="button"
              onClick={() => {
                setAiSettings({
                  ...aiSettings,
                  active_provider: "local_ollama",
                });
                scanOllama();
              }}
              className={`flex items-center justify-center gap-2 py-2.5 rounded-xl text-xs font-medium transition ${
                aiSettings.active_provider === "local_ollama"
                  ? "bg-charcoal text-linen shadow-sm"
                  : "text-warmgray hover:text-charcoal"
              }`}
            >
              <Server className="w-4 h-4" />
              本地 Ollama 模型
            </button>
          </div>

          {aiSettings.active_provider === "cloud_openai" ? (
            <div className="space-y-4">
              <div>
                <label className="block text-xs text-warmgray mb-2">
                  一键选择常用平台预设
                </label>
                <div className="grid grid-cols-1 gap-2">
                  {presets.map((preset) => (
                    <button
                      key={preset.id}
                      type="button"
                      onClick={() => applyPreset(preset)}
                      className={`text-left px-3.5 py-2.5 rounded-xl border transition ${
                        aiSettings.openai_preset === preset.id
                          ? "bg-stone border-mocha"
                          : "bg-linen/60 border-sand hover:border-warmgray"
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-medium text-charcoal">
                          {preset.name}
                        </span>
                        <span className="text-[10px] font-mono text-warmgray">
                          {preset.vision_model}
                        </span>
                      </div>
                      <p className="text-[11px] text-warmgray mt-0.5">
                        {preset.desc}
                      </p>
                    </button>
                  ))}
                </div>
              </div>

              {usesPlatform && (
                <p className="px-3.5 py-2.5 rounded-2xl bg-terracotta/5 border border-terracotta/30 text-[11px] text-charcoal">
                  你还没有填自己的 Key，目前用的是站点提供的 AI 服务
                  {auth?.quota ? `（今天还能用 ${Math.max(0, auth.quota.ai.limit - auth.quota.ai.used)} 次推荐/识别）` : ""}。
                  填上自己的 Key 后不限次数。
                </p>
              )}
              <div>
                <label className="block text-xs text-warmgray mb-1">
                  API Base URL
                </label>
                <input
                  value={aiSettings.openai_base_url}
                  onChange={(e) =>
                    setAiSettings({
                      ...aiSettings,
                      openai_base_url: e.target.value,
                    })
                  }
                  placeholder="https://api.siliconflow.cn/v1"
                  className="w-full px-3.5 py-2 rounded-xl bg-linen border border-sand text-xs font-mono text-charcoal"
                />
              </div>

              <div>
                <label className="block text-xs text-warmgray mb-1">
                  API Key (保存在本地 SQLite，绝不外传)
                </label>
                <input
                  type="password"
                  value={aiSettings.openai_api_key}
                  onChange={(e) =>
                    setAiSettings({
                      ...aiSettings,
                      openai_api_key: e.target.value,
                    })
                  }
                  placeholder="sk-..."
                  className="w-full px-3.5 py-2 rounded-xl bg-linen border border-sand text-xs font-mono text-charcoal"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs text-warmgray mb-1">
                    视觉打标模型 (Vision)
                  </label>
                  <input
                    value={aiSettings.openai_vision_model}
                    onChange={(e) =>
                      setAiSettings({
                        ...aiSettings,
                        openai_vision_model: e.target.value,
                      })
                    }
                    className="w-full px-3 py-2 rounded-xl bg-linen border border-sand text-xs font-mono text-charcoal"
                  />
                </div>
                <div>
                  <label className="block text-xs text-warmgray mb-1">
                    穿搭推理模型 (Text/Chat)
                  </label>
                  <input
                    value={aiSettings.openai_text_model}
                    onChange={(e) =>
                      setAiSettings({
                        ...aiSettings,
                        openai_text_model: e.target.value,
                      })
                    }
                    className="w-full px-3 py-2 rounded-xl bg-linen border border-sand text-xs font-mono text-charcoal"
                  />
                </div>
              </div>

              <div className="rounded-2xl border border-sand p-3.5 space-y-3">
                <label className="flex items-center gap-2 text-xs text-charcoal cursor-pointer">
                  <input
                    type="checkbox"
                    checked={!!(aiSettings.text_base_url || "").trim()}
                    onChange={(e) =>
                      setAiSettings({
                        ...aiSettings,
                        text_base_url: e.target.checked ? "https://api.deepseek.com" : "",
                        openai_text_model:
                          e.target.checked && !aiSettings.openai_text_model.startsWith("deepseek")
                            ? "deepseek-flash"
                            : aiSettings.openai_text_model,
                      })
                    }
                  />
                  推理模型使用另一家服务（例如视觉用 GLM、推理用 DeepSeek）
                </label>
                {(aiSettings.text_base_url || "").trim() && (
                  <>
                    <div className="flex gap-1.5">
                      {[
                        { name: "DeepSeek", url: "https://api.deepseek.com", model: "deepseek-flash" },
                        { name: "智谱 GLM", url: "https://open.bigmodel.cn/api/paas/v4", model: "glm-4-flash" },
                        { name: "硅基流动", url: "https://api.siliconflow.cn/v1", model: "deepseek-ai/DeepSeek-V3" },
                      ].map((p) => (
                        <button
                          key={p.name}
                          type="button"
                          onClick={() =>
                            setAiSettings({ ...aiSettings, text_base_url: p.url, openai_text_model: p.model })
                          }
                          className={`px-2.5 py-1 rounded-full border text-[11px] ${
                            aiSettings.text_base_url === p.url ? "border-charcoal bg-stone" : "border-sand"
                          }`}
                        >
                          {p.name}
                        </button>
                      ))}
                    </div>
                    <div>
                      <label className="block text-xs text-warmgray mb-1">推理模型 Base URL</label>
                      <input
                        value={aiSettings.text_base_url || ""}
                        onChange={(e) => setAiSettings({ ...aiSettings, text_base_url: e.target.value })}
                        className="w-full px-3.5 py-2 rounded-xl bg-linen border border-sand text-xs font-mono text-charcoal"
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-warmgray mb-1">推理模型 API Key</label>
                      <input
                        type="password"
                        value={aiSettings.text_api_key || ""}
                        onChange={(e) => setAiSettings({ ...aiSettings, text_api_key: e.target.value })}
                        placeholder="sk-...（留空则沿用上面的 Key）"
                        className="w-full px-3.5 py-2 rounded-xl bg-linen border border-sand text-xs font-mono text-charcoal"
                      />
                    </div>
                    <p className="text-[11px] text-warmgray">
                      衣物打标（看图）走上面的服务，推荐与对话改搭配走这里。
                    </p>
                  </>
                )}
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              <div>
                <label className="block text-xs text-warmgray mb-1">
                  本地 Ollama 服务地址
                </label>
                <div className="flex gap-2">
                  <input
                    value={aiSettings.ollama_base_url}
                    onChange={(e) =>
                      setAiSettings({
                        ...aiSettings,
                        ollama_base_url: e.target.value,
                      })
                    }
                    className="flex-1 px-3.5 py-2 rounded-xl bg-linen border border-sand text-xs font-mono text-charcoal"
                  />
                  <button
                    type="button"
                    onClick={scanOllama}
                    className="px-3.5 py-2 rounded-xl bg-stone border border-sand text-xs text-charcoal hover:bg-sand/60 flex items-center gap-1"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                    扫描模型
                  </button>
                </div>
              </div>

              <div>
                <label className="block text-xs text-warmgray mb-1">
                  本地多模态视觉模型名称 (推荐 qwen2.5vl:7b / llava / minicpm-v)
                </label>
                <input
                  value={aiSettings.ollama_vision_model}
                  onChange={(e) =>
                    setAiSettings({
                      ...aiSettings,
                      ollama_vision_model: e.target.value,
                    })
                  }
                  className="w-full px-3.5 py-2 rounded-xl bg-linen border border-sand text-xs font-mono text-charcoal"
                />
                {ollamaModels.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 mt-2">
                    {ollamaModels.map((m) => (
                      <button
                        key={m}
                        type="button"
                        onClick={() =>
                          setAiSettings({
                            ...aiSettings,
                            ollama_vision_model: m,
                          })
                        }
                        className={`px-2.5 py-1 rounded-lg text-[11px] font-mono border ${
                          aiSettings.ollama_vision_model === m
                            ? "bg-mocha text-linen border-mocha"
                            : "bg-linen text-warmgray border-sand"
                        }`}
                      >
                        {m}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Cooldown Days Setting */}
          <div className="mt-4 pt-4 border-t border-sand flex items-center justify-between">
            <div>
              <span className="text-xs text-charcoal font-medium">
                近期已穿单品冷却天数
              </span>
              <p className="text-[11px] text-warmgray">
                避免连续几天推荐同一件衣服
              </p>
            </div>
            <div className="flex items-center gap-2">
              <input
                type="number"
                min={0}
                max={14}
                value={aiSettings.cooldown_days}
                onChange={(e) =>
                  setAiSettings({
                    ...aiSettings,
                    cooldown_days: Number(e.target.value),
                  })
                }
                className="w-16 px-2.5 py-1.5 rounded-xl bg-linen border border-sand text-xs text-center"
              />
              <span className="text-xs text-warmgray">天</span>
            </div>
          </div>

          {testResult && (
            <div
              className={`mt-4 p-3.5 rounded-2xl border text-xs flex items-start gap-2.5 leading-relaxed ${
                testResult.ok
                  ? "bg-emerald-50/70 border-emerald-200 text-emerald-900"
                  : "bg-amber-50/80 border-amber-200 text-amber-900"
              }`}
            >
              {testResult.ok ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
              ) : (
                <AlertCircle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
              )}
              <span>{testResult.message}</span>
            </div>
          )}

          <div className="mt-5 flex gap-3">
            <button
              type="button"
              onClick={testAiConnection}
              disabled={testingAi}
              className="flex-1 py-2.5 rounded-full border border-sand bg-stone text-xs font-medium text-charcoal hover:bg-sand/60 transition"
            >
              {testingAi ? "正在测试连通性..." : "测试 AI 连通性"}
            </button>
            <button
              type="button"
              onClick={saveAiConfig}
              disabled={savingAi}
              className="flex-1 py-2.5 rounded-full bg-charcoal text-linen text-xs font-medium hover:bg-mocha transition shadow-sm"
            >
              {savingAi ? "保存中..." : "保存 AI 配置"}
            </button>
          </div>
        </div>

        <ApiKeyManager
          refreshToken={keyListToken}
          onApplied={(r) => {
            if (r.ai_settings) setAiSettings(r.ai_settings);
            setTestResult(null);
            setTryOnCardKey((k) => k + 1);
          }}
        />

        <TryOnSetupCard
          key={tryOnCardKey}
          bodyPhotos={formProfile.body_photos || []}
          onSaved={() => setKeyListToken((t) => t + 1)}
        />

        {!auth?.localMode && (
          <>
            <AccountSecurityCard />

            <UserManagementCard />
          </>
        )}
      </div>
    </div>
  );
}
