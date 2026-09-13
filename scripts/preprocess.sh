#!/usr/bin/env bash
# lecture2md 전처리 통합 드라이버 (§7) — Claude Code 세션 밖에서 실행.
#
# 사용:
#   preprocess.sh                 # 전체 파이프라인 (all)
#   preprocess.sh ch3             # ch3 에 필요한 단계만 (전역 단계는 필요 시 실행)
#   preprocess.sh --stage capture # 단일 단계만
#   preprocess.sh chapters --confirm   # 챕터 제안 검토 후 확정
#   preprocess.sh --force ...     # state.json 무시하고 재실행 (transcribe 는 재전사)
#
# 단계: fetch → transcribe → chapters → split → capture → ocr → align → manifest
# 각 단계는 build/state.json 의 입력 지문을 확인해 완료 단계를 건너뛴다(멱등).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

L2M() { uv run --quiet "$SCRIPT_DIR/lib/l2m.py" "$@"; }
RUN() { uv run --quiet "$@"; }
log() { printf '\033[1;34m[preprocess]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[preprocess] 경고:\033[0m %s\n' "$*" >&2; }

# ── 인자 파싱 ───────────────────────────────────────────────────────────
TARGET="all"; ONLY_STAGE=""; FORCE=0; CONFIRM=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --force) FORCE=1 ;;
    --stage) ONLY_STAGE="$2"; shift ;;
    --confirm) CONFIRM=1 ;;
    all|ch[0-9]*|chapters) TARGET="$1" ;;
    *) echo "알 수 없는 인자: $1" >&2; exit 1 ;;
  esac
  shift
done

# ── 워크스페이스 확인 ───────────────────────────────────────────────────
L2M validate >/dev/null || exit 1
WS="$(L2M get workspace)"
BUILD="$(L2M get paths.build)"
SOURCES="$(L2M get paths.sources)"
URL="$(L2M get videos.0.url)"
LANG_CODE="$(L2M get language)"
MEDIA="$BUILD/media"
LOGS="$BUILD/logs"
mkdir -p "$MEDIA" "$LOGS"

if ! command -v yt-dlp >/dev/null 2>&1; then YTDLP=(uvx --quiet yt-dlp); else YTDLP=(yt-dlp); fi

find_video() {
  find "$MEDIA" -maxdepth 1 -name 'video.*' \
    ! -name '*.json' ! -name '*.vtt' ! -name '*.srt' ! -name '*.part' \
    -print -quit 2>/dev/null
}

