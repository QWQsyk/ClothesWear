from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class GarmentBase(BaseModel):
    name: str
    category: str
    sub_category: Optional[str] = ""
    prefer_original: Optional[bool] = False
    primary_color: Optional[str] = ""
    primary_color_hex: Optional[str] = "#D8D2C7"
    secondary_color: Optional[str] = ""
    secondary_color_hex: Optional[str] = ""
    color_temp: Optional[str] = "中性"
    material: Optional[str] = ""
    fit_type: Optional[str] = "合身"
    seasons: Optional[List[str]] = []
    temp_min: Optional[int] = 10
    temp_max: Optional[int] = 26
    style_tags: Optional[List[str]] = []
    occasions: Optional[List[str]] = []
    ai_description: Optional[str] = ""
    is_favorite: Optional[bool] = False
    target_gender: Optional[str] = "unisex"


class GarmentUpdate(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    sub_category: Optional[str] = None
    prefer_original: Optional[bool] = None
    primary_color: Optional[str] = None
    primary_color_hex: Optional[str] = None
    secondary_color: Optional[str] = None
    secondary_color_hex: Optional[str] = None
    color_temp: Optional[str] = None
    material: Optional[str] = None
    fit_type: Optional[str] = None
    seasons: Optional[List[str]] = None
    temp_min: Optional[int] = None
    temp_max: Optional[int] = None
    style_tags: Optional[List[str]] = None
    occasions: Optional[List[str]] = None
    ai_description: Optional[str] = None
    is_favorite: Optional[bool] = None
    tags_confirmed: Optional[bool] = None
    target_gender: Optional[str] = None


class GarmentResponse(GarmentBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    original_image_path: str
    cutout_image_path: str
    wear_count: int
    last_worn_date: Optional[str] = None
    is_demo: bool = False
    tags_confirmed: Optional[bool] = False
    review_reasons: List[str] = []
    created_at: Optional[datetime] = None


class UserProfileSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: Optional[int] = None
    nickname: str = "主理人"
    gender: str = "unisex"
    gender_style: str = "都市质感中性/女装"
    height_cm: int = 168
    weight_kg: int = 54
    body_shape: str = "H型（匀称直筒）"
    body_notes: str = ""
    skin_tone: str = "暖调自然偏白（秋季暖柔型）"
    preferred_styles: List[str] = []
    avoid_elements: str = ""
    city_name: str = "Shanghai"
    city_display: str = "上海"
    city_lat: float = 31.2304
    city_lon: float = 121.4737
    body_photos: List[Dict[str, Any]] = []
    # °C, negative = 怕冷, positive = 怕热 (see models.UserProfile.thermal_bias)
    thermal_bias: Optional[float] = Field(0.0, ge=-5, le=5)


class AISettingsSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: Optional[int] = None
    active_provider: str = "cloud_openai"
    openai_preset: str = "siliconflow"
    openai_base_url: str = "https://api.siliconflow.cn/v1"
    openai_api_key: str = ""
    openai_vision_model: str = "Qwen/Qwen2.5-VL-72B-Instruct"
    openai_text_model: str = "Qwen/Qwen2.5-72B-Instruct"
    openai_image_model: str = "Kwai-Kolors/Kolors"
    text_base_url: Optional[str] = ""
    text_api_key: Optional[str] = ""
    ollama_base_url: str = "http://localhost:11434"
    ollama_vision_model: str = "qwen2.5vl:7b"
    cooldown_days: int = 3


class StylistRequest(BaseModel):
    occasion: str = "日常通勤"
    mood: Optional[str] = ""
    custom_temp_min: Optional[int] = None
    custom_temp_max: Optional[int] = None
    custom_weather_desc: Optional[str] = None
    must_include_ids: Optional[List[int]] = []
    wake_up_idle: Optional[bool] = False
    target_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")  # up to 7 days ahead; default tomorrow
    mode: Optional[str] = "full"  # "fast": rule engine only (instant); "full": + LLM curation
    replace_ids: Optional[List[int]] = []  # unsaved outfits this generation supersedes


class OutfitFeedbackRequest(BaseModel):
    signal: str  # "like" | "dislike" | "clear"
    # optional, dislike only: too_cold | too_hot | colors | item | occasion
    reason: Optional[str] = None
    garment_ids: Optional[List[int]] = None  # the disliked piece(s) when reason == "item"


class OutfitRefineRequest(BaseModel):
    instruction: str


class CanvasLayoutUpdateRequest(BaseModel):
    canvas_layout: List[Dict[str, Any]]


class CalendarAssignRequest(BaseModel):
    wear_date: str
    outfit_id: int
    occasion: Optional[str] = "日常通勤"
    weather_summary: Optional[str] = ""
    note: Optional[str] = ""


class CalendarManualLogRequest(BaseModel):
    """Log what was actually worn on a day by picking garments directly."""
    wear_date: str
    garment_ids: List[int]
    occasion: Optional[str] = "日常通勤"
    weather_summary: Optional[str] = ""
    note: Optional[str] = ""
