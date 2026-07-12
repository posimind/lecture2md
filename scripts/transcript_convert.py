#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""자막(vtt/srt) 또는 whisper json → transcript.txt 변환.

transcript.txt 형식 (계약): 한 줄 = `[<정수 초>] <텍스트>`
- 초는 영상 절대 타임라인 (챕터 상대 아님)
- NFC 정규화 강제 (macOS NFD 이슈 방지)

사용: transcript_convert.py <입력파일> <출력파일> [--source captions|whisper-turbo]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

TS_RE = re.compile(
    r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})\s*-->\s*"
)
TAG_RE = re.compile(r"<[^>]+>")


def ts_to_sec(h, m, s, _ms) -> int:
    return int(h or 0) * 3600 + int(m) * 60 + int(s)


def parse_subtitle(path: Path) -> list[tuple[int, str]]:
    """vtt/srt 공용 파서: 큐 시작 시각 + 본문."""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    cues: list[tuple[int, str]] = []
    i = 0
    while i < len(lines):
        m = TS_RE.search(lines[i])
        if not m:
            i += 1
            continue
        t = ts_to_sec(*m.groups())
        i += 1
        body: list[str] = []
        while i < len(lines) and lines[i].strip() and not TS_RE.search(lines[i]):
            text = TAG_RE.sub("", lines[i]).strip()
            if text and not text.isdigit():
                body.append(text)
            i += 1
        if body:
            cues.append((t, " ".join(body)))
    # 자동 자막류의 연속 중복 제거
    out: list[tuple[int, str]] = []
    for t, text in cues:
        if out and out[-1][1] == text:
            continue
        out.append((t, text))
    return out


def parse_whisper_json(path: Path) -> list[tuple[int, str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        (int(seg["start"]), seg["text"].strip())
        for seg in data.get("segments", [])
        if seg.get("text", "").strip()
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--source", default=None, help="captions|whisper-turbo (meta 기록용)")
    args = ap.parse_args()

    inp, outp = Path(args.input), Path(args.output)
    if inp.suffix == ".json":
        cues = parse_whisper_json(inp)
        source = args.source or "whisper-turbo"
    elif inp.suffix in (".vtt", ".srt"):
        cues = parse_subtitle(inp)
        source = args.source or "captions"
    else:
        print(f"지원하지 않는 입력 형식: {inp.suffix}", file=sys.stderr)
        sys.exit(1)

    if not cues:
        print(f"전사 결과가 비어 있음: {inp}", file=sys.stderr)
        sys.exit(1)

    outp.parent.mkdir(parents=True, exist_ok=True)
    with open(outp, "w", encoding="utf-8") as fh:
        for t, text in cues:
            fh.write(f"[{t}] {unicodedata.normalize('NFC', text)}\n")
    meta = outp.with_suffix(".meta.json")
    meta.write_text(
        json.dumps({"source": source, "lines": len(cues), "ts_unit": "sec"}, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    print(f"{outp} ({len(cues)} lines, source={source})")


if __name__ == "__main__":
    main()