# ── 멱등 실행 래퍼: run_stage <scope> <stage> <fn> [입력 경로...] ────────
run_stage() {
  local scope="$1" stage="$2" fn="$3"; shift 3
  local fp="fp:none"
  [[ $# -gt 0 ]] && fp="$(L2M fingerprint "$@")"
  if [[ $FORCE -eq 0 ]] && L2M state check "$scope" "$stage" --in "$fp" >/dev/null 2>&1; then
    log "skip $scope/$stage (완료·입력 불변)"
    return 0
  fi
  log "run  $scope/$stage"
  "$fn" 2>&1 | tee "$LOGS/preprocess-$stage-$scope.log"
  L2M state mark "$scope" "$stage" --in "$fp"
}

# ── 1. fetch ────────────────────────────────────────────────────────────
stage_fetch() {
  log "메타데이터 조회: $URL"
  "${YTDLP[@]}" -J --no-playlist "$URL" > "$MEDIA/info.json.tmp" || fetch_diagnose
  mv "$MEDIA/info.json.tmp" "$MEDIA/info.json"

  log "영상 + 공식 자막 다운로드 (수 GB / 수십 분 소요 가능)"
  "${YTDLP[@]}" \
    -f 'bv*[height<=1080]+ba/b[height<=1080]/b' \
    --merge-output-format mp4 \
    --write-subs --sub-langs "${LANG_CODE}.*,${LANG_CODE},en.*,en" --sub-format 'vtt/srt' \
    --no-playlist \
    -o "$MEDIA/video.%(ext)s" \
    "$URL" || fetch_diagnose

  # 원본 불변 검사 기준 스냅샷 (최초 1회 — 이후 verify 가 대조)
  if [[ ! -f "$BUILD/sources.hashes.json" ]] && [[ -d "$SOURCES" ]]; then
    L2M snapshot-sources
  fi
}

fetch_diagnose() {
  # §7.3: 실패 원인(인증/지역/삭제) 구분 보고
  local log_file="$LOGS/preprocess-fetch-all.log"
  warn "yt-dlp 실패 — 원인 진단:"
  if grep -qiE 'age.?restrict|sign in to confirm your age' "$log_file" 2>/dev/null; then
    warn "  연령 제한 영상 → 쿠키 인증 필요: yt-dlp --cookies-from-browser chrome ..."
  elif grep -qiE 'members-only|join this channel' "$log_file" 2>/dev/null; then
    warn "  멤버십 전용 영상 → 멤버십 계정 쿠키 인증 필요 (--cookies-from-browser)"
  elif grep -qiE 'private video' "$log_file" 2>/dev/null; then
    warn "  비공개 영상 → 접근 권한 있는 계정의 쿠키 인증 필요"
  elif grep -qiE 'not available in your country|geo' "$log_file" 2>/dev/null; then
    warn "  지역 제한 영상"
  elif grep -qiE 'video unavailable|removed' "$log_file" 2>/dev/null; then
    warn "  삭제되었거나 존재하지 않는 영상"
  else
    warn "  원인 불명 — $log_file 확인"
  fi
  exit 1
}

# ── 2. transcribe (자막 우선 §7.1) ──────────────────────────────────────
stage_transcribe() {
  local sub video
  sub="$(find "$MEDIA" -maxdepth 1 \( -name "video.${LANG_CODE}*.vtt" -o -name "video.${LANG_CODE}*.srt" \) -print -quit)"
  [[ -z "$sub" ]] && sub="$(find "$MEDIA" -maxdepth 1 \( -name 'video.*.vtt' -o -name 'video.*.srt' \) -print -quit)"

  if [[ -n "$sub" ]]; then
    log "공식 자막 발견 → 전사 생략: $sub"
    RUN "$SCRIPT_DIR/transcript_convert.py" "$sub" "$MEDIA/transcript.txt" --source captions
  else
    video="$(find_video)"
    [[ -z "$video" ]] && { warn "영상 파일 없음 — fetch 먼저"; exit 1; }
    local wj; wj="$(find "$MEDIA" -maxdepth 1 -name '*.json' -newer "$video" \
      ! -name 'info.json' ! -name '*.meta.json' -print -quit)"
    # 품질 게이트 실패 후 course.yaml(ignore_ranges 등)만 고쳐 다시 돌리는 흐름이
    # 잦다 — 영상보다 새 whisper 출력이 이미 있으면 재전사하지 않고 게이트만 다시
    # 태운다. 진짜 재전사는 --force (모델 교체·오디오 문제).
    if [[ $FORCE -eq 0 && -n "$wj" ]]; then
      log "기존 whisper 출력 재사용: $wj (재전사하려면 --force)"
    else
      local model; model="$(L2M get transcript.whisper_model)"
      log "공식 자막 없음 → mlx-whisper 전사: $model (장시간 소요)"
      # --condition-on-previous-text False: 침묵·음악 구간에서 같은 문구를 수 시간
      # 반복하는 환각 루프 방지 (이전 문맥 조건화가 루프를 계속 끌고 가는 것을 차단)
      uvx --quiet --from mlx-whisper mlx_whisper "$video" \
        --model "$model" --language "$LANG_CODE" \
        --output-dir "$MEDIA" --output-format json \
        --condition-on-previous-text False
      wj="$(find "$MEDIA" -maxdepth 1 -name '*.json' -newer "$video" \
        ! -name 'info.json' ! -name '*.meta.json' -print -quit)"
      [[ -z "$wj" ]] && { warn "whisper 출력 json 을 찾지 못함"; exit 1; }
    fi
    RUN "$SCRIPT_DIR/transcript_convert.py" "$wj" "$MEDIA/transcript.txt" --source whisper-turbo
  fi

  # 품질 게이트: 반복 루프·침묵 환각 검출 (exit 2 → 단계 실패, state 미기록)
  local qa=0
  RUN "$SCRIPT_DIR/transcript_qa.py" || qa=$?
  if [[ $qa -ge 2 ]]; then
    warn "전사 품질 불량 — 아래를 검토하세요:"
    warn "  · 그 구간에 나레이션이 없으면(뒤에 붙인 원본 영상·음악·긴 휴식) 재전사해도"
    warn "    결과는 같다 — 위에 출력된 후보를 course.yaml transcript.ignore_ranges 에"
    warn "    선언하고 다시 실행 (재전사 없이 게이트만 다시 돈다)"
    warn "  · 나레이션이 있는데 전사가 무너진 것이면 whisper_model 교체 또는 오디오 확인 후"
    warn "    --stage transcribe --force 로 재전사"
    exit 2
  elif [[ $qa -eq 1 ]]; then
    warn "전사 일부 구간 품질 의심 — 위 보고 구간을 확인하세요 (진행은 계속됨)"
  fi
}

# ── 3~4. chapters / split ───────────────────────────────────────────────
stage_chapters() { RUN "$SCRIPT_DIR/chapters.py"; }
stage_split()    { RUN "$SCRIPT_DIR/split_transcript.py"; }

# ── 5. capture (crv → alt 폴백 §12) ─────────────────────────────────────
stage_capture() {
  local video tool min_gap
  video="$(find_video)"
  [[ -z "$video" ]] && { warn "영상 파일 없음 — fetch 먼저"; exit 1; }
  tool="$(L2M get capture.tool)"
  min_gap="$(L2M get capture.min_gap_sec)"
  # 주기 샘플링 (code/mixed 기본 30초): 타이핑 화면은 장면 전환이 없어 scenedetect
  # 만으로는 코드 근거가 수십 분씩 빈다. 중복은 ocr 단계의 텍스트 유사도로 거른다.
  sample_every="$(L2M get capture.sample_every_sec)"

  if [[ "$tool" == "crv" ]] && command -v crv >/dev/null 2>&1; then
    if ! bash "$SCRIPT_DIR/capture_crv.sh" "$video" "$BUILD"; then
      warn "crv 실패 → alt 폴백(scenedetect+phash) 사용"
      RUN "$SCRIPT_DIR/alt/capture_scenedetect.py" "$video" "$BUILD" --min-gap "$min_gap" --sample-every "$sample_every"
    fi
  else
    [[ "$tool" == "crv" ]] && warn "crv 미설치 → alt 폴백(scenedetect+phash) 사용"
    RUN "$SCRIPT_DIR/alt/capture_scenedetect.py" "$video" "$BUILD" --min-gap "$min_gap" --sample-every "$sample_every"
  fi
  RUN "$SCRIPT_DIR/distribute_frames.py"
}

# ── 6~8. ocr / align / manifest (챕터 단위) ─────────────────────────────
stage_ocr()      { RUN "$SCRIPT_DIR/ocr_frames.py" "$@"; }
stage_align()    { RUN "$SCRIPT_DIR/align_slides.py" "$@" --threshold "$(L2M get align.threshold)"; }
stage_manifest() { RUN "$SCRIPT_DIR/build_manifest.py" "$@"; }

# ── 디스패치 ────────────────────────────────────────────────────────────
if [[ "$TARGET" == "chapters" && $CONFIRM -eq 1 ]]; then
  RUN "$SCRIPT_DIR/chapters.py" --confirm
  exit 0
fi

global_stages() {
  run_stage all fetch      stage_fetch      "$WS/course.yaml"
  run_stage all transcribe stage_transcribe "$MEDIA/info.json"
  # chapters: 확정 실패(제안 생성) 시 exit 3 으로 중단하고 사용자 확인 안내
  if [[ $FORCE -eq 1 ]] || ! L2M state check all chapters --in "$(L2M fingerprint "$MEDIA/transcript.txt")" >/dev/null 2>&1; then
    log "run  all/chapters"
    if ! stage_chapters 2>&1 | tee "$LOGS/preprocess-chapters-all.log"; then
      exit 3
    fi
    L2M state mark all chapters --in "$(L2M fingerprint "$MEDIA/transcript.txt")"
  else
    log "skip all/chapters (완료·입력 불변)"
  fi
  run_stage all split   stage_split   "$BUILD/chapters.json" "$MEDIA/transcript.txt"
  run_stage all capture stage_capture "$MEDIA/info.json" "$WS/course.yaml"
}

chapter_stages() {  # $1 = chN
  local ch="$1"
  run_stage "$ch" ocr      "stage_ocr_$ch"      "$BUILD/$ch/frames"
  run_stage "$ch" align    "stage_align_$ch"    "$BUILD/$ch/frames_ocr" "$SOURCES"
  run_stage "$ch" manifest "stage_manifest_$ch" "$BUILD/$ch/transcript.txt" "$BUILD/$ch/frames.json" "$BUILD/$ch/align.json"
}

make_ch_fns() {  # 챕터별 클로저 대용: 동적 함수 정의
  local ch="$1"
  eval "stage_ocr_$ch()      { stage_ocr \"$ch\"; }"
  eval "stage_align_$ch()    { stage_align \"$ch\"; }"
  eval "stage_manifest_$ch() { stage_manifest \"$ch\"; }"
}

if [[ -n "$ONLY_STAGE" ]]; then
  case "$ONLY_STAGE" in
    fetch)      run_stage all fetch stage_fetch "$WS/course.yaml" ;;
    transcribe) run_stage all transcribe stage_transcribe "$MEDIA/info.json" ;;
    chapters)   stage_chapters ;;
    split)      run_stage all split stage_split "$BUILD/chapters.json" "$MEDIA/transcript.txt" ;;
    capture)    run_stage all capture stage_capture "$MEDIA/info.json" "$WS/course.yaml" ;;
    ocr|align|manifest)
      for ch in $(L2M chapters --ids); do
        make_ch_fns "$ch"
        case "$ONLY_STAGE" in
          ocr)      run_stage "$ch" ocr      "stage_ocr_$ch"      "$BUILD/$ch/frames" ;;
          align)    run_stage "$ch" align    "stage_align_$ch"    "$BUILD/$ch/frames_ocr" "$SOURCES" ;;
          manifest) run_stage "$ch" manifest "stage_manifest_$ch" "$BUILD/$ch/transcript.txt" "$BUILD/$ch/frames.json" "$BUILD/$ch/align.json" ;;
        esac
      done ;;
    *) echo "알 수 없는 단계: $ONLY_STAGE" >&2; exit 1 ;;
  esac
  exit 0
fi

global_stages

if [[ "$TARGET" == "all" ]]; then
  CHAPTERS=$(L2M chapters --ids)
else
  CHAPTERS="$TARGET"
fi

for ch in $CHAPTERS; do
  make_ch_fns "$ch"
  chapter_stages "$ch"
done

# 자료가 없는 강좌(콘텐츠 영상)에서 ingest 부터 시작하라고 안내하면 빈 세션을 돈다
FIRST_CH="$(L2M chapters --ids | head -1)"
if [[ "$(L2M materials --ch "$FIRST_CH" 2>/dev/null | tr -d '[:space:]')" == "[]" ]]; then
  log "전처리 완료 — 부속 자료 없음(materials: []) → /lecture2md:make-notes $FIRST_CH 부터 시작하세요"
else
  log "전처리 완료 — 이제 Claude Code 세션에서 /lecture2md:ingest $FIRST_CH 부터 시작하세요"
fi
