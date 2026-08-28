#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml"]
# ///
"""챕터별 manifest.json 생성 (§4.2 — 전처리↔커맨드 유일 계약, schema 1).

transcript / frames / align 산출물을 취합한다. 기존 manifest 의 sections
(고정 슬러그)는 보존한다 — 재실행해도 문서 간 링크가 깨지지 않는다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from l2m import classify_frame_kind, find_workspace, load_course, die  # noqa: E402

MANIFEST_SCHEMA = 1


def build_one(course: dict, ch_meta: dict, video_id: str) -> dict:
    build = Path(course["paths"]["build"])
    ch = ch_meta["id"]
    ch_dir = build / ch

    transcript = ch_dir / "transcript.txt"
    if not transcript.exists():
        die(f"{transcript} 없음 — split 단계를 먼저 실행하세요")
    meta_path = build / "media" / "transcript.meta.json"
    source = "unknown"
    if meta_path.exists():
        source = json.loads(meta_path.read_text(encoding="utf-8")).get("source", "unknown")

    frames_meta = []
    frames_json = ch_dir / "frames.json"
    align = {}
    align_json = ch_dir / "align.json"
    if align_json.exists():
        align = json.loads(align_json.read_text(encoding="utf-8"))
    aligned_frames = align.get("frames", {})
    if frames_json.exists():
        for f in json.loads(frames_json.read_text(encoding="utf-8")):
            if f.get("dup_of"):
                continue  # OCR 텍스트가 직전 프레임과 같음 (ocr_frames 가 표시) — 계약에서 제외
            ocr_rel = f"frames_ocr/{Path(f['file']).stem}.txt"
            ocr_path = ch_dir / ocr_rel
            a = aligned_frames.get(f["file"]) or {}
            # 캡처 도구가 kind 를 주면 존중, 아니면 결정론 1차 분류
            # (slide=pdf 정렬 / code=OCR 코드 토큰 / unknown=열람 후보)
            kind = f.get("kind")
            if not kind or kind == "unknown":
                ocr_text = ocr_path.read_text(encoding="utf-8") if ocr_path.exists() else None
                kind = classify_frame_kind(ocr_text, a.get("page"))
            frames_meta.append({
                "file": f["file"],
                "t": f["t"],
                "kind": kind,
                "ocr": ocr_rel if ocr_path.exists() else None,
                "pdf": a.get("pdf"),
                "pdf_page": a.get("page"),
            })

    manifest_path = ch_dir / "manifest.json"
    sections = []
    if manifest_path.exists():
        try:
            sections = json.loads(manifest_path.read_text(encoding="utf-8")).get("sections", [])
        except json.JSONDecodeError:
            pass

    return {
        "schema": MANIFEST_SCHEMA,
        "video": {
            "index": 1,
            "id": video_id,
            "t_start": ch_meta["t_start"],
            "t_end": ch_meta["t_end"],
        },
        "transcript": {"path": "transcript.txt", "ts_unit": "sec", "source": source},
        "frames": frames_meta,
        "slide_timeline": align.get("slide_timeline", []),
        "unaligned": align.get("unaligned", {"frames": [], "pdf_pages": []}),
        "sections": sections,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("chapters", nargs="*", help="chN ... (생략 시 전체)")
    ap.add_argument("--workspace", "-C")
    args = ap.parse_args()

    ws = find_workspace(args.workspace)
    course = load_course(ws)
    build = Path(course["paths"]["build"])

    chapters_path = build / "chapters.json"
    info_path = build / "media" / "info.json"
    if not chapters_path.exists():
        die("chapters.json 없음 — chapters 단계를 먼저 실행하세요")
    chapters = json.loads(chapters_path.read_text(encoding="utf-8"))["chapters"]
    video_id = ""
    if info_path.exists():
        video_id = json.loads(info_path.read_text(encoding="utf-8")).get("id", "")

    targets = set(args.chapters) if args.chapters else None
    for ch_meta in chapters:
        if targets and ch_meta["id"] not in targets:
            continue
        manifest = build_one(course, ch_meta, video_id)
        out = build / ch_meta["id"] / "manifest.json"
        out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
        print(f"{ch_meta['id']}: frames={len(manifest['frames'])} "
              f"timeline={len(manifest['slide_timeline'])} → {out}")


if __name__ == "__main__":
    main()
