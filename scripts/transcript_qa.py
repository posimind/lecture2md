#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml"]
# ///
"""전사 품질 게이트 — whisper 반복 루프·침묵 환각의 결정론 검출.

whisper 는 침묵·음악 구간에서 같은 짧은 문구를 무한 반복하는 루프에 빠질 수
있고 (condition_on_previous_text 가 루프를 계속 끌고 감), 그 위에서
make-notes 를 돌리면 근거 없는 노트가 "추론"으로 만들어진다. 이 게이트가
쓰레기 전사가 하류로 흘러가는 것을 막는다.

지표 (10분 윈도우 + 전체): 밀도(자/분) / 고유율 / 최빈줄 점유율.
임계치는 course.yaml verify.transcript_* (기본: 60자/분, 0.5, 0.2).

나레이션이 아예 없는 구간(영상 뒤에 붙인 원본 풀버전·음악·긴 휴식)은 재전사해도
결과가 같다 — course.yaml transcript.ignore_ranges 에 선언하면 이 게이트와
chapters/split/verify 가 그 구간을 없는 것으로 취급한다. 불량 판정 시 아래에
붙여 쓸 수 있는 ignore_ranges 후보를 함께 출력한다.

사용:
  transcript_qa.py            # 전체 영상(build/media/transcript.txt) 분석
  transcript_qa.py chN        # 챕터 전사 검사 — make-notes 진입 게이트

exit: 0 정상 / 1 일부 의심 구간(보고된 구간 제외하고 진행 가능)
      / 2 사용 불가(재전사 또는 ignore_ranges 선언 필요 — make-notes 진행 금지)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from l2m import (  # noqa: E402
    die,
    drop_ignored,
    effective_span,
    find_workspace,
    ignore_ranges,
    load_course,
    merge_ranges,
    parse_transcript,
    ranges_overlap,
    transcript_metrics,
    transcript_violations,
)

WINDOW_SEC = 600
MIN_WINDOW_SEC = 60      # 무시 구간을 뺀 길이가 이보다 짧은 윈도우는 판정하지 않음
SUGGEST_MIN_RUN = 3      # 같은 줄이 이만큼 연속되면 반복 루프로 본다
SUGGEST_MIN_SPAN = 120   # 이보다 짧은 후보 구간은 제안하지 않음
SUGGEST_SNAP = 180       # 챕터 경계·영상 끝에 이 이내로 근접하면 스냅


def hms(t: int) -> str:
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}"


def suggest_ranges(entries, t_end: int, boundaries: list[int]) -> list[list[int]]:
    """반복 루프 구간을 ignore_ranges 후보로 환산.

    같은 문구가 SUGGEST_MIN_RUN 줄 이상 연속되는 구간을 모아 병합하고,
    경계는 챕터 경계·영상 끝에 스냅한다 (사람이 그대로 붙여 넣을 값이므로
    "1211" 보다 "1188"(챕터 경계)이 읽고 검증하기 쉽다).
    """
    spans: list[list[int]] = []
    floors: dict[int, int] = {}   # 구간 시작 → 그 앞 정상 전사 줄의 시각 (침범 금지선)
    i, n = 0, len(entries)
    while i < n:
        j = i
        while j + 1 < n and entries[j + 1][1] == entries[i][1]:
            j += 1
        if j - i + 1 >= SUGGEST_MIN_RUN:
            start = entries[i][0]
            end = entries[j + 1][0] if j + 1 < n else t_end
            spans.append([start, end])
            floors[start] = entries[i - 1][0] if i else -1
        i = j + 1
    if not spans:
        return []

    merged: list[list[int]] = []
    for a, b in merge_ranges(spans):
        if merged and a - merged[-1][1] <= WINDOW_SEC // 2:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])

    out = []
    for a, b in merged:
        # 경계를 챕터 경계로 당기되 직전 정상 전사 줄은 절대 넘지 않는다 —
        # 넘으면 멀쩡한 나레이션을 "없는 내용"으로 지워 버린다.
        floor = floors.get(a, -1)
        near = [x for x in boundaries if floor < x <= a and a - x <= SUGGEST_SNAP]
        if near:
            a = max(near)
        if 0 <= t_end - b <= SUGGEST_SNAP:
            b = t_end
        if b - a >= SUGGEST_MIN_SPAN:
            out.append([a, b])
    return out


def analyze(entries, t0: int, t1: int, vcfg: dict, ranges: list) -> int:
    """윈도우 분석 + 보고. 반환값 = exit code."""
    kept = drop_ignored(entries, ranges)
    ignored_sec = ranges_overlap(t0, t1, ranges)
    if ignored_sec:
        dropped = len(entries) - len(kept)
        print(f"무시 구간 {len(ranges)}개 / {ignored_sec // 60}분 {ignored_sec % 60}초 제외"
              f" (전사 {dropped}줄) — course.yaml transcript.ignore_ranges")

    n_win = max(1, -(-(t1 - t0) // WINDOW_SEC))
    bad_windows, skipped = [], 0
    for i in range(n_win):
        ws, we = t0 + i * WINDOW_SEC, min(t0 + (i + 1) * WINDOW_SEC, t1)
        eff = effective_span(ws, we, ranges)
        if eff < MIN_WINDOW_SEC:
            skipped += 1          # 통째로 무시 구간 — 판정 대상 아님
            continue
        sub = [(t, x) for t, x in kept if ws <= t < we]
        m = transcript_metrics(sub, eff / 60)
        v = transcript_violations(m, vcfg)
        if m["lines"] < 12:
            # 소표본 윈도우(챕터 경계 꼬리 등)는 고유율·최빈줄 판정이 노이즈 —
            # 밀도만 판정 (반복 루프는 1글자 반복이라 밀도로도 잡힌다)
            v = [x for x in v if x.startswith("밀도")]
        if v:
            bad_windows.append((i, ws, we, v))

    judged = n_win - skipped
    whole_eff = effective_span(t0, t1, ranges)
    whole = transcript_metrics([(t, x) for t, x in kept if t0 <= t < t1],
                               whole_eff / 60)
    whole_v = transcript_violations(whole, vcfg)

    print(f"구간 [{hms(t0)} ~ {hms(t1)}] 전체: {whole['chars']}자 "
          f"밀도 {whole['density']:.0f}자/분, 고유율 {whole['uniqueness']:.2f}, "
          f"최빈줄 점유율 {whole['top_share']:.2f}")
    if skipped:
        print(f"판정 윈도우 {judged}/{n_win} (무시 구간으로 {skipped}개 제외)")
    if bad_windows:
        print(f"품질 의심 윈도우 {len(bad_windows)}/{max(judged, 1)}:")
        for _, ws, we, v in bad_windows:
            print(f"  ⚠ {hms(ws)} ~ {hms(we)}: {'; '.join(v)}")

    # 판정: 전체 지표 위반 또는 불량 윈도우 15% 초과 또는 3연속 → 사용 불가
    consecutive = 0
    max_consecutive = 0
    prev_i = None
    for i, *_ in bad_windows:
        consecutive = consecutive + 1 if prev_i == i - 1 else 1
        max_consecutive = max(max_consecutive, consecutive)
        prev_i = i
    if whole_eff <= 0:
        print("✗ 무시 구간을 빼면 남는 내용이 없음 — ignore_ranges 를 확인하세요")
        return 2
    if whole_v:
        print(f"✗ 전체 구간 지표 위반: {'; '.join(whole_v)}")
        return 2
    if len(bad_windows) / max(judged, 1) > 0.15 or max_consecutive >= 3:
        print(f"✗ 불량 윈도우 {len(bad_windows)}/{judged} (최장 연속 {max_consecutive}) — 사용 불가")
        return 2
    return 1 if bad_windows else 0


def report_suggestion(entries, t_end: int, ranges: list, boundaries: list[int]) -> None:
    cand = [s for s in suggest_ranges(entries, t_end, boundaries)
            if effective_span(s[0], s[1], ranges) > 0]
    if not cand:
        return
    total = sum(b - a for a, b in cand)
    print("\n반복 루프로 보이는 구간 (해당 구간에 나레이션이 없다면 재전사가 아니라 "
          f"아래를 course.yaml 에 선언하세요 — 합계 {total // 60}분 {total % 60}초):")
    print("\ntranscript:")
    print("  ignore_ranges:")
    for a, b in cand:
        print(f"    - [{a}, {b}]   # {hms(a)} ~ {hms(b)}")
    print("\n선언 후 preprocess.sh 를 다시 실행하세요 (재전사 없이 게이트만 다시 돕니다).")
    print("나레이션이 있는데 전사가 무너진 것이라면 --stage transcribe --force 로 재전사.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ch", nargs="?", help="chN (생략 시 전체 영상)")
    ap.add_argument("--workspace", "-C")
    args = ap.parse_args()

    ws = find_workspace(args.workspace)
    course = load_course(ws)
    build = Path(course["paths"]["build"])
    vcfg = course["verify"]
    ranges = ignore_ranges(course)

    info_path = build / "media" / "info.json"
    info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {}
    duration = int(info.get("duration") or 0)
    boundaries = [int(c["start_time"]) for c in (info.get("chapters") or [])]

    if args.ch:
        path = build / args.ch / "transcript.txt"
        chapters_path = build / "chapters.json"
        if not path.exists() or not chapters_path.exists():
            die(f"{path} 또는 chapters.json 없음 — 전처리를 먼저 실행하세요")
        chapters = json.loads(chapters_path.read_text(encoding="utf-8"))["chapters"]
        ch_meta = next((c for c in chapters if c["id"] == args.ch), None)
        if not ch_meta:
            die(f"{args.ch}: chapters.json 에 없는 챕터")
        t0, t1 = ch_meta["t_start"], ch_meta["t_end"]
    else:
        path = build / "media" / "transcript.txt"
        if not path.exists():
            die(f"{path} 없음 — transcribe 단계를 먼저 실행하세요")
        t0, t1 = 0, duration

    entries = parse_transcript(path)
    if not t1:
        t1 = entries[-1][0] + 10 if entries else 1

    rc = analyze(entries, t0, t1, vcfg, ranges)
    verdict = {0: "PASS", 1: "WARN — 의심 구간은 노트 생성에서 제외하고 표기",
               2: "FAIL — 재전사(preprocess.sh --stage transcribe --force) 또는 "
                  "나레이션 없는 구간이면 transcript.ignore_ranges 선언"}[rc]
    print(f"\n전사 품질: {verdict} (exit {rc})")
    if rc >= 2:
        report_suggestion(entries, t1, ranges, boundaries)
    sys.exit(rc)


if __name__ == "__main__":
    main()
