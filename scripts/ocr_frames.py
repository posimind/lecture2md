#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "pyyaml",
#   "pillow",
#   "ocrmac; sys_platform == 'darwin'",
#   "pytesseract; sys_platform != 'darwin'",
# ]
# ///
"""챕터별 프레임 OCR: build/chN/frames/*.jpg → build/chN/frames_ocr/*.txt

macOS 는 Apple Vision(ocrmac), 그 외는 tesseract 폴백.
이미 결과가 있는 프레임은 건너뛴다(멱등).

OCR 뒤 챕터 frames.json 을 다시 써서, 직전 채택 프레임과 OCR 텍스트가 거의 같은
프레임에 `dup_of` 를 표시한다 (capture.ocr_dedup_ratio, 기본 0.97). 주기 샘플링
캡처의 중복은 여기서 걸러지고, build_manifest 는 dup_of 프레임을 싣지 않는다.
"""
from __future__ import annotations

import argparse
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from l2m import find_workspace, load_course, die, ocr_dedup  # noqa: E402

# course.yaml language 는 whisper --language 용 ISO 639-1 코드(en, ko …)다.
# Apple Vision 은 BCP-47 로케일(en-US, ko-KR …)만 받아 그대로 넘기면 ValueError.
VISION_LOCALES = {
    "ko": "ko-KR", "en": "en-US", "ja": "ja-JP", "zh": "zh-Hans",
    "fr": "fr-FR", "de": "de-DE", "es": "es-ES", "it": "it-IT",
    "pt": "pt-BR", "ru": "ru-RU",
}


def ocr_languages(lang: str) -> list[str]:
    """OCR 언어 우선순위 — 강좌 언어 + 영어(코드·UI 화면용), 중복 없이."""
    primary = lang if "-" in lang else VISION_LOCALES.get(lang)
    if primary is None:
        print(f"경고: OCR 로케일을 모르는 language '{lang}' — en-US 로만 인식",
              file=sys.stderr)
        primary = "en-US"
    return list(dict.fromkeys([primary, "en-US"]))


def make_ocr(languages: list[str]):
    try:
        from ocrmac import ocrmac  # Apple Vision

        def run(img: Path) -> str:
            res = ocrmac.OCR(str(img), language_preference=languages).recognize()
            return "\n".join(text for text, _conf, _bbox in res)

        return run, "apple-vision"
    except ImportError:
        pass
    try:
        import pytesseract
        from PIL import Image

        lang = "+".join("kor" if l.startswith("ko") else "eng" for l in languages)

        def run(img: Path) -> str:
            return pytesseract.image_to_string(Image.open(img), lang=lang)

        return run, "tesseract"
    except ImportError:
        die("OCR 엔진 없음 — macOS: ocrmac / 기타: tesseract 를 설치하세요")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("chapters", nargs="*", help="chN ... (생략 시 전체)")
    ap.add_argument("--workspace", "-C")
    args = ap.parse_args()

    ws = find_workspace(args.workspace)
    course = load_course(ws)
    build = Path(course["paths"]["build"])
    ocr, engine = make_ocr(ocr_languages(course.get("language", "ko")))

    ch_dirs = (
        [build / c for c in args.chapters]
        if args.chapters
        else sorted(d for d in build.glob("ch*") if d.is_dir())
    )
    total = skipped = 0
    for ch_dir in ch_dirs:
        frames = sorted((ch_dir / "frames").glob("*.jpg"))
        out_dir = ch_dir / "frames_ocr"
        out_dir.mkdir(parents=True, exist_ok=True)
        for f in frames:
            out = out_dir / (f.stem + ".txt")
            if out.exists() and out.stat().st_mtime >= f.stat().st_mtime:
                skipped += 1
                continue
            text = unicodedata.normalize("NFC", ocr(f))
            out.write_text(text, encoding="utf-8")
            total += 1
        n_dup = mark_duplicates(ch_dir, course["capture"].get("ocr_dedup_ratio", 0.97))
        print(f"{ch_dir.name}: {len(frames)} frames (신규 OCR {total}, 스킵 {skipped}, OCR 중복 {n_dup})")
    print(f"engine={engine}")


def mark_duplicates(ch_dir: Path, ratio: float) -> int:
    """frames.json 에 dup_of 표시 (OCR 텍스트 유사도). 반환: 중복 수."""
    import json

    fj = ch_dir / "frames.json"
    if not fj.exists():
        return 0
    frames = json.loads(fj.read_text(encoding="utf-8"))
    texts = {}
    for f in frames:
        p = ch_dir / "frames_ocr" / (Path(f["file"]).stem + ".txt")
        if p.exists():
            texts[f["file"]] = p.read_text(encoding="utf-8", errors="replace")
    marked = ocr_dedup(frames, texts, ratio)
    fj.write_text(json.dumps(marked, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return sum(1 for f in marked if f.get("dup_of"))


if __name__ == "__main__":
    main()
