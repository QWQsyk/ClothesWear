"""Virtual try-on: provider request shapes, response parsing, retry + cache, settings masking."""
import asyncio
import base64
import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import backend.services.tryon as vto
from backend.database import Base, get_db
from backend.main import app
from backend.models import Garment, TryOnSettings


def _png_b64(color=(200, 30, 30)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (30, 40), color).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _g(i, cat, name, color="白色", sub=""):
    return Garment(id=i, name=name, category=cat, sub_category=sub, primary_color=color,
                   material="棉", fit_type="合身", original_image_path=f"/images/originals/g{i}.png",
                   cutout_image_path=f"/images/cutouts/g{i}.png", prefer_original=False)


OUTFIT = [_g(4, "shoes", "白色板鞋"), _g(3, "outerwear", "驼色风衣", "驼色"),
          _g(1, "tops", "白色衬衫"), _g(2, "bottoms", "牛仔裤", "牛仔蓝")]


def test_layer_order_and_prompt_positions():
    ordered = vto.order_garments(OUTFIT)
    assert [g.category for g in ordered] == ["tops", "bottoms", "outerwear", "shoes"]

    p = vto.build_tryon_prompt(ordered, 1, [2, 3, 4, 5], board=False)
    assert "第1张图是模特" in p and "第2张：白色衬衫" in p and "第5张：白色板鞋" in p
    assert "外套敞开" in p

    p = vto.build_tryon_prompt(ordered, 2, [1], board=True, fix_notes=["没有看到「牛仔裤」"])
    assert "第2张图是模特" in p and "第1张图是单品拼图" in p and "4. 白色板鞋" in p
    assert "没有看到「牛仔裤」" in p


@pytest.mark.parametrize("payload,kind", [
    ({"data": [{"b64_json": "QUJD", "size": "2048x2048"}]}, "b64"),                       # Ark / OpenRouter
    ({"output": {"choices": [{"message": {"content": [{"image": "https://x/y.png"}]}}]}}, "url"),  # DashScope
    ({"steps": [{"type": "model_output", "content": [{"type": "image", "data": "QUJD"}]}]}, "b64"),  # Gemini
    ({"data": [{"url": "https://x/y.png"}]}, "url"),
])
def test_find_image_ref(payload, kind):
    assert vto._find_image_ref(payload)[0] == kind


def test_find_image_ref_none():
    assert vto._find_image_ref({"error": {"message": "bad key"}}) is None


@pytest.mark.parametrize("provider,path", [
    ("ark", "/images/generations"),
    ("dashscope", "/services/aigc/multimodal-generation/generation"),
    ("openrouter", "/images"),
    ("gemini", "/interactions"),
])
def test_provider_request_shapes(monkeypatch, provider, path):
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        seen["headers"] = request.headers
        if provider == "dashscope":
            return httpx.Response(200, json={"output": {"choices": [{"message": {"content": [{"image": "https://img/x.png"}]}}]}})
        if provider == "gemini":
            return httpx.Response(200, json={"steps": [{"type": "model_output", "content": [{"type": "image", "data": _png_b64()}]}]})
        return httpx.Response(200, json={"data": [{"b64_json": _png_b64()}]})

    def download(request):
        buf = io.BytesIO()
        Image.new("RGB", (8, 8)).save(buf, format="PNG")
        return httpx.Response(200, content=buf.getvalue())

    real = httpx.AsyncClient

    def fake_client(**kw):
        return real(transport=httpx.MockTransport(lambda r: download(r) if r.method == "GET" else handler(r)), **kw)

    monkeypatch.setattr(vto.httpx, "AsyncClient", fake_client)
    preset = vto._PRESET_BY_ID[provider]
    cfg = TryOnSettings(provider=provider, base_url=preset["base_url"], api_key="k-123", model=preset["model"])
    imgs = ["data:image/jpeg;base64,QUJD", "data:image/jpeg;base64,REVG"]
    out = asyncio.run(vto.call_image_model(cfg, "穿上", imgs))
    assert isinstance(out, Image.Image)
    assert seen["url"].endswith(path)
    body = seen["body"]
    if provider == "ark":
        assert body["image"] == imgs and body["watermark"] is False and body["response_format"] == "b64_json"
        assert body["model"].startswith("doubao-seedream-5") and body["size"] == "1344x1792"
        assert "sequential_image_generation" not in body  # 4.0-only parameter
    elif provider == "dashscope":
        content = body["input"]["messages"][0]["content"]
        assert [c.get("image") for c in content[:2]] == imgs and content[-1] == {"text": "穿上"}
    elif provider == "openrouter":
        assert [r["image_url"]["url"] for r in body["input_references"]] == imgs
    else:
        assert seen["headers"]["x-goog-api-key"] == "k-123"
        assert body["input"][1] == {"type": "image", "mime_type": "image/jpeg", "data": "QUJD"}


