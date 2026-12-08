"""Rating set storage, ratings as feedback, pairwise accuracy, taste vector."""
import numpy as np

import backend.services.rating_set as rs
import backend.services.style_embed as se
from backend.services.preferences import compute_preferences
from tests.test_feedback import env  # noqa: F401  (fixture)


def test_pairwise_accuracy():
    assert rs.pairwise_accuracy([3, 2, 1], [1, 0, -1]) == 1.0
    assert rs.pairwise_accuracy([1, 2, 3], [1, 0, -1]) == 0.0
    assert rs.pairwise_accuracy([1, 1], [1, -1]) == 0.5
    assert rs.pairwise_accuracy([1, 2], [0, 0]) is None


def test_store_and_rate_roundtrip():
    looks = rs.add_looks([{"scenario": {"occasion": "约会", "temp_min": 10, "temp_max": 18}, "garment_ids": [1, 2]},
                          {"scenario": {"occasion": "约会", "temp_min": 10, "temp_max": 18}, "garment_ids": [3, 4]}])
    s = rs.rate(looks[0]["id"], 1)
    assert s["rated"] == 1 and s["like"] == 1 and s["unrated"] == [looks[1]["id"]]
    rs.rate(looks[1]["id"], -1)
    assert rs.item_feedback() == {1: 1.5, 2: 1.5, 3: -2.0, 4: -2.0}
    assert rs.rate(looks[1]["id"], None)["rated"] == 1


def test_ratings_count_as_feedback(env):  # noqa: F811
    db = env[1]()
    look = rs.add_looks([{"scenario": {}, "garment_ids": [1, 2]}])[0]
    rs.rate(look["id"], 1)
    with_r = compute_preferences(db)
    without = compute_preferences(db, include_ratings=False)
    assert with_r["item"].get(1, 0) > without["item"].get(1, 0)
    assert compute_preferences(db, rated_looks=[])["item"] == without["item"]


def test_taste_generalises_to_lookalikes():
    # two categories; within "tops", item 3 looks like liked item 1, item 4 like disliked item 2
    rng = np.random.default_rng(0)
    a, b = rng.normal(size=8), rng.normal(size=8)
    shoe = rng.normal(size=8) * 5
    vecs = {1: se._norm(a), 2: se._norm(b), 3: se._norm(a + 0.1 * b), 4: se._norm(b + 0.1 * a),
            5: se._norm(shoe + a), 6: se._norm(shoe + b)}
    cats = {1: "tops", 2: "tops", 3: "tops", 4: "tops", 5: "shoes", 6: "shoes"}
    t = se.taste_bonus(vecs, cats, {1: 6.0, 2: -6.0})
    assert t[3] > 0 > t[4]
    assert t[5] > t[6]  # the direction transfers across categories after centring
    assert se.taste_bonus(vecs, cats, {}) == {}
    weak = se.taste_bonus(vecs, cats, {1: 1.0})
    assert abs(weak[3]) < abs(t[3])  # little feedback -> small nudge


def test_rating_api_end_to_end(env):  # noqa: F811
    client = env[0]
    assert client.post("/api/rating/batch?n_scenarios=8").json()["added"] >= 6
    looks = client.get("/api/rating").json()["looks"]
    assert looks and all(l["garments"] for l in looks) and looks[0]["rating"] is None
    for k, l in enumerate(looks):
        client.post(f"/api/rating/{l['id']}", json={"rating": [1, -1, 0][k % 3]})
    assert client.post("/api/rating/nope", json={"rating": 1}).status_code == 404
    assert client.post(f"/api/rating/{looks[0]['id']}", json={"rating": 5}).status_code == 400
    ev = client.get("/api/rating/eval").json()
    assert ev["n"] == len(looks) and set(ev["configs"]) == {"rules", "style", "taste", "reasons"}


def test_rating_reason_roundtrip(env):  # noqa: F811
    db = env[1]()
    look = rs.add_looks([{"scenario": {"occasion": "重要会议", "temp_min": 5, "temp_max": 12},
                          "garment_ids": [1, 3, 5]}])[0]
    s = rs.rate(look["id"], -1, "item", [3, 99])
    assert s["no_with_reason"] == 1
    got = [l for l in rs.rated() if l["id"] == look["id"]][0]
    assert got["reason"] == "item" and got["reason_garment_ids"] == [3]
    prefs = compute_preferences(db, rated_looks=[got])
    assert prefs["item"].get(3, 0) < 0 and 1 not in prefs["item"]
    rs.rate(look["id"], -1, "too_cold")
    cold = [l for l in rs.rated() if l["id"] == look["id"]][0]
    assert compute_preferences(db, rated_looks=[cold])["temp_offset"] > 0


def test_eval_reports_thermal_bias_sweep(env):  # noqa: F811
    client = env[0]
    client.post("/api/rating/batch?n_scenarios=8")
    looks = client.get("/api/rating").json()["looks"]
    assert all("wind_kmh" in l["scenario"] for l in looks)
    for k, l in enumerate(looks):
        client.post(f"/api/rating/{l['id']}", json={"rating": [1, -1, 0][k % 3]})
    ev = client.get("/api/rating/eval").json()
    assert set(ev["thermal_bias_sweep"]) == {"-4", "-3", "-2", "-1", "+0", "+1", "+2", "+3", "+4"}
    assert ev["thermal_bias_best"] in [float(k) for k in ev["thermal_bias_sweep"]]
    # with the default offset the sweep's 0 entry is the rules config itself
    assert ev["thermal_bias_sweep"]["+0"] == ev["configs"]["rules"]


def test_profile_thermal_bias_roundtrip(env):  # noqa: F811
    client = env[0]
    p = client.get("/api/settings/profile").json()
    assert p["thermal_bias"] == 0
    p["thermal_bias"] = -1.5
    assert client.put("/api/settings/profile", json=p).json()["thermal_bias"] == -1.5
    p["thermal_bias"] = 9
    assert client.put("/api/settings/profile", json=p).status_code == 422
