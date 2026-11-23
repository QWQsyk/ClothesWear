from __future__ import annotations

import sys
from pathlib import Path
import httpx

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "data" / "models"
MODELS_DIR.mkdir(parents=True, exist_ok=True)

MODEL_SOURCES = {
    "fashn_human_parser.onnx": [
        "https://hf-mirror.com/faisal-shohag/fashn-human-parser-onnx/resolve/main/onnx/model_quantized.onnx",
        "https://huggingface.co/faisal-shohag/fashn-human-parser-onnx/resolve/main/onnx/model_quantized.onnx",
        "https://hf-mirror.com/faisal-shohag/fashn-human-parser-onnx/resolve/main/onnx/model_fp16.onnx",
        "https://huggingface.co/faisal-shohag/fashn-human-parser-onnx/resolve/main/onnx/model_fp16.onnx",
    ],
    "lama_fp32.onnx": [
        "https://hf-mirror.com/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx",
        "https://huggingface.co/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx",
    ],
    "segformer_b2_clothes.onnx": [
        "https://hf-mirror.com/Xenova/segformer_b2_clothes/resolve/main/onnx/model_quantized.onnx",
        "https://huggingface.co/Xenova/segformer_b2_clothes/resolve/main/onnx/model_quantized.onnx",
    ],
    # MobileSAM (point-prompt segmentation for manual garment picking)
    "mobile_sam_image_encoder.onnx": [
        "https://hf-mirror.com/Acly/MobileSAM/resolve/main/mobile_sam_image_encoder.onnx",
        "https://huggingface.co/Acly/MobileSAM/resolve/main/mobile_sam_image_encoder.onnx",
    ],
    "sam_mask_decoder_multi.onnx": [
        "https://hf-mirror.com/Acly/MobileSAM/resolve/main/sam_mask_decoder_multi.onnx",
        "https://huggingface.co/Acly/MobileSAM/resolve/main/sam_mask_decoder_multi.onnx",
    ],
    "u2netp.onnx": [
        "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx",
    ],
}


def download_file(urls: list[str], dest: Path) -> bool:
    if dest.exists() and dest.stat().st_size > 1_000_000:
        print(f"[OK] {dest.name} already exists ({dest.stat().st_size / 1e6:.1f} MB)")
        return True

    for url in urls:
        print(f"Trying to download {dest.name} from {url} ...")
        try:
            with httpx.Client(follow_redirects=True, timeout=120.0) as client:
                with client.stream("GET", url) as resp:
                    if resp.status_code != 200:
                        print(f"  HTTP {resp.status_code}, trying next mirror...")
                        continue
                    tmp = dest.with_suffix(".tmp")
                    downloaded = 0
                    with open(tmp, "wb") as f:
                        for chunk in resp.iter_bytes(chunk_size=262144):
                            f.write(chunk)
                            downloaded += len(chunk)
                    if downloaded > 1_000_000:
                        tmp.rename(dest)
                        print(f"[SUCCESS] Downloaded {dest.name} ({downloaded / 1e6:.1f} MB)")
                        return True
        except Exception as e:
            print(f"  Failed ({e}), trying next mirror...")
    return False


def ensure_models() -> dict[str, bool]:
    results = {}
    for fname, urls in MODEL_SOURCES.items():
        results[fname] = download_file(urls, MODELS_DIR / fname)
    return results


if __name__ == "__main__":
    res = ensure_models()
    print("Model download summary:", res)
    if not any(res.values()):
        sys.exit(1)
