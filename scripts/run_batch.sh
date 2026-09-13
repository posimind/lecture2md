#!/usr/bin/env bash
# 배치 실행 (§9, headless) — ch1 파일럿 완료 후 ch2~chN 일괄 처리.
#
# 사용: run_batch.sh <ch_from> <ch_to> [--yes]   예: run_batch.sh ch2 ch7
#   --yes: 확인 프롬프트 생략 (headless/자동화용)
#
# 챕터마다 ingest → fill-materials → make-notes → merge → verify 순으로
# `claude -p` 를 호출한다. 완료 단계는 state.json 으로 스킵(중단 후 재개 가능).
# 완료 판정은 프로세스 exit 0 이 아니라 (1) 결과 json 의 is_error 가 아니고
# (2) `l2m.py stage-check` 가 산출물을 확인했을 때만 — 커맨드가 "중단" 보고만
# 하고 정상 종료한 경우를 완료로 기록하면 재실행 때 영원히 스킵되기 때문.
# verify 게이트: FAIL(2) → 배치 중단 / REVIEW(1) → build/logs/review-chN.md 누적 후 계속.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
L2M() { uv run --quiet "$SCRIPT_DIR/lib/l2m.py" "$@"; }
log() { printf '\033[1;32m[batch]\033[0m %s\n' "$*"; }

[[ $# -lt 2 ]] && { echo "사용법: run_batch.sh <ch_from> <ch_to> [--yes]  예: run_batch.sh ch2 ch7" >&2; exit 1; }
FROM="${1#ch}"; TO="${2#ch}"; shift 2
YES=0
for arg in "$@"; do
  case "$arg" in
    --yes|-y) YES=1 ;;
    *) echo "알 수 없는 인자: $arg" >&2; exit 1 ;;
  esac
done

L2M validate >/dev/null
BUILD="$(L2M get paths.build)"
LOGS="$BUILD/logs"
mkdir -p "$LOGS"

COMMANDS=(ingest fill-materials make-notes merge verify)

# ch1 파일럿 완료 확인 (§9: 파일럿 실측 → 비용 추정 후 배치 착수)
# 근거는 verify_checks.py 가 남기는 build/logs/verify-ch1.json (exit 0|1) —
# 세션 안에서 /lecture2md:verify 로 돌린 파일럿도 이 산출물을 남긴다.
pilot_done() {
  grep -qE '"exit": [01]' "$LOGS/verify-ch1.json" 2>/dev/null
}
if [[ "$FROM" != "1" ]]; then
  if pilot_done; then
    log "ch1 파일럿 verify 기록 확인 ($LOGS/verify-ch1.json)"
  else
    log "경고: ch1 파일럿(verify까지) 완료 기록이 없습니다."
    log "  ch1 파일럿으로 토큰 실측·모델 라우팅을 확정한 뒤 배치를 도는 것이 안전합니다."
    if [[ $YES -eq 1 ]]; then
      log "--yes 지정 → 경고 무시하고 진행"
    else
      read -r -p "계속할까요? [y/N] " ans
      [[ "$ans" == [yY] ]] || exit 1
    fi
  fi
fi

