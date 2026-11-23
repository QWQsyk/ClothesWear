from __future__ import annotations

import io
import uuid
from typing import Any, Dict, List
import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from ..database import IMAGES_DIR, get_db
from ..models import AISettings, UserProfile
from ..schemas import AISettingsSchema, UserProfileSchema
from ..services.ai_engine import call_llm
from ..services.weather import PRESET_CITIES, get_tomorrow_weather, search_city_coordinates

router = APIRouter(prefix="/api/settings", tags=["settings"])

OPENAI_PROVIDER_PRESETS = [
    {
        "id": "siliconflow",
        "name": "硅基流动 (SiliconFlow)",
        "base_url": "https://api.siliconflow.cn/v1",
        "vision_model": "Qwen/Qwen2.5-VL-72B-Instruct",
        "text_model": "Qwen/Qwen2.5-72B-Instruct",
        "image_model": "Kwai-Kolors/Kolors",
        "desc": "国内高速直连，支持 Qwen2.5-VL 视觉与 DeepSeek，新用户自带免费额度",
    },
    {
        "id": "dashscope",
        "name": "阿里云百炼 (通义千问 Qwen-VL)",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "vision_model": "qwen-vl-max",
        "text_model": "qwen-plus",
        "image_model": "wanx-v1",
        "desc": "阿里官方多模态视觉大模型，对中文服饰品类与材质识别极准",
    },
    {
        "id": "openrouter",
        "name": "OpenRouter (聚合 Gemini / Claude / GPT)",
        "base_url": "https://openrouter.ai/api/v1",
        "vision_model": "google/gemini-2.5-flash",
        "text_model": "anthropic/claude-3.5-sonnet",
        "image_model": "google/gemini-2.5-flash-image-preview",
        "desc": "一个 Key 畅享 Gemini 2.5、Claude 3.7、GPT-4o 等全球顶级审美模型",
    },
    {
        "id": "openai",
        "name": "OpenAI 官方接口",
        "base_url": "https://api.openai.com/v1",
        "vision_model": "gpt-4o",
        "text_model": "gpt-4o",
        "image_model": "gpt-image-1",
        "desc": "OpenAI 原生多模态接口",
    },
    {
        "id": "custom",
        "name": "自定义 OpenAI 兼容端点",
        "base_url": "https://api.openai.com/v1",
        "vision_model": "gpt-4o-mini",
        "text_model": "gpt-4o-mini",
        "image_model": "",
        "desc": "支持任意兼容 OpenAI Chat Completions 协议的中转或私有部署服务",
    },
]


@router.get("/profile", response_model=UserProfileSchema)
def get_user_profile(db: Session = Depends(get_db)):
    profile = db.query(UserProfile).first()
    if not profile:
        profile = UserProfile()
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


@router.put("/profile", response_model=UserProfileSchema)
def update_user_profile(
    payload: UserProfileSchema,
    db: Session = Depends(get_db),
):
    profile = db.query(UserProfile).first()
    if not profile:
        profile = UserProfile()
        db.add(profile)

    data = payload.model_dump(exclude={"id"}, exclude_unset=True)
    for k, v in data.items():
        setattr(profile, k, v)

    db.commit()
    db.refresh(profile)
    return profile


@router.post("/profile/photo")
async def upload_body_photo(
    file: UploadFile = File(...),
    label: str = Form("日常标准全身照"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="上传文件为空")

    uid = uuid.uuid4().hex[:10]
    img = Image.open(io.BytesIO(file_bytes))
    img = ImageOps.exif_transpose(img)
    img.thumbnail((1200, 1600), Image.Resampling.LANCZOS)

    fname = f"body_{uid}.png"
    save_path = IMAGES_DIR / "photos" / fname
    img.convert("RGB").save(save_path, format="PNG", optimize=True)

    profile = db.query(UserProfile).first()
    if not profile:
        profile = UserProfile()
        db.add(profile)

    photos = list(profile.body_photos or [])
    new_photo = {
        "id": uid,
        "url": f"/images/photos/{fname}",
        "label": label,
    }
    photos.insert(0, new_photo)
    profile.body_photos = photos[:4]
    db.commit()
    db.refresh(profile)
    return {"ok": True, "photo": new_photo, "body_photos": profile.body_photos}


@router.delete("/profile/photo/{photo_id}")
def delete_body_photo(photo_id: str, db: Session = Depends(get_db)):
    profile = db.query(UserProfile).first()
    if not profile:
        raise HTTPException(status_code=404, detail="档案不存在")
    profile.body_photos = [p for p in (profile.body_photos or []) if p.get("id") != photo_id]
    db.commit()
    return {"ok": True, "body_photos": profile.body_photos}


@router.get("/weather")
async def get_profile_tomorrow_weather(db: Session = Depends(get_db)) -> Dict[str, Any]:
    profile = db.query(UserProfile).first() or UserProfile()
    return await get_tomorrow_weather(
        lat=profile.city_lat,
        lon=profile.city_lon,
        city_display=profile.city_display or "上海",
    )


@router.get("/cities")
async def search_cities(q: str = Query("")) -> List[Dict[str, Any]]:
    if not q.strip():
        return PRESET_CITIES
    return await search_city_coordinates(q)


@router.get("/ai")
def get_ai_settings(db: Session = Depends(get_db)) -> Dict[str, Any]:
    settings = db.query(AISettings).first()
    if not settings:
        settings = AISettings()
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return {
        "settings": AISettingsSchema.model_validate(settings).model_dump(),
        "presets": OPENAI_PROVIDER_PRESETS,
    }


@router.put("/ai", response_model=AISettingsSchema)
def update_ai_settings(
    payload: AISettingsSchema,
    db: Session = Depends(get_db),
):
    settings = db.query(AISettings).first()
    if not settings:
        settings = AISettings()
        db.add(settings)

    data = payload.model_dump(exclude={"id"}, exclude_unset=True)
    for k, v in data.items():
        setattr(settings, k, v)

    db.commit()
    db.refresh(settings)
    return settings


@router.get("/ollama/models")
async def list_ollama_models(
    base_url: str = Query("http://localhost:11434"),
) -> Dict[str, Any]:
    url = f"{base_url.rstrip('/')}/api/tags"
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()
            models = [m.get("name") for m in data.get("models", []) if m.get("name")]
            return {"reachable": True, "models": models}
    except Exception as exc:
        return {
            "reachable": False,
            "models": ["qwen2.5vl:7b", "llava:latest", "minicpm-v:latest", "gemma3:12b"],
            "error": str(exc),
        }


@router.post("/ai/test")
async def test_ai_connection(
    payload: AISettingsSchema,
) -> Dict[str, Any]:
    temp_settings = AISettings(**payload.model_dump(exclude={"id"}))
    if temp_settings.active_provider == "cloud_openai" and not (temp_settings.openai_api_key or "").strip():
        return {
            "ok": False,
            "message": "尚未填写 API Key。当前系统会自动启用「本地内置时尚造型规则引擎」保底运行；填入 Key 后即可激活云端大模型视觉分析。",
        }

    reply = await call_llm(
        system_prompt="你是一位时尚造型师，请用一句话简短问候。",
        user_prompt="请回复：连接成功，我是你的私人穿搭造型师。",
        settings=temp_settings,
    )
    if reply:
        return {
            "ok": True,
            "message": f"连接成功！模型响应：「{reply.strip()[:80]}」",
        }
    return {
        "ok": False,
        "message": "未能连接到指定模型端点，请检查 Base URL、API Key 或本地 Ollama 服务是否已启动。未连接期间系统将自动使用内置审美规则引擎为您服务。",
    }
