#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "scenedetect",
#   "opencv-python-headless",
#   "imagehash",
#   "pillow",
# ]
# ///
"""프레임 캡처 폴백: scenedetect(장면 전환) + phash(유사 프레임 제거).

crv 가 없거나 실패할 때 사용하는 상시 유지 폴백 (§12).
출력 계약: <out>/frames_raw/NNNN.jpg + <out>/frames.json
  frames.json = [{"file": "frames_raw/0001.jpg", "t": <정수 초>}]

사용: capture_scenedetect.py <video> <out_dir> [--min-gap 2] [--threshold 27]
                             [--phash-dist 6]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import imagehash
from PIL import Image
from scenedetect import ContentDetector, detect


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("out_dir")
    ap.add_argument("--min-gap", type=float, default=2.0, help="프레임 간 최소 간격(초)")
    ap.add_argument("--threshold", type=float, default=27.0, help="장면 전환 감도")
    ap.add_argument("--phash-dist", type=int, default=6, help="이 해밍거리 이하이면 중복")
    args = ap.parse_args()

    out = Path(args.out_dir)
    frames_dir = out / "frames_raw"
    frames_dir.mkdir(parents=True, exist_ok=True)

    print(f"장면 감지 중: {args.video} (threshold={args.threshold})")
    scenes = detect(args.video, ContentDetector(threshold=args.threshold),
                    show_progress=True)
    # 장면이 하나도 없으면(정적 영상) 전체를 한 장면으로
    if not scenes:
        cap = cv2.VideoCapture(args.video)
        dur = cap.get(cv2.CAP_PROP_FRAME_COUNT) / max(cap.get(cv2.CAP_PROP_FPS), 1)
        cap.release()
        candidates = [t for t in range(0, int(dur), 60)]  # 1분 간격 샘플링
    else:
        # 장면 시작 직후(+0.5s) 프레임 — 전환 애니메이션 회피
        candidates = [
            (s[0].seconds if hasattr(s[0], "seconds") else s[0].get_seconds()) + 0.5
            for s in scenes
        ]

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        raise SystemExit(f"영상을 열 수 없음: {args.video}")

    kept: list[dict] = []
    hashes: list[imagehash.ImageHash] = []
    last_t = -1e9
    idx = 0
    for t in candidates:
        if t - last_t < args.min_gap:
            continue
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok:
            continue
        img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        h = imagehash.phash(img)
        if any(h - prev <= args.phash_dist for prev in hashes):
            continue  # 유사 프레임 제거
        idx += 1
        fname = f"{idx:04d}.jpg"
        cv2.imwrite(str(frames_dir / fname), frame,
                    [cv2.IMWRITE_JPEG_QUALITY, 90])
        kept.append({"file": f"frames_raw/{fname}", "t": int(t)})
        hashes.append(h)
        last_t = t
    cap.release()

    (out / "frames.json").write_text(
        json.dumps(kept, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"프레임 {len(kept)}장 (후보 {len(candidates)}) → {frames_dir}")


if __name__ == "__main__":
    main()
