"""Pixel colour extraction and vision-model colour review."""
import numpy as np
from PIL import Image

from backend.services.ai_engine import _review_color_with_vision
from backend.services.image_proc import extract_garment_colors, match_fashion_color


def _rgba(h=200, w=160):
    return np.zeros((h, w, 4), dtype=np.uint8)


def test_black_bag_with_white_strap_hole_is_black():
    # regression: the old "brighter half" median called this bag 云朵纯白
    a = _rgba()
    a[20:190, 10:150] = (30, 30, 32, 255)          # black leather body
    a[30:90, 50:110] = (250, 250, 250, 255)        # un-cut white backdrop inside the strap
    a[40:50, 20:140] = (200, 200, 200, 255)        # specular highlight
    c = extract_garment_colors(Image.fromarray(a))
    assert c["primary_color"] == "曜石黑"


def test_white_sneaker_with_gum_sole_is_white():
    a = _rgba()
    a[20:150, 10:150] = (244, 245, 247, 255)
    a[150:190, 10:150] = (156, 96, 60, 255)
    c = extract_garment_colors(Image.fromarray(a))
    assert c["primary_color"] in ("云朵纯白", "燕麦米白")


def test_low_saturation_mid_tone_is_grey_not_sage():
    assert match_fashion_color((151, 162, 171))[0] == "高级中灰"


def test_pale_blue_reads_as_blue():
    assert match_fashion_color((158, 173, 186))[0] == "雾霾浅蓝"


def test_review_overrides_pale_cast_with_vision_colour():
    r = _review_color_with_vision({"primary_color": "薰衣草灰紫", "primary_color_hex": "#C8C0D8"}, "白色")
    assert r and r["primary_color"] == "云朵纯白" and r["color_source"] == "vision_review"


def test_review_keeps_saturated_pixel_colour():
    # a clearly blue garment under normal light: don't trust a contradicting model
    assert _review_color_with_vision({"primary_color": "复古丹宁蓝", "primary_color_hex": "#3050A0"}, "黑色") is None


def test_review_ignores_shade_disagreements():
    assert _review_color_with_vision({"primary_color": "燕麦米白", "primary_color_hex": "#EEE9E0"}, "米色") is None


def test_review_trusts_vision_in_dark_scenes():
    r = _review_color_with_vision(
        {"primary_color": "复古丹宁蓝", "primary_color_hex": "#3050A0", "scene_dark": True}, "黑色"
    )
    assert r and r["primary_color"] == "曜石黑"
