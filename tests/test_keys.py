"""Saved API keys: auto-remembered on save, masked in the list, switchable per slot."""
from backend.models import AISettings, ApiKey, TryOnSettings
from tests.test_feedback import env  # noqa: F401  (fixture)


def test_saving_settings_remembers_keys_and_masks_them(env):
    c, S, _ = env
    c.put("/api/settings/ai", json={"openai_base_url": "https://open.bigmodel.cn/api/paas/v4",
                                     "openai_api_key": "glm-secret-1111", "text_base_url": "https://api.deepseek.com",
                                     "text_api_key": "ds-secret-2222"})
    c.put("/api/tryon/settings", json={"provider": "ark", "api_key": "ark-secret-3333"})
    keys = c.get("/api/keys").json()["keys"]
    assert {k["service"] for k in keys} == {"智谱 GLM", "DeepSeek", "火山方舟"}
    assert all("secret" not in k["api_key"] for k in keys)
    used = {k["service"]: k["in_use"] for k in keys}
    assert used == {"智谱 GLM": ["vision"], "DeepSeek": ["text"], "火山方舟": ["tryon"]}
    # saving again with the masked value doesn't add a duplicate
    c.put("/api/settings/ai", json={"openai_api_key": keys[0]["api_key"]})
    assert len(c.get("/api/keys").json()["keys"]) == 3


def test_apply_switches_slot_and_model(env):
    c, S, _ = env
    db = S()
    ai = db.query(AISettings).first()  # the fixture's row
    ai.openai_base_url, ai.openai_api_key = "https://open.bigmodel.cn/api/paas/v4", "glm-old-0000"
    ai.openai_vision_model, ai.openai_text_model = "glm-4v-flash", "glm-4-flash"
    db.commit()
    db.close()
    ds = c.post("/api/keys", json={"label": "我的 DeepSeek", "base_url": "https://api.deepseek.com",
                                   "api_key": "ds-new-key-9999"}).json()["keys"]
    ds_id = next(k["id"] for k in ds if k["label"] == "我的 DeepSeek")
    assert c.post("/api/keys", json={"api_key": "ds-new-key-9999"}).status_code == 400  # duplicate

    r = c.post(f"/api/keys/{ds_id}/apply", json={"slot": "text"}).json()
    assert r["ai_settings"]["text_base_url"] == "https://api.deepseek.com"
    assert r["ai_settings"]["openai_text_model"] == "deepseek-flash"
    assert "9999" in r["ai_settings"]["text_api_key"] and "new-key" not in r["ai_settings"]["text_api_key"]
    assert next(k for k in r["keys"] if k["id"] == ds_id)["in_use"] == ["text"]

    gem = c.post("/api/keys", json={"base_url": "https://generativelanguage.googleapis.com/v1beta",
                                    "api_key": "AIza-gemini-5555"}).json()["keys"]
    gem_id = next(k["id"] for k in gem if k["service"] == "Google Gemini")
    r = c.post(f"/api/keys/{gem_id}/apply", json={"slot": "tryon"}).json()
    assert r["tryon_settings"]["provider"] == "gemini"
    db = S()
    assert db.query(TryOnSettings).first().api_key == "AIza-gemini-5555"
    db.close()

    assert c.delete(f"/api/keys/{gem_id}").status_code == 400  # in use by try-on
    old_glm = next(k["id"] for k in c.get("/api/keys").json()["keys"] if k["service"] == "智谱 GLM")
    c.post(f"/api/keys/{gem_id}/apply", json={"slot": "vision"})  # GLM key no longer used anywhere
    assert c.delete(f"/api/keys/{old_glm}").status_code == 200
    assert old_glm not in {k["id"] for k in c.get("/api/keys").json()["keys"]}
    assert c.post(f"/api/keys/{ds_id}/apply", json={"slot": "nope"}).status_code == 400
