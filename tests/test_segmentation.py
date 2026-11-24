"""
Segmentation regression on two reference photos (studio + flat lay).
Skipped when the ONNX models or reference photos (data/test_fixtures/) aren't present locally.
"""
import pytest

from tests.conftest import FIXTURES, MODELS

STUDIO = FIXTURES / "studio_vest_hoodie_bag.png"   # vest + hoodie, tote bag in front of trousers
FLATLAY = FIXTURES / "flatlay_jacket_tee_jeans.png"  # jacket, tee, jeans, bag, shoes on white

needs_models = pytest.mark.skipif(
    not (MODELS / "fashn_human_parser.onnx").exists() or not (MODELS / "lama_fp32.onnx").exists(),
    reason="segmentation models not downloaded",
)


@needs_models
@pytest.mark.skipif(not FLATLAY.exists(), reason="reference flat-lay photo missing")
def test_flat_lay_is_split_into_separate_items(scratch_images):
    from backend.services.image_proc import segment_outfit_photo_into_items

    res = segment_outfit_photo_into_items(FLATLAY.read_bytes(), FLATLAY.name)
    items = res["segmented_items"]
    cats = [it["category"] for it in items]
    assert len(items) >= 5, cats                    # used to be 3 (jacket+tee+bag merged)
    assert cats.count("bottoms") == 1
    assert cats.count("shoes") == 1                 # pair of shoes = one item
    for it in items:
        assert (scratch_images / it["cutout_image_path"].replace("/images/", "")).exists()


@needs_models
@pytest.mark.skipif(not STUDIO.exists(), reason="reference studio photo missing")
def test_studio_photo_completes_trousers_behind_bag(scratch_images):
    from backend.services.image_proc import segment_outfit_photo_into_items

    items = {it["part_key"]: it for it in segment_outfit_photo_into_items(STUDIO.read_bytes(), STUDIO.name)["segmented_items"]}
    assert {"upper", "pants", "bag"} <= set(items)
    assert "遮挡已补全" in items["pants"]["part_label"]
    assert items["bag"]["primary_color"] == "曜石黑"


@pytest.mark.skipif(
    not (MODELS / "mobile_sam_image_encoder.onnx").exists() or not STUDIO.exists(),
    reason="MobileSAM model or reference photo missing",
)
def test_point_click_separates_vest_from_hoodie(scratch_images):
    import shutil

    import backend.services.image_proc as ip

    shutil.copy(STUDIO, scratch_images / "originals" / STUDIO.name)
    rel = f"/images/originals/{STUDIO.name}"
    pts = [{"x": 0.62, "y": 0.45, "label": 1}, {"x": 0.34, "y": 0.47, "label": 1},
           {"x": 0.50, "y": 0.45, "label": 0}, {"x": 0.30, "y": 0.60, "label": 0}]
    vest = ip.sam_segment(rel, pts)
    whole_upper = ip.sam_segment(rel, [{"x": 0.62, "y": 0.45, "label": 1}])
    assert 0.05 < vest.mean() < whole_upper.mean()   # vest alone is smaller than vest+hoodie
    assert not vest[int(0.45 * vest.shape[0]), int(0.50 * vest.shape[1])]  # hoodie centre excluded