for n in $(seq "$FROM" "$TO"); do
  ch="ch$n"
  if [[ ! -f "$BUILD/$ch/manifest.json" ]]; then
    log "$ch: manifest.json 없음 — 전처리 미완료, 건너뜀"
    continue
  fi
  for cmd in "${COMMANDS[@]}"; do
    if L2M state check "$ch" "cmd:$cmd" --in "fp:batch" >/dev/null 2>&1; then
      log "$ch/$cmd: 완료 기록 있음 → 스킵"
      continue
    fi
    # 대상 자료가 아예 없는 단계는 세션을 띄우지 않는다 — materials: [] 인 강좌
    # (부속 자료 없는 콘텐츠 영상)에서 챕터마다 빈 ingest/fill-materials 세션이
    # 두 번씩 돌던 낭비. state 에 기록하지는 않는다 — 나중에 자료를 넣으면 돈다.
    case "$cmd" in
      ingest|fill-materials)
        role=reference; [[ "$cmd" == "fill-materials" ]] && role=fill
        if [[ "$(L2M materials --ch "$ch" --role "$role" 2>/dev/null | tr -d '[:space:]')" == "[]" ]]; then
          log "$ch/$cmd: $role 자료 없음 → 건너뜀"
          continue
        fi ;;
    esac
    model="$(L2M model "$cmd")"
    log "$ch/$cmd 실행 (model=$model)"
    # --permission-mode auto: acceptEdits 는 파일 편집만 승인해 커맨드가 읽는
    # 플러그인 참조 문서(${CLAUDE_PLUGIN_ROOT}/skills/...)의 Read 가 headless 에서
    # 거부됐다(is_error 로 끝나는데 exit 는 0). uv/uvx Bash 호출은 별도 허용.
    # --output-format json: 최종 결과 + 토큰·비용 실측(§9) — 응답 텍스트는
    # cost_report record 가 .log 로 풀어 쓴다.
    # 일시적 API 오류(Connection closed 등)는 1회 재시도 후, 실패 지점을
    # 명시하고 중단한다 (조용한 중단 금지 — 재개는 같은 명령 재실행).
    # 세션 한도(429, "resets 2pm ...")는 실패가 아니라 대기다 — 리셋 시각까지 잠든 뒤
    # 같은 단계를 다시 돈다 (L2M_BATCH_NO_WAIT=1 이면 대기 없이 중단). ch5 make-notes 가
    # 한도에 걸려 30초 재시도 2회 후 배치가 끝나 docs 가 비었던 사고의 재발 방지.
    rc=0
    limit_waits=0
    attempt=0
    while :; do
      attempt=$((attempt + 1))
      set +e
      claude -p "/lecture2md:$cmd $ch" \
        --model "$model" \
        --permission-mode auto \
        --allowedTools "Bash(uv run *)" "Bash(uvx *)" \
        --output-format json \
        > "$LOGS/$cmd-$ch.json" 2>> "$LOGS/$cmd-$ch.log"
      rc=$?
      set -e
      # 프로세스는 0 으로 끝나도 결과 json 이 오류(권한 거부·스트리밍 중단 등)일 수 있다
      if [[ $rc -eq 0 ]] && grep -q '"is_error":true' "$LOGS/$cmd-$ch.json" 2>/dev/null; then
        rc=3
        log "$ch/$cmd: 결과 json is_error=true (permission_denials·terminal_reason 확인)"
      fi
      [[ $rc -eq 0 ]] && break
      # 세션/사용량 한도 → 리셋 시각까지 대기 후 재시도 (최대 3회)
      set +e; wait_s="$(L2M limit-wait --result-json "$LOGS/$cmd-$ch.json" 2>/dev/null)"; wrc=$?; set -e
      if [[ $wrc -eq 0 && -n "$wait_s" && $limit_waits -lt 3 && "${L2M_BATCH_NO_WAIT:-0}" != "1" ]]; then
        limit_waits=$((limit_waits + 1))
        log "$ch/$cmd: 사용량 한도(429) — 리셋까지 ${wait_s}초 대기 후 재시도 ($limit_waits/3)"
        sleep "$wait_s"
        continue
      fi
      log "$ch/$cmd 실패 (exit $rc, 시도 $attempt/2)"
      [[ $attempt -ge 2 ]] && break
      log "30초 후 재시도..."; sleep 30
    done
    if [[ $rc -ne 0 ]]; then
      log "✗ 배치 중단: $ch/$cmd 에서 실패 — $LOGS/$cmd-$ch.log·.json 확인 후"
      log "  같은 명령으로 재실행하면 이 지점부터 재개됩니다."
      exit 1
    fi
    # 토큰·비용 실측 기록 → build/logs/costs.jsonl (기록 실패해도 배치는 계속)
    uv run --quiet "$SCRIPT_DIR/cost_report.py" record "$LOGS/$cmd-$ch.json" \
      --ch "$ch" --cmd "$cmd" --model "$model" --text-log "$LOGS/$cmd-$ch.log" \
      || log "$ch/$cmd: 비용 기록 실패 (배치는 계속)"

    # 산출물 검사 — 커맨드가 보고만 남기고 끝났으면(예: "선행 단계 누락 — 중단")
    # 완료로 기록하지 않는다. 원인은 $LOGS/$cmd-$ch.log 의 커맨드 보고에 있다.
    set +e
    check_out="$(L2M stage-check "$ch" "$cmd" 2>&1)"
    rc=$?
    set -e
    if [[ $rc -ne 0 ]]; then
      log "✗ 배치 중단: $ch/$cmd 가 산출물을 남기지 않음 — 완료로 기록하지 않습니다."
      printf '%s\n' "$check_out" | sed 's/^/    /'
      log "  커맨드 보고: $LOGS/$cmd-$ch.log — 원인 해결 후 같은 명령으로 재개하세요."
      exit 1
    fi

    if [[ "$cmd" == "fill-materials" ]]; then
      # fill.write_back: in_place 면 완성본을 sources/ 원본 자리에 되돌려 쓴다 (none 이면 no-op)
      if ! L2M write-back "$ch" | sed 's/^/    /'; then
        log "✗ 배치 중단: $ch/write-back 실패"; exit 1
      fi
    fi

    if [[ "$cmd" == "verify" ]]; then
      # 게이트는 결정론 검사 exit code 로 판단 (LLM 출력에 의존하지 않음)
      set +e
      uv run --quiet "$SCRIPT_DIR/verify_checks.py" "$ch"
      rc=$?
      set -e
      case $rc in
        0) log "$ch: verify PASS" ;;
        1) log "$ch: verify REVIEW — $LOGS/review-$ch.md 누적, 계속 진행" ;;
        *) log "$ch: verify FAIL — 배치 중단. $LOGS/verify-$ch.json 확인"; exit 2 ;;
      esac
    fi
    L2M state mark "$ch" "cmd:$cmd" --in "fp:batch"
  done
done

log "배치 완료 (ch$FROM ~ ch$TO). 누적 REVIEW: $LOGS/review-ch*.md 를 일괄 검토하세요 (Phase 4)."
uv run --quiet "$SCRIPT_DIR/cost_report.py" report || true