def test_provider_error_message(monkeypatch):
    real = httpx.AsyncClient
    monkeypatch.setattr(vto.httpx, "AsyncClient", lambda **kw: real(
        transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"error": {"message": "invalid api key"}})), **kw))
    cfg = TryOnSettings(provider="ark", base_url="https://ark.test/api/v3", api_key="bad", model="m")
    with pytest.raises(vto.TryOnError, match="401.*invalid api key"):
        asyncio.run(vto.call_image_model(cfg, "x", []))


@pytest.fixture
def tryon_dirs(tmp_path, monkeypatch):
    images = tmp_path / "data" / "images"
    for sub in ("originals", "cutouts", "photos", "tryons"):
        (images / sub).mkdir(parents=True)
    for g in OUTFIT:
        Image.new("RGBA", (60, 80), (50, 90, 160, 255)).save(images / "cutouts" / f"g{g.id}.png")
    Image.new("RGB", (300, 500), (230, 230, 230)).save(images / "photos" / "body.png")
    monkeypatch.setattr(vto, "BASE_DIR", tmp_path)
    monkeypatch.setattr(vto, "IMAGES_DIR", images)
    return images


def test_generate_tryon_retries_then_caches(tryon_dirs, monkeypatch):
    calls, prompts = [], []

    async def fake_call(cfg, prompt, images):
        calls.append(len(images))
        prompts.append(prompt)
        return Image.new("RGB", (60, 80), (10, 10, 10))

    # StopIteration can't cross asyncio.to_thread, so fall back to "no problems" once exhausted
    checks = [["没有看到「牛仔裤」"], []]
    monkeypatch.setattr(vto, "call_image_model", fake_call)
    monkeypatch.setattr(vto, "check_tryon_result", lambda img, gs: checks.pop(0) if checks else [])

    model_path = vto.model_from_photo("/images/photos/body.png")
    w, h = Image.open(tryon_dirs / model_path.replace("/images/", "")).size
    assert abs(w / h - 0.75) < 0.01  # padded to 3:4

    cfg = TryOnSettings(provider="ark", api_key="k", model="m", model_image_path=model_path)
    res = asyncio.run(vto.generate_tryon(cfg, OUTFIT))
    assert res["attempts"] == 2 and res["warnings"] == [] and not res["cached"]
    assert calls == [5, 5]  # model + 4 garments, each as its own reference
    assert "没有看到「牛仔裤」" in prompts[1]

    again = asyncio.run(vto.generate_tryon(cfg, list(reversed(OUTFIT))))
    assert again["cached"] and again["tryon_image_path"] == res["tryon_image_path"] and len(calls) == 2

    fresh = asyncio.run(vto.generate_tryon(cfg, OUTFIT, use_cache=False, max_attempts=1))
    assert fresh["tryon_image_path"] != res["tryon_image_path"]


def test_small_ref_limit_uses_board_and_model_last(tryon_dirs, monkeypatch):
    seen = {}

    async def fake_call(cfg, prompt, images):
        seen["n"], seen["prompt"] = len(images), prompt
        return Image.new("RGB", (60, 80))

    monkeypatch.setattr(vto, "call_image_model", fake_call)
    monkeypatch.setattr(vto, "check_tryon_result", lambda img, gs: None)
    cfg = TryOnSettings(provider="dashscope", api_key="k", model="m",
                        model_image_path=vto.model_from_photo("/images/photos/body.png"))
    res = asyncio.run(vto.generate_tryon(cfg, OUTFIT))
    assert seen["n"] == 2 and "第2张图是模特" in seen["prompt"] and "第1张图是单品拼图" in seen["prompt"]
    assert res["warnings"] == []


def test_not_ready_raises(tryon_dirs):
    with pytest.raises(vto.TryOnError):
        asyncio.run(vto.generate_tryon(TryOnSettings(api_key="", model_image_path=""), OUTFIT))


def test_color_family_tolerance():
    assert vto._families_compatible("white", "grey")
    assert vto._families_compatible("beige", "brown")
    assert not vto._families_compatible("blue", "red")


