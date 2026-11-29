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
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from l2m import (  # noqa: E402
    chapter_marks,
    frame_kind,
    die,
    distinctive_ocr,
    find_workspace,
    load_course,
    norm_text,
    parse_transcript,
    slugify,
    ubiquitous_lines,
)

MANIFEST_SCHEMA = 1
SUBTITLE_WINDOW_SEC = 12  # 프레임 시각 ±이 범위의 전사를 화면 자막 대조 창으로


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

    entries = parse_transcript(transcript)

    frames_json = ch_dir / "frames.json"
    align = {}
    align_json = ch_dir / "align.json"
    if align_json.exists():
        align = json.loads(align_json.read_text(encoding="utf-8"))
    aligned_frames = align.get("frames", {})

    raw = [f for f in json.loads(frames_json.read_text(encoding="utf-8"))
           if not f.get("dup_of")] if frames_json.exists() else []
    # dup_of: OCR 텍스트가 직전 프레임과 같음 (ocr_frames 가 표시) — 계약에서 제외

    # 1차: OCR 원문을 모아 "챕터 내내 찍히는 줄"(채널 워터마크·고정 UI)을 찾는다.
    ocr_paths = [ch_dir / f"frames_ocr/{Path(f['file']).stem}.txt" for f in raw]
    ocr_texts = [p.read_text(encoding="utf-8") if p.exists() else None for p in ocr_paths]
    triage = course["capture"]["frame_triage"] == "auto"
    common = ubiquitous_lines(ocr_texts) if triage else set()

    frames_meta = []
    for f, ocr_path, ocr_text in zip(raw, ocr_paths, ocr_texts):
        a = aligned_frames.get(f["file"]) or {}
        # 화면에 박힌 자막은 그 시점 전사와 같은 말이다 — 대조 창을 만들어 걷어낸다
        window = norm_text(" ".join(
            x for t, x in entries
            if f["t"] - SUBTITLE_WINDOW_SEC <= t <= f["t"] + SUBTITLE_WINDOW_SEC))
        own = distinctive_ocr(ocr_text, common, window) if triage else ocr_text
        # 캡처 도구가 kind 를 주면 존중, 아니면 결정론 1차 분류
        # (slide=pdf 정렬 / code=OCR 코드 토큰 / footage=화면 고유 텍스트 없음 / unknown=열람 후보)
        kind = f.get("kind")
        if not kind or kind == "unknown":
            kind = frame_kind(ocr_text, own, a.get("page"),
                              ocr_available=ocr_path.exists(),
                              allow_footage=triage)
        frames_meta.append({
            "file": f["file"],
            "t": f["t"],
            "kind": kind,
            "ocr": f"frames_ocr/{ocr_path.stem}.txt" if ocr_path.exists() else None,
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

    # 문서 파일명 {slug}. merge 의 기본은 첫 섹션 슬러그지만, 마크 여러 개가 합쳐진
    # 챕터의 첫 섹션은 첫 마크일 뿐이다 — 챕터 제목(전체가 한 챕터면 영상 제목)으로.
    # 섹션 슬러그와 달리 LLM 이 쓴 헤더가 아니라 chapters.json 에서 오므로 보존하지
    # 않고 매번 다시 계산한다(챕터를 다시 정하면 이름도 따라가야 한다).
    # 단일 마크 챕터는 null — 기존 강의 docs 파일명이 바뀌지 않게.
    marks = chapter_marks(ch_meta)
    doc_slug = slugify(ch_meta["title"]) if len(marks) > 1 else None

    return {
        "schema": MANIFEST_SCHEMA,
        # 챕터 제목 (chapters.json). doc_slug 가 있는 챕터는 문서 H1 이 이 값이다 —
        # 파일명과 H1 이 같은 근거에서 나와야 둘이 어긋나지 않는다.
        "title": ch_meta["title"],
        "video": {
            "index": 1,
            "id": video_id,
            "t_start": ch_meta["t_start"],
            "t_end": ch_meta["t_end"],
        },
        "transcript": {"path": "transcript.txt", "ts_unit": "sec", "source": source},
        # chapter_marks: 이 챕터에 흡수된 원래 챕터 경계 (문서 안 H2 골격)
        "chapter_marks": marks,
        "doc_slug": doc_slug,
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
        kinds = Counter(f["kind"] for f in manifest["frames"])
        print(f"{ch_meta['id']}: frames={len(manifest['frames'])} "
              f"({', '.join(f'{k}={n}' for k, n in sorted(kinds.items())) or '-'}) "
              f"marks={len(manifest['chapter_marks'])} "
              f"timeline={len(manifest['slide_timeline'])} → {out}")


if __name__ == "__main__":
    main()
