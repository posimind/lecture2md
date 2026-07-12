#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml"]
# ///
"""캡처된 전역 프레임을 챕터별 디렉토리로 분배.

build/frames.json (+frames_raw/) → build/chN/frames/NNNN.jpg + build/chN/frames.json
manifest 가 소비하는 챕터 단위 계약을 만든다. 하드링크로 복사 비용 회피.
"""
from __future__ import annotations

import argparse
import json
import os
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

    frames_path = build / "frames.json"
    chapters_path = build / "chapters.json"
    if not frames_path.exists():
        die("build/frames.json 없음 — capture 단계를 먼저 실행하세요")
    if not chapters_path.exists():
        die("build/chapters.json 없음 — chapters 단계를 먼저 실행하세요")

    frames = json.loads(frames_path.read_text(encoding="utf-8"))
    chapters = json.loads(chapters_path.read_text(encoding="utf-8"))["chapters"]

    for ch in chapters:
        subset = [f for f in frames if ch["t_start"] <= f["t"] < ch["t_end"]]
        ch_dir = build / ch["id"]
        frames_dir = ch_dir / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        out = []
        for i, f in enumerate(sorted(subset, key=lambda x: x["t"]), 1):
            src = build / f["file"]
            dst = frames_dir / f"{i:04d}.jpg"
            if dst.exists():
                dst.unlink()
            try:
                os.link(src, dst)
            except OSError:
                dst.write_bytes(src.read_bytes())
            out.append({"file": f"frames/{dst.name}", "t": f["t"]})
        (ch_dir / "frames.json").write_text(
            json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"{ch['id']}: {len(out)} frames")


if __name__ == "__main__":
    main()
