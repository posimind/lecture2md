#!/usr/bin/env bash
# 도구 설치 상태 점검 (Phase 0). 누락 시 설치 명령을 안내한다.
set -uo pipefail

ok()   { printf '  \033[1;32m✓\033[0m %s\n' "$*"; }
bad()  { printf '  \033[1;31m✗\033[0m %s\n' "$*"; MISSING=1; }
note() { printf '    → %s\n' "$*"; }
MISSING=0

echo "[필수]"
if command -v uv >/dev/null 2>&1; then ok "uv ($(uv --version | head -1))"
else bad "uv — Python 스크립트 실행에 필수"; note "brew install uv"; fi

if command -v ffmpeg >/dev/null 2>&1; then ok "ffmpeg"
else bad "ffmpeg — 전사·프레임 추출에 필수"; note "brew install ffmpeg"; fi

if command -v claude >/dev/null 2>&1; then ok "claude CLI"
else bad "claude CLI — 배치 실행(run_batch.sh)에 필수"; fi

echo "[uvx 로 자동 해결되는 도구 (별도 설치 불필요)]"
if command -v yt-dlp >/dev/null 2>&1; then ok "yt-dlp (직접 설치됨)"
else ok "yt-dlp — uvx yt-dlp 로 실행"; fi
if [[ "$(uname -sm)" == "Darwin arm64" ]]; then
  ok "mlx-whisper — uvx --from mlx-whisper 로 실행 (Apple Silicon)"
else
  bad "mlx-whisper 는 Apple Silicon 전용 — 다른 whisper 구현으로 대체 필요"
fi
ok "pymupdf / rapidfuzz / nbformat / scenedetect / imagehash — uv run 인라인 의존성"

echo "[OCR]"
if [[ "$(uname -s)" == "Darwin" ]]; then
  ok "Apple Vision(ocrmac) — uv run 인라인 의존성"
else
  if command -v tesseract >/dev/null 2>&1; then ok "tesseract"
  else bad "tesseract — 비 macOS 환경 OCR 폴백"; note "apt/brew install tesseract + kor 언어팩"; fi
fi

echo "[선택]"
if command -v crv >/dev/null 2>&1; then ok "crv (capture.tool: crv 사용 가능)"
else printf '  \033[1;33m△\033[0m %s\n' "crv 미설치 — alt 폴백(scenedetect+phash) 자동 사용"; fi

exit $MISSING
