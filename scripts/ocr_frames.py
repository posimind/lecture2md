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
"""
from __future__ import annotations

import argparse
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from l2m import find_workspace, load_course, die  # noqa: E402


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
    lang = course.get("language", "ko")
    languages = ["ko-KR", "en-US"] if lang == "ko" else [f"{lang}", "en-US"]

    ocr, engine = make_ocr(languages)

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
        print(f"{ch_dir.name}: {len(frames)} frames (신규 OCR {total}, 스킵 {skipped})")
    print(f"engine={engine}")


if __name__ == "__main__":
    main()
