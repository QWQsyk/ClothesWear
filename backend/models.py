from __future__ import annotations

from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, Text, JSON
from .database import Base


class Garment(Base):
    __tablename__ = "garments"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    category = Column(String(50), nullable=False, index=True)  # tops, outerwear, bottoms, one_piece, shoes, accessories
    sub_category = Column(String(100), default="")
    original_image_path = Column(String(500), nullable=False)
    cutout_image_path = Column(String(500), default="")
    prefer_original = Column(Boolean, default=False)

    primary_color = Column(String(80), default="")
    primary_color_hex = Column(String(20), default="#D8D2C7")
    secondary_color = Column(String(80), default="")
    secondary_color_hex = Column(String(20), default="")
    color_temp = Column(String(30), default="中性")  # 冷调 / 暖调 / 中性

    material = Column(String(100), default="")
    fit_type = Column(String(80), default="合身")  # 修身 / 合身 / 宽松 / 短款 / 高腰
    seasons = Column(JSON, default=list)  # ["春", "秋", "冬"]
    temp_min = Column(Integer, default=10)
    temp_max = Column(Integer, default=26)
    style_tags = Column(JSON, default=list)  # ["极简", "通勤", "松弛感"]
    occasions = Column(JSON, default=list)  # ["日常通勤", "周末休闲"]
    ai_description = Column(Text, default="")

    wear_count = Column(Integer, default=0)
    last_worn_date = Column(String(30), nullable=True)
    is_favorite = Column(Boolean, default=False)
    is_demo = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class UserProfile(Base):
    __tablename__ = "user_profile"

    id = Column(Integer, primary_key=True, index=True)
    nickname = Column(String(100), default="主理人")
    gender_style = Column(String(50), default="都市质感中性/女装")
    height_cm = Column(Integer, default=168)
    weight_kg = Column(Integer, default=54)
    body_shape = Column(String(50), default="H型（匀称直筒）")
    body_notes = Column(Text, default="希望优化上下身比例，偏好高腰线与垂坠感剪裁，避免过于臃肿。")
    skin_tone = Column(String(80), default="暖调自然偏白（秋季暖柔型）")
    preferred_styles = Column(JSON, default=lambda: ["极简智性 (Clean Fit)", "法式松弛感", "都市雅痞通勤", "温暖复古质感"])
    avoid_elements = Column(Text, default="避免大面积高饱和荧光色、过于繁琐的荷叶边、紧绷不透气的化纤材质。")

    city_name = Column(String(100), default="Shanghai")
    city_display = Column(String(100), default="上海")
    city_lat = Column(Float, default=31.2304)
    city_lon = Column(Float, default=121.4737)
    body_photos = Column(JSON, default=list)  # [{"id": "...", "url": "...", "label": "日常全身照"}]


class Outfit(Base):
    __tablename__ = "outfits"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    subtitle = Column(String(300), default="")
    occasion = Column(String(100), default="日常通勤")
    mood = Column(String(200), default="")
    weather_snapshot = Column(JSON, default=dict)
    garment_ids = Column(JSON, default=list)  # list of garment IDs
    role_mapping = Column(JSON, default=dict)  # {"top": 1, "outerwear": 3, "bottom": 5, "shoes": 7, "accessory": 9}
    canvas_layout = Column(JSON, default=list)  # [{"garment_id": 1, "x": 120, "y": 40, "scale": 1.0, "z_index": 2, "rotation": 0}]
    tryon_image_path = Column(String(500), default="")
    color_palette = Column(JSON, default=list)  # [{"name": "燕麦白", "hex": "#F3EFE6"}, ...]
    styling_reason = Column(Text, default="")
    proportion_analysis = Column(Text, default="")
    styling_tips = Column(Text, default="")
    aesthetic_score = Column(Integer, default=94)
    chat_history = Column(JSON, default=list)  # [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}]
    is_saved = Column(Boolean, default=True)
    is_demo = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class CalendarLog(Base):
    __tablename__ = "calendar_logs"

    id = Column(Integer, primary_key=True, index=True)
    wear_date = Column(String(20), unique=True, index=True, nullable=False)  # YYYY-MM-DD
    outfit_id = Column(Integer, nullable=False)
    occasion = Column(String(100), default="日常通勤")
    weather_summary = Column(String(150), default="")
    note = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class AISettings(Base):
    __tablename__ = "ai_settings"

    id = Column(Integer, primary_key=True, index=True)
    active_provider = Column(String(50), default="cloud_openai")  # "cloud_openai" | "local_ollama"
    openai_preset = Column(String(50), default="siliconflow")  # siliconflow, dashscope, openrouter, openai, custom
    openai_base_url = Column(String(300), default="https://api.siliconflow.cn/v1")
    openai_api_key = Column(String(300), default="")
    openai_vision_model = Column(String(150), default="Qwen/Qwen2.5-VL-72B-Instruct")
    openai_text_model = Column(String(150), default="Qwen/Qwen2.5-72B-Instruct")
    openai_image_model = Column(String(150), default="Kwai-Kolors/Kolors")
    ollama_base_url = Column(String(300), default="http://localhost:11434")
    ollama_vision_model = Column(String(150), default="qwen2.5vl:7b")
    cooldown_days = Column(Integer, default=3)  # Avoid repeating items worn in last N days


class OutfitFeedback(Base):
    """User signals used to learn taste: like / dislike / lock (worn) / swap_in / swap_out."""

    __tablename__ = "outfit_feedback"

    id = Column(Integer, primary_key=True, index=True)
    outfit_id = Column(Integer, index=True, nullable=True)
    signal = Column(String(20), nullable=False)
    garment_ids = Column(JSON, default=list)
    created_at = Column(DateTime, default=datetime.utcnow)
