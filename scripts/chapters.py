#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml", "pymupdf", "rapidfuzz"]
# ///
"""챕터 경계 확정 — §7.2 의 3단계 폴백.

1. course.yaml chapters: 수동 목록      → 즉시 확정
   (t_start 없이 title 만 나열하면 경계는 2~4 를 따르고 제목만 고정)
2. YouTube 챕터 메타데이터(info.json)    → 즉시 확정
3. 슬라이드 pdf 목차(TOC) + 전사 유사도  → 제안(proposed) 후 사용자 확인
4. 둘 다 없으면 LLM 분할 프롬프트 생성    → 사용자/세션이 제안 작성 후 확인

확정 결과: build/chapters.json
  {"source": ..., "confirmed": true,
   "chapters": [{"id":"ch1","title":...,"t_start":0,"t_end":3600}]}

사용:
  chapters.py            # 폴백 실행. 확정 실패 시 exit 3 + 안내
  chapters.py --confirm  # build/chapters.proposed.json 을 검토 완료로 승격
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from l2m import (  # noqa: E402
    CourseError,
    chapter_settings,
    clip_span,
    die,
    find_workspace,
    ignore_ranges,
    load_course,
    merge_short_chapters,
    resolve_materials,
)


def load_info(build: Path) -> dict:
    info_path = build / "media" / "info.json"
    if not info_path.exists():
        die("build/media/info.json 없음 — fetch 단계를 먼저 실행하세요")
    return json.loads(info_path.read_text(encoding="utf-8"))


def finalize(build: Path, source: str, chapters: list[dict], duration: int,
             ranges: list | None = None, min_sec: int = 0, title: str = "",
             titles: list[str | None] | None = None) -> None:
    ranges = ranges or []
    chapters = sorted(chapters, key=lambda c: c["t_start"])
    for i, ch in enumerate(chapters):
        ch["t_end"] = chapters[i + 1]["t_start"] if i + 1 < len(chapters) else duration

    # 나레이션 없는 구간(transcript.ignore_ranges)에 걸친 챕터는 경계를 잘라내고,
    # 통째로 들어가는 챕터는 버린다 — 근거 없는 챕터 문서가 만들어지는 것을 막는다.
    kept, dropped = [], []
    for ch in chapters:
        span = clip_span(ch["t_start"], ch["t_end"], ranges)
        if span is None:
            dropped.append(ch)
            continue
        ch["t_start"], ch["t_end"] = span
        kept.append(ch)
    if dropped:
        print(f"무시 구간(transcript.ignore_ranges)에 포함된 챕터 {len(dropped)}개 제외:")
        for ch in dropped:
            print(f"    [{ch['t_start']:>6}s ~ {ch['t_end']:>6}s]  {ch['title']}")
    if not kept:
        die("모든 챕터가 무시 구간에 들어갑니다 — transcript.ignore_ranges 를 확인하세요")
    chapters = kept

    # 짧은 챕터 흡수 — 흡수된 경계는 marks 로 남아 문서 안의 H2 골격이 된다.
    merged = merge_short_chapters(chapters, min_sec)
    if len(merged) < len(chapters):
        print(f"{min_sec}초 미만 챕터 흡수 (chapter_min_sec): "
              f"{len(chapters)}개 → {len(merged)}개 — 경계는 marks 로 보존")
    chapters = merged
    # 마크 여러 개가 한 챕터로 합쳐졌으면 그 문서는 곧 영상이다 — 남은 마크 제목
    # 하나보다 영상 제목이 맞다. 사용자가 직접 챕터 하나로 선언한 경우(마크 1개)는
    # 그 제목이 의도이므로 건드리지 않는다.
    if len(chapters) == 1 and title and len(chapters[0]["marks"]) > 1:
        chapters[0]["title"] = title

    # course.yaml chapters: [{title}, …] — 경계는 자동 결과 그대로, 제목만 사용자가
    # 고정한다. 자동 규칙은 마크 이름 중에서만 고를 수 있어 문서 전체를 대표하는
    # 제목을 만들지 못한다. 제안 파일을 고쳐 --confirm 하는 길은 chapters 단계가
    # 다시 돌면(--force·전사 변경) 되돌아가지만, course.yaml 은 매번 다시 적용된다.
    if titles is not None:
        if len(titles) != len(chapters):
            print(f"자동 확정 결과 ({source}): {len(chapters)}개")
            for i, ch in enumerate(chapters):
                print(f"    ch{i + 1}  [{ch['t_start']:>6}s ~ {ch['t_end']:>6}s]  {ch['title']}")
            die(f"course.yaml chapters: 제목 {len(titles)}개 ≠ 확정된 챕터 {len(chapters)}개 — "
                "경계(YouTube 챕터·chapter_min_sec·ignore_ranges)가 바뀌었거나 목록이 "
                "틀렸습니다. 위 목록 순서대로 제목을 다시 적으세요 (자동 제목을 둘 자리는 title: ~)")
        fixed = 0
        for ch, t in zip(chapters, titles):
            if t and t != ch["title"]:
                ch["title"] = t
                fixed += 1
        if any(titles):
            source += "+titles"
            print(f"course.yaml chapters: 제목 고정 {sum(1 for t in titles if t)}개 적용 "
                  f"(자동 제목과 다른 것 {fixed}개)")

    for i, ch in enumerate(chapters):
        ch["id"] = f"ch{i + 1}"
    out = {"source": source, "confirmed": True, "chapters": chapters}
    (build / "chapters.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"챕터 확정 ({source}): {len(chapters)}개 → {build / 'chapters.json'}")
    for ch in chapters:
        n = len(ch.get("marks") or [])
        extra = f"  (마크 {n}개)" if n > 1 else ""
        print(f"  {ch['id']:>5}  [{ch['t_start']:>6}s ~ {ch['t_end']:>6}s]  {ch['title']}{extra}")


def chapter_config(course: dict) -> tuple[list[dict] | None, list[str | None] | None]:
    """course.yaml chapters: → (수동 경계 | None, 제목 고정 | None)."""
    try:
        return chapter_settings(course.get("chapters"))
    except CourseError as e:
        die(f"course.yaml {e}")


def from_youtube(info: dict) -> list[dict] | None:
    yt = info.get("chapters")
    if not yt:
        return None
    return [{"title": c["title"], "t_start": int(c["start_time"])} for c in yt]


def normalize(text: str) -> str:
    return re.sub(r"[^0-9a-z가-힣 ]+", " ", text.lower()).strip()


def from_pdf_toc(ws: Path, course: dict, build: Path) -> list[dict] | None:
    """pdf 목차 최상위 항목을 전사와 fuzzy 매칭해 경계 후보 추정 (제안 전용)."""
    import fitz  # pymupdf
    from rapidfuzz import fuzz

    pdfs = [
        m["file"]
        for m in resolve_materials(ws, course, None, "reference")
        if m["kind"] == "pdf"
    ]
    toc_entries: list[str] = []
    for p in dict.fromkeys(pdfs):
        with fitz.open(p) as doc:
            toc_entries += [title for lvl, title, _page in doc.get_toc() if lvl == 1]
    if not toc_entries:
        return None

    transcript = build / "media" / "transcript.txt"
    if not transcript.exists():
        die("transcript.txt 없음 — transcribe 단계를 먼저 실행하세요")
    lines = []
    for line in transcript.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\[(\d+)\] (.*)", line)
        if m:
            lines.append((int(m.group(1)), normalize(m.group(2))))

    proposals = []
    cursor = 0  # 단조성: 챕터는 순방향 진행
    for title in toc_entries:
        target = normalize(title)
        best_t, best_score = None, 0.0
        for i in range(cursor, len(lines)):
            window = " ".join(text for _, text in lines[i : i + 5])
            score = fuzz.token_set_ratio(target, window) / 100
            if score > best_score:
                best_score, best_t = score, lines[i][0]
                best_idx = i
        proposals.append(
            {"title": title, "t_start": best_t if best_score >= 0.5 else None,
             "match_score": round(best_score, 2)}
        )
        if best_score >= 0.5:
            cursor = best_idx
    return proposals


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", "-C")
    ap.add_argument("--confirm", action="store_true",
                    help="chapters.proposed.json 을 확정본으로 승격")
    args = ap.parse_args()

    ws = find_workspace(args.workspace)
    course = load_course(ws)
    build = Path(course["paths"]["build"])
    build.mkdir(parents=True, exist_ok=True)
    proposed_path = build / "chapters.proposed.json"

    info = load_info(build)
    duration = int(info.get("duration") or 0)
    ranges = ignore_ranges(course)
    min_sec = course["chapter_min_sec"]
    title = course.get("title") or info.get("title") or ""
    manual, titles = chapter_config(course)

    if args.confirm:
        if not proposed_path.exists():
            die(f"{proposed_path} 없음 — 확정할 제안이 없습니다")
        prop = json.loads(proposed_path.read_text(encoding="utf-8"))
        bad = [c for c in prop["chapters"] if c.get("t_start") is None]
        if bad:
            die(f"t_start 가 비어 있는 챕터 {len(bad)}개 — 제안 파일을 편집해 채우세요")
        finalize(build, prop["source"] + "+confirmed", prop["chapters"], duration, ranges,
                 min_sec, title, titles)
        return

    # 1) 수동 지정 최우선 (경계까지 — 제목만 고정한 목록은 2~4 의 결과에 적용)
    if manual:
        finalize(build, "manual", manual, duration, ranges, min_sec, title)
        return

    # 2) YouTube 챕터 메타데이터 → 그대로 사용
    yt = from_youtube(info)
    if yt:
        finalize(build, "youtube", yt, duration, ranges, min_sec, title, titles)
        return

    # 3) pdf 목차 + 전사 매칭 → 제안 (자동 확정 금지)
    toc = from_pdf_toc(ws, course, build)
    if toc:
        proposed_path.write_text(
            json.dumps({"source": "toc", "confirmed": False, "chapters": toc},
                       ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"챕터 제안 생성: {proposed_path}")
        print("→ t_start(초)·제목을 검토/수정한 뒤 다음으로 확정하세요:")
        print("   preprocess.sh chapters --confirm")
        sys.exit(3)

    # 4) LLM 분할 프롬프트 생성 (사용자 확정 필수)
    prompt_path = build / "chapters.llm-prompt.md"
    prompt_path.write_text(
        f"""# 챕터 분할 제안 요청

`{build / 'media' / 'transcript.txt'}` 전사를 30분 윈도우로 훑으며 주제 전환
지점을 찾아, 아래 JSON 을 `{proposed_path}` 에 작성하라.

```json
{{"source": "llm", "confirmed": false,
 "chapters": [{{"title": "<주제>", "t_start": <정수 초>}}]}}
```

규칙: t_start 는 오름차순, 첫 챕터는 t_start=0.
챕터 하나 = 문서 하나다 — 그 구간만으로 읽을 만한 문서가 되는 크기로 나눈다
(장시간 강의는 30~90분, 30분 안팎의 콘텐츠 영상은 나누지 말고 1개).
작성 후 사용자는 검토를 거쳐 `preprocess.sh chapters --confirm` 으로 확정한다.
""",
        encoding="utf-8",
    )
    print(f"자동 챕터 결정 불가 (YouTube 챕터/pdf 목차 없음)")
    print(f"→ LLM 분할 프롬프트 생성: {prompt_path}")
    print(f"   Claude Code 세션에서 프롬프트를 실행해 {proposed_path} 를 만들고,")
    print("   검토 후 preprocess.sh chapters --confirm 으로 확정하세요.")
    sys.exit(3)


if __name__ == "__main__":
    main()
