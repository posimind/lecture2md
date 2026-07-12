#!/usr/bin/env bash
# crv 프레임 캡처 통합 지점 (스텁).
#
# crv 는 신생 도구로 CLI 인터페이스가 유동적이므로, 구체 호출은
# 환경변수 L2M_CRV_CMD 템플릿으로 주입한다. 미설정/실패 시 preprocess.sh 가
# alt/capture_scenedetect.py 폴백을 자동 사용한다 (§12).
#
# 출력 계약 (capture 단계 공통):
#   <out>/frames_raw/NNNN.jpg
#   <out>/frames.json  = [{"file": "frames_raw/0001.jpg", "t": <정수 초>}]
#
# 예: export L2M_CRV_CMD='crv extract {video} --out {out}/frames_raw --json {out}/frames.json'
set -euo pipefail

VIDEO="$1"
OUT="$2"

if [[ -z "${L2M_CRV_CMD:-}" ]]; then
  echo "[capture_crv] L2M_CRV_CMD 미설정 — crv 호출 방법이 확정되지 않았습니다." >&2
  echo "[capture_crv] alt 폴백을 사용하거나, L2M_CRV_CMD 템플릿을 설정하세요." >&2
  exit 2
fi

CMD="${L2M_CRV_CMD//\{video\}/$VIDEO}"
CMD="${CMD//\{out\}/$OUT}"
echo "[capture_crv] 실행: $CMD"
eval "$CMD"

# 출력 계약 검증
if [[ ! -f "$OUT/frames.json" ]]; then
  echo "[capture_crv] 계약 위반: $OUT/frames.json 이 생성되지 않음" >&2
  exit 1
fi