def test_settings_api_masks_key():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)

    def override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    try:
        c = TestClient(app)
        r = c.put("/api/tryon/settings", json={"provider": "ark", "api_key": "ark-secret-key-123456"})
        masked = r.json()["settings"]["api_key"]
        assert "secret" not in masked and masked.endswith("3456")
        c.put("/api/tryon/settings", json={"api_key": masked, "model": "doubao-seedream-5-0-flash-260915"})
        db = Session()
        cfg = db.query(TryOnSettings).first()
        assert cfg.api_key == "ark-secret-key-123456" and cfg.model.startswith("doubao-seedream-5")
        db.close()
        assert c.put("/api/tryon/settings", json={"provider": "nope"}).status_code == 400
        assert c.get("/api/tryon/jobs/missing").status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_ark_size_and_v4_params():
    assert vto.ark_size("doubao-seedream-4-0-260415") == "1536x2048"
    w, h = map(int, vto.ark_size("doubao-seedream-5-0-flash-260915").split("x"))
    assert w * h <= 2_610_000 and abs(w / h - 0.75) < 0.01


def test_content_filter_retries_debranded_board(tryon_dirs, monkeypatch):
    seen = []

    async def fake_call(cfg, prompt, images):
        seen.append((len(images), prompt))
        if len(seen) == 1:
            raise vto.ContentFilterError("图像模型返回错误（HTTP 400）：output image may be related to copyright")
        return Image.new("RGB", (60, 80))

    monkeypatch.setattr(vto, "call_image_model", fake_call)
    monkeypatch.setattr(vto, "check_tryon_result", lambda img, gs: [])
    cfg = TryOnSettings(provider="ark", api_key="k", model="m",
                        model_image_path=vto.model_from_photo("/images/photos/body.png"))
    res = asyncio.run(vto.generate_tryon(cfg, OUTFIT))
    assert res["attempts"] == 2
    assert seen[0][0] == 5 and seen[1][0] == 2  # second try merges garments into one board
    assert "logo" not in seen[0][1].split("不要出现")[0] and "无品牌" in seen[1][1]


def test_content_filter_twice_gives_friendly_error(tryon_dirs, monkeypatch):
    async def fake_call(cfg, prompt, images):
        raise vto.ContentFilterError("HTTP 400 copyright")

    monkeypatch.setattr(vto, "call_image_model", fake_call)
    cfg = TryOnSettings(provider="ark", api_key="k", model="m",
                        model_image_path=vto.model_from_photo("/images/photos/body.png"))
    with pytest.raises(vto.TryOnError, match="版权/内容审核"):
        asyncio.run(vto.generate_tryon(cfg, OUTFIT))


def test_content_filter_detection(monkeypatch):
    real = httpx.AsyncClient
    monkeypatch.setattr(vto.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(
        lambda r: httpx.Response(400, json={"error": {"message": "The request failed because the output image may be related to copyright restrictions."}})), **kw))
    cfg = TryOnSettings(provider="ark", base_url="https://ark.test/api/v3", api_key="k", model="m")
    with pytest.raises(vto.ContentFilterError):
        asyncio.run(vto.call_image_model(cfg, "x", []))
    assert not vto._is_content_filter("invalid api key")


def test_text_model_can_use_separate_service(monkeypatch):
    from backend.models import AISettings
    from backend.services.ai_engine import call_llm
    seen = []
    real = httpx.AsyncClient

    def handler(r):
        seen.append((str(r.url), r.headers["authorization"], json.loads(r.content)))
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    import backend.services.ai_engine as ae
    monkeypatch.setattr(ae.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    s = AISettings(active_provider="cloud_openai", openai_base_url="https://open.bigmodel.cn/api/paas/v4",
                   openai_api_key="glm-key", openai_vision_model="glm-4v-flash", openai_text_model="deepseek-flash",
                   text_base_url="https://api.deepseek.com", text_api_key="ds-key")
    asyncio.run(call_llm("s", "u", s, image_b64="QUJD"))
    asyncio.run(call_llm("s", "u", s))
    (u1, k1, b1), (u2, k2, b2) = seen
    assert u1.startswith("https://open.bigmodel.cn") and k1 == "Bearer glm-key" and b1["model"] == "glm-4v-flash"
    assert u2 == "https://api.deepseek.com/chat/completions" and k2 == "Bearer ds-key"
    assert b2["model"] == "deepseek-flash" and b2["thinking"] == {"type": "disabled"}
    assert "thinking" not in b1
