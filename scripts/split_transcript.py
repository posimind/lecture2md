#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml"]
# ///
"""build/media/transcript.txt 를 확정 챕터 경계로 분할 → build/chN/transcript.txt

타임스탬프는 영상 절대 초를 유지한다 (앵커 t 와 동일 좌표계).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from l2m import find_workspace, load_course, die  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", "-C")
    args = ap.parse_args()

    ws = find_workspace(args.workspace)
    course = load_course(ws)
    build = Path(course["paths"]["build"])

    chapters_path = build / "chapters.json"
    transcript_path = build / "media" / "transcript.txt"
    if not chapters_path.exists():
        die("chapters.json 없음 — chapters 단계를 먼저 실행하세요")
    if not transcript_path.exists():
        die("transcript.txt 없음 — transcribe 단계를 먼저 실행하세요")

    chapters = json.loads(chapters_path.read_text(encoding="utf-8"))["chapters"]
    lines = []
    for line in transcript_path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\[(\d+)\] ", line)
        if m:
            lines.append((int(m.group(1)), line))

    for ch in chapters:
        seg = [l for t, l in lines if ch["t_start"] <= t < ch["t_end"]]
        out = build / ch["id"] / "transcript.txt"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(seg) + "\n", encoding="utf-8")
        print(f"{ch['id']}: {len(seg)} lines → {out}")


if __name__ == "__main__":
    main()
