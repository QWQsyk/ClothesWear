"""Wind chill and the personal 怕冷/怕热 offset feed the rule engine's temperature targets."""
from backend.models import UserProfile
from backend.services import ai_engine as eng
from backend.services.weather import add_feels_like, feels_like, wind_chill_delta

from tests.test_rule_engine import CATS, WARDROBE


def test_wind_chill_matches_index_and_fades_out():
    assert wind_chill_delta(0, 3) == 0  # calm
    # JAG/TI index at 0°C, 20 km/h (damped from 25) is about -5.2°C
    assert -6 < wind_chill_delta(0, 25) < -4.5
    assert wind_chill_delta(5, 40) < wind_chill_delta(5, 15) < 0
    # fades between 10 and 20°C, gone in warm weather
    assert wind_chill_delta(10, 30) < wind_chill_delta(15, 30) < 0
    assert wind_chill_delta(20, 40) == 0 and wind_chill_delta(28, 40) == 0
    assert wind_chill_delta(-30, 200) >= -8  # capped


def test_calm_neutral_targets_are_unchanged():
    old = {"outer": 8.0, "base_with_outer": 16.0, "base_alone": 8 + 8 * 0.3, "other": 12.0}
    assert eng._temp_targets(8, 16) == old
    assert eng._weather_targets({"temp_min": 8, "temp_max": 16}, UserProfile()) == old


def test_wind_and_bias_lower_targets():
    calm = eng._temp_targets(6, 14)
    windy = eng._temp_targets(6, 14, wind_kmh=30)
    cold = eng._temp_targets(6, 14, bias=-2)
    assert windy["outer"] < calm["outer"] - 2
    # the layer under a coat is sheltered: wind doesn't touch it, bias does
    assert windy["base_with_outer"] == calm["base_with_outer"]
    assert cold["base_with_outer"] == calm["base_with_outer"] - 2
    assert all(cold[k] == calm[k] - 2 for k in calm)


def test_runs_hot_drops_the_coat_on_a_borderline_day():
    w = {"temp_min": 18, "temp_max": 26}
    assert eng._needs_outerwear(w, UserProfile(thermal_bias=0))
    assert not eng._needs_outerwear(w, UserProfile(thermal_bias=3))


def test_wind_pushes_engine_to_warmer_coat():
    def outer_lo(weather, profile):
        res = eng._rule_based_aesthetic_looks(
            WARDROBE, profile, weather, "日常通勤", "", [], False, [],
            need_outerwear=eng._needs_outerwear(weather, profile), max_looks=1)
        coats = [i for i in res[0]["garment_ids"] if CATS[i] == "outerwear"]
        return coats
    p = UserProfile(height_cm=168, body_shape="H型", skin_tone="暖调", preferred_styles=[])
    # 11~19°C calm: the trench (10~20) fits; windy and 怕冷 it should become the wool coat (0~12)
    assert outer_lo({"temp_min": 11, "temp_max": 19}, p) == [8]
    p.thermal_bias = -2
    assert outer_lo({"temp_min": 11, "temp_max": 19, "wind_kmh": 35}, p) == [7]


def test_add_feels_like_and_prompt_note():
    w = add_feels_like({"temp_min": 2, "temp_max": 9, "wind_kmh": 30}, -1.5)
    assert w["feels_min"] < 2 - 4 and w["feels_max"] < 9
    note = eng._feels_note(w, UserProfile(thermal_bias=-1.5))
    assert "体感约" in note and "风大" in note and "怕冷" in note
    assert eng._feels_note({"temp_min": 22, "temp_max": 30, "wind_kmh": 5}, UserProfile()) == ""
    assert feels_like(25, 50, 0) == 25
