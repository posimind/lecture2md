#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml", "pymupdf", "rapidfuzz"]
# ///
"""슬라이드↔타임라인 정렬 (§4.3, 핵심 명세).

"pdf 몇 페이지가 영상 몇 초 구간인가"를 확정해 build/chN/align.json 에 기록.

방법:
  1. pymupdf 로 pdf 페이지별 텍스트 추출·정규화
  2. 프레임 OCR 텍스트와 토큰 유사도 매칭(rapidfuzz)
  3. 시간 순서 단조성 제약 DP 로 오매칭 억제 (슬라이드는 대체로 순방향 진행)
  4. 임계치(기본 0.55) 미달 프레임·미등장 페이지는 unaligned 로 보고

출력 계약: build/chN/align.json
  {"frames": {"frames/0001.jpg": {"pdf": "...", "page": 12, "score": 0.91}},
   "slide_timeline": [{"pdf": ..., "page": ..., "t_first": ..., "t_last": ..., "score": ...}],
   "unaligned": {"frames": [...], "pdf_pages": [...]}}

사용: align_slides.py [chN ...] [--threshold 0.55]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from l2m import find_workspace, load_course, resolve_materials  # noqa: E402


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFC", text.lower())
    return re.sub(r"[^0-9a-z가-힣 ]+", " ", t).strip()


def pdf_pages(pdf_path: str) -> list[str]:
    import fitz

    with fitz.open(pdf_path) as doc:
        return [normalize(page.get_text()) for page in doc]


def align_chapter(ws: Path, course: dict, ch: str, threshold: float) -> dict:
    from rapidfuzz import fuzz

    build = Path(course["paths"]["build"])
    ch_dir = build / ch
    frames_json = ch_dir / "frames.json"
    result = {"frames": {}, "slide_timeline": [], "unaligned": {"frames": [], "pdf_pages": []}}

    frames = (
        json.loads(frames_json.read_text(encoding="utf-8")) if frames_json.exists() else []
    )
    # 이 챕터에 매핑된 참조 pdf (by_toc 는 챕터 미배정이므로 항상 후보에 포함)
    pdfs = []
    for m in resolve_materials(ws, course, ch, "reference"):
        if m["kind"] == "pdf":
            pdfs.append(m)
    if not frames or not pdfs:
        return result

    # 전역 페이지 목록: (pdf경로, 페이지번호(1-기반), 정규화 텍스트)
    pages: list[tuple[str, int, str]] = []
    explicit_pdfs = set()  # 이 챕터에 명시 매핑된 pdf → 미등장 페이지 전수 보고 대상
    for m in sorted(pdfs, key=lambda x: x["file"]):
        src = Path(m["file"])
        rel = src.relative_to(ws).as_posix() if src.is_relative_to(ws) else str(src)
        if m["chapter"] == ch:
            explicit_pdfs.add(rel)
        for i, text in enumerate(pdf_pages(m["file"]), 1):
            pages.append((rel, i, text))

    frames = sorted(frames, key=lambda f: f["t"])
    ocr_texts = []
    for f in frames:
        ocr_path = ch_dir / "frames_ocr" / (Path(f["file"]).stem + ".txt")
        ocr_texts.append(
            normalize(ocr_path.read_text(encoding="utf-8")) if ocr_path.exists() else ""
        )

    F, P = len(frames), len(pages)
    score = [
        [
            (fuzz.token_set_ratio(ocr, pg[2]) / 100 if ocr and pg[2] else 0.0)
            for pg in pages
        ]
        for ocr in ocr_texts
    ]

    # 단조성 DP: dp[i][j] = 프레임 0..i-1, 배정 페이지 인덱스 ≤ j-1 에서의 최대 점수 합
    NEG = float("-inf")
    dp = [[0.0] * (P + 1) for _ in range(F + 1)]
    choice = [[0] * (P + 1) for _ in range(F + 1)]  # 0=skip frame, 1=use page j-1, 2=from j-1
    for i in range(1, F + 1):
        for j in range(P + 1):
            best, c = dp[i - 1][j], 0  # 프레임 i-1 미배정
            if j > 0:
                if dp[i][j - 1] > best:
                    best, c = dp[i][j - 1], 2
                s = score[i - 1][j - 1]
                if s >= threshold and dp[i - 1][j] + s > best:
                    best, c = dp[i - 1][j] + s, 1
            dp[i][j], choice[i][j] = best, c

    # 역추적
    assign: dict[int, int] = {}
    i, j = F, P
    while i > 0 and j >= 0:
        c = choice[i][j]
        if c == 2:
            j -= 1
        elif c == 1:
            assign[i - 1] = j - 1
            i -= 1
        else:
            i -= 1

    used_pages: set[int] = set()
    timeline: dict[tuple[str, int], dict] = {}
    for fi, f in enumerate(frames):
        pi = assign.get(fi)
        if pi is None:
            result["unaligned"]["frames"].append(f["file"])
            continue
        pdf_rel, page_no, _ = pages[pi]
        used_pages.add(pi)
        result["frames"][f["file"]] = {
            "pdf": pdf_rel,
            "page": page_no,
            "score": round(score[fi][pi], 2),
        }
        key = (pdf_rel, page_no)
        ent = timeline.setdefault(
            key,
            {"pdf": pdf_rel, "page": page_no, "t_first": f["t"], "t_last": f["t"], "score": 0.0},
        )
        ent["t_first"] = min(ent["t_first"], f["t"])
        ent["t_last"] = max(ent["t_last"], f["t"])
        ent["score"] = max(ent["score"], round(score[fi][pi], 2))
    result["slide_timeline"] = sorted(timeline.values(), key=lambda e: e["t_first"])

    # 미등장 페이지 보고: 챕터에 명시 매핑된 pdf 는 전수, by_toc 공용 pdf 는
    # 이 챕터에서 실제 사용된 페이지 범위 내부의 공백만 (타 챕터 페이지 소음 방지)
    used_by_pdf: dict[str, set[int]] = {}
    for pi in used_pages:
        pdf_rel, page_no, _ = pages[pi]
        used_by_pdf.setdefault(pdf_rel, set()).add(page_no)
    all_by_pdf: dict[str, set[int]] = {}
    for pdf_rel, page_no, _ in pages:
        all_by_pdf.setdefault(pdf_rel, set()).add(page_no)
    for pdf_rel, all_pages in all_by_pdf.items():
        used = used_by_pdf.get(pdf_rel, set())
        if pdf_rel in explicit_pdfs:
            missing = sorted(all_pages - used)
        elif used:
            missing = sorted(p for p in range(min(used), max(used) + 1) if p not in used)
        else:
            missing = []
        result["unaligned"]["pdf_pages"] += [{"pdf": pdf_rel, "page": p} for p in missing]
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("chapters", nargs="*", help="chN ... (생략 시 전체)")
    ap.add_argument("--threshold", type=float, default=0.55)
    ap.add_argument("--workspace", "-C")
    args = ap.parse_args()

    ws = find_workspace(args.workspace)
    course = load_course(ws)
    build = Path(course["paths"]["build"])
    chapters = args.chapters or sorted(
        d.name for d in build.glob("ch*") if d.is_dir()
    )
    for ch in chapters:
        res = align_chapter(ws, course, ch, args.threshold)
        out = build / ch / "align.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        n_un = len(res["unaligned"]["frames"])
        print(
            f"{ch}: 프레임 {len(res['frames'])}개 정렬, 타임라인 {len(res['slide_timeline'])}구간, "
            f"미정렬 프레임 {n_un} → {out}"
        )


if __name__ == "__main__":
    main()
