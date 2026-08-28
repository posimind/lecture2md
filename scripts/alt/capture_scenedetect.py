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
                             [--phash-dist 6] [--sample-every 30]

--sample-every N: 장면 전환과 무관하게 N초마다 후보를 추가한다. 코딩 강의의
타이핑 화면은 장면 전환이 없어 scenedetect 만으로는 코드 화면이 수십 분씩
비는다(실측: 83분 챕터에 16프레임, 최대 공백 19분). 샘플 프레임끼리는 그림이
거의 같아 phash 로 거르면 전부 버려지므로, 샘플 후보는 phash 거리 0(완전 동일)
만 중복으로 보고 실제 중복 제거는 OCR 단계의 텍스트 유사도(l2m.ocr_dedup)에 맡긴다.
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
    ap.add_argument("--sample-every", type=float, default=0.0,
                    help="N초마다 주기 샘플 후보 추가 (0=끔). 샘플끼리는 phash 완전 동일만 중복")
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

    scene_set = set(candidates)
    if args.sample_every > 0:
        dur = cap.get(cv2.CAP_PROP_FRAME_COUNT) / max(cap.get(cv2.CAP_PROP_FPS), 1)
        candidates = sorted(scene_set | {float(t) for t in range(0, int(dur), int(args.sample_every))})
        print(f"주기 샘플링 {args.sample_every}s → 후보 {len(candidates)} (장면 {len(scene_set)})")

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
        # 장면 전환 후보는 유사 프레임을 넉넉히 거르고, 주기 샘플은 완전 동일만 거른다
        # (타이핑 몇 줄 차이는 phash 로 구분되지 않는다 — OCR 단계에서 텍스트로 거른다)
        dist = args.phash_dist if t in scene_set else 0
        if any(h - prev <= dist for prev in hashes[-8:]):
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
