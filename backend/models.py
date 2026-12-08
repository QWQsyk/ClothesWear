from __future__ import annotations

from datetime import datetime
from .services.secret_box import EncryptedString  # noqa: E402
from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, Text, JSON, UniqueConstraint
from .database import Base


class Garment(Base):
    __tablename__ = "garments"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=True)  # owner (see backend/auth.py)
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
    tags_confirmed = Column(Boolean, default=False)  # user reviewed the AI tags
    target_gender = Column(String(20), default="unisex")  # male | female | unisex
    created_at = Column(DateTime, default=datetime.utcnow)

    @property
    def review_reasons(self):
        from .services.garment_review import review_reasons

        return review_reasons(self)


class UserProfile(Base):
    __tablename__ = "user_profile"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=True)  # owner (see backend/auth.py)
    nickname = Column(String(100), default="主理人")
    gender = Column(String(20), default="unisex")  # male | female | unisex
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
    # Personal comfort offset in °C added to the forecast before matching garments:
    # negative = runs cold (怕冷, dress warmer), positive = runs hot (怕热).
    thermal_bias = Column(Float, default=0.0)


class Outfit(Base):
    __tablename__ = "outfits"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=True)  # owner (see backend/auth.py)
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
    source = Column(String(20), default="rules")  # "rules" | "stylist" (LLM's own composition)
    theme = Column(String(200), default="")
    chat_history = Column(JSON, default=list)  # [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}]
    is_saved = Column(Boolean, default=True)
    is_demo = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class CalendarLog(Base):
    __tablename__ = "calendar_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=True)  # owner (see backend/auth.py)
    __table_args__ = (UniqueConstraint("user_id", "wear_date", name="uq_calendar_user_date"),)
    wear_date = Column(String(20), index=True, nullable=False)  # YYYY-MM-DD, one per user per day
    outfit_id = Column(Integer, nullable=False)
    occasion = Column(String(100), default="日常通勤")
    weather_summary = Column(String(150), default="")
    note = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class AISettings(Base):
    __tablename__ = "ai_settings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=True)  # owner (see backend/auth.py)
    active_provider = Column(String(50), default="cloud_openai")  # "cloud_openai" | "local_ollama"
    openai_preset = Column(String(50), default="siliconflow")  # siliconflow, dashscope, openrouter, openai, custom
    openai_base_url = Column(String(300), default="https://api.siliconflow.cn/v1")
    openai_api_key = Column(EncryptedString(500), default="")
    openai_vision_model = Column(String(150), default="Qwen/Qwen2.5-VL-72B-Instruct")
    openai_text_model = Column(String(150), default="Qwen/Qwen2.5-72B-Instruct")
    openai_image_model = Column(String(150), default="Kwai-Kolors/Kolors")
    # optional separate endpoint for the text/chat model (e.g. GLM for vision + DeepSeek for reasoning);
    # empty base URL = use the main endpoint above
    text_base_url = Column(String(300), default="")
    text_api_key = Column(EncryptedString(500), default="")
    ollama_base_url = Column(String(300), default="http://localhost:11434")
    ollama_vision_model = Column(String(150), default="qwen2.5vl:7b")
    cooldown_days = Column(Integer, default=3)  # Avoid repeating items worn in last N days


class ApiKey(Base):
    """Saved API keys (history) so the user can switch between them without re-pasting."""

    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=True)  # owner (see backend/auth.py)
    label = Column(String(100), default="")
    base_url = Column(String(300), default="")
    api_key = Column(EncryptedString(500), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_used_at = Column(DateTime, nullable=True)


class OutfitFeedback(Base):
    """User signals used to learn taste: like / dislike / lock (worn) / swap_in / swap_out."""

    __tablename__ = "outfit_feedback"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=True)  # owner (see backend/auth.py)
    outfit_id = Column(Integer, index=True, nullable=True)
    signal = Column(String(20), nullable=False)
    garment_ids = Column(JSON, default=list)
    # why a dislike happened (see services/preferences.DISLIKE_REASONS); "" = no reason given
    reason = Column(String(20), default="")
    # reason details: {"garment_ids": [...]} for "item", {"occasion": "..."} for "occasion"
    detail = Column(JSON, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow)


class TryOnSettings(Base):
    """Image-generation provider for virtual try-on, plus the saved base model photo."""

    __tablename__ = "tryon_settings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=True)  # owner (see backend/auth.py)
    provider = Column(String(30), default="ark")  # ark | dashscope | openrouter | gemini
    base_url = Column(String(300), default="https://ark.cn-beijing.volces.com/api/v3")
    api_key = Column(EncryptedString(500), default="")
    model = Column(String(150), default="doubao-seedream-5-0-flash-260915")
    model_image_path = Column(String(500), default="")  # /images/photos/model_*.png
    model_source = Column(String(20), default="")  # "photo" | "virtual"
    updated_at = Column(DateTime, default=datetime.utcnow)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, index=True, nullable=False)
    password_hash = Column(String(300), nullable=False)
    is_admin = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)  # admins can disable an account
    must_change_password = Column(Boolean, default=False)  # set after an admin reset
    created_at = Column(DateTime, default=datetime.utcnow)


class AuthSession(Base):
    """Login session; only a hash of the cookie token is stored."""

    __tablename__ = "auth_sessions"

    id = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String(64), unique=True, index=True, nullable=False)
    user_id = Column(Integer, index=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)


class UsageEvent(Base):
    """One paid call made with the platform's (admin's) keys, for daily quotas."""

    __tablename__ = "usage_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=True)
    kind = Column(String(20), index=True, nullable=False)  # "ai" | "tryon"
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class ImageAsset(Base):
    """Which user may view a file under /images (see backend/services/image_access.py)."""

    __tablename__ = "image_assets"

    path = Column(String(500), primary_key=True)  # "/images/cutouts/x.png"
    user_id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
