#!/usr/bin/env bash
# 구조 자동 검증 (§10.2) — fixture 워크스페이스로 결정론 계층을 회귀 테스트.
# 내용(LLM 출력) 검증은 여기서 하지 않는다 — golden diff 는 수동 검토.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$ROOT/tests/.tmp"
rm -rf "$TMP"; mkdir -p "$TMP"

L2M="$ROOT/scripts/lib/l2m.py"
VERIFY="$ROOT/scripts/verify_checks.py"
PASS=0; TOTAL=0

expect() {  # expect <기대 exit> <설명> <명령...>
  local want="$1" desc="$2"; shift 2
  TOTAL=$((TOTAL + 1))
  set +e; "$@" >/dev/null 2>&1; local got=$?; set -e
  if [[ "$got" == "$want" ]]; then
    printf '  \033[1;32m✓\033[0m %s\n' "$desc"; PASS=$((PASS + 1))
  else
    printf '  \033[1;31m✗\033[0m %s (기대 exit %s, 실제 %s)\n' "$desc" "$want" "$got"
    set +e; "$@"; set -e   # 실패 시 출력 재현
  fi
}

fresh() {  # fresh <이름> → 새 fixture 경로를 $WS 에
  WS="$TMP/$1"
  uv run --quiet "$ROOT/tests/make_fixture.py" --out "$WS" >/dev/null
}

echo "[1] 기준 상태"
fresh base
expect 0 "l2m validate"                 uv run --quiet "$L2M" -C "$WS" validate
expect 0 "verify ch1 = PASS"            uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[2] l2m 계약"
TOTAL=$((TOTAL + 1))
if uv run --quiet "$L2M" -C "$WS" materials --ch ch1 --role fill | grep -q 'ch1.ipynb'; then
  printf '  \033[1;32m✓\033[0m materials 매핑 (by_filename → ch1 fill)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m materials 매핑\n'
fi
TOTAL=$((TOTAL + 1))
uv run --quiet "$L2M" -C "$WS" sections-sync ch1 --notes "$WS/build/ch1/notes.md" >/dev/null
if grep -q '"slug": "overview"' "$WS/build/ch1/manifest.json"; then
  printf '  \033[1;32m✓\033[0m sections-sync 슬러그 고정 (t 매칭 재사용)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m sections-sync 슬러그 고정 실패\n'
fi

echo "[3] 원본불변 위반 → FAIL(2)"
fresh tamper
echo "tampered" >> "$WS/sources/notebooks/ch1.ipynb"
expect 2 "sources 변경 검출"            uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[4] 앵커 문법 오류 → FAIL(2)"
fresh anchor
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "ch1-02-deep-dive.md"
p.write_text(p.read_text().replace("t=700 -->", "t=oops -->"))
EOF
expect 2 "깨진 앵커 검출"               uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[5] 분할 무결성 위반 → FAIL(2)"
fresh split
rm "$WS/docs/ch1-02-deep-dive.md"
expect 2 "깨진 상대 링크 검출"          uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[6] 시크릿 유출 → FAIL(2)"
fresh secret
# 가짜 키 — placeholder 필터(example 등)에 걸리지 않는 형태여야 검출 경로를 테스트한다
echo 'aws_key = "AKIAZX7Q4JDN2PLM9T5V"' >> "$WS/docs/ch1-01-overview.md"
expect 2 "AWS 키 패턴 검출"             uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[7] 전사 반복 루프(whisper 환각) → FAIL(2)"
fresh loop
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "build" / "ch1" / "transcript.txt"
# whisper 반복 루프 재현: 같은 짧은 문구가 챕터 전체를 뒤덮음
p.write_text("\n".join(f"[{t}] 원" for t in range(0, 1800, 2)) + "\n")
EOF
expect 2 "전사 품질 붕괴 검출"          uv run --quiet "$VERIFY" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
set +e
uv run --quiet "$ROOT/scripts/transcript_qa.py" ch1 --workspace "$WS" >/dev/null 2>&1
qa=$?
set -e
if [[ "$qa" == "2" ]]; then
  printf '  \033[1;32m✓\033[0m transcript_qa 게이트 (exit 2 = make-notes 진행 금지)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m transcript_qa 게이트 (기대 2, 실제 %s)\n' "$qa"
fi

echo "[8] 프레임 있음 + 문서 이미지 0개 → REVIEW(1)"
fresh frames
python3 - "$WS" <<'EOF'
import sys, json, pathlib
p = pathlib.Path(sys.argv[1]) / "build" / "ch1" / "manifest.json"
m = json.loads(p.read_text())
m["frames"] = [{"file": f"frames/{i:04d}.jpg", "t": i * 100, "kind": "unknown",
                "ocr": None, "pdf": None, "pdf_page": None} for i in range(1, 6)]
p.write_text(json.dumps(m, ensure_ascii=False, indent=2))
EOF
expect 1 "프레임 미활용 검출"           uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[9] 분량 미달 → REVIEW(1)"
fresh ratio
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "build" / "ch1" / "notes.md"
text = p.read_text()
# 본문을 대폭 줄여 notes_ratio 하한 미달 유도 (헤더·앵커는 유지)
lines = [l for l in text.splitlines() if l.startswith(("#", "[▶", "<!--")) or not l.strip()]
p.write_text("\n".join(lines) + "\n")
EOF
expect 1 "notes_ratio 하한 미달 검출"   uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[10] frames[].kind 결정론 분류 (slide=정렬 / code=OCR / unknown)"
fresh kind
python3 - "$WS" <<'EOF'
import sys, json, pathlib
ch = pathlib.Path(sys.argv[1]) / "build" / "ch1"
(ch / "frames_ocr").mkdir(exist_ok=True)
(ch / "frames.json").write_text(json.dumps([
    {"file": "frames/0001.jpg", "t": 100},
    {"file": "frames/0002.jpg", "t": 200},
    {"file": "frames/0003.jpg", "t": 300},
]))
(ch / "frames_ocr" / "0001.txt").write_text(
    "int main() {\n  return 0;\n}\nvoid run();\nclass Foo {};\n")
(ch / "frames_ocr" / "0002.txt").write_text(
    "파이프라인 개요\n- 목표 하나\n- 목표 둘\n- 목표 셋\n정리\n")
# 0003: OCR 없음 → unknown
(ch / "align.json").write_text(json.dumps({
    "frames": {"frames/0002.jpg": {"pdf": "sources/slides/ch1.pdf", "page": 1, "score": 0.9}},
    "slide_timeline": [], "unaligned": {"frames": [], "pdf_pages": []},
}))
EOF
expect 0 "build_manifest 재생성"        uv run --quiet "$ROOT/scripts/build_manifest.py" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
if python3 - "$WS" <<'EOF'
import sys, json, pathlib
m = json.loads((pathlib.Path(sys.argv[1]) / "build" / "ch1" / "manifest.json").read_text())
kinds = {f["file"]: f["kind"] for f in m["frames"]}
sys.exit(0 if kinds == {"frames/0001.jpg": "code", "frames/0002.jpg": "slide",
                        "frames/0003.jpg": "unknown"} else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m kind = code/slide/unknown 판정\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m kind 판정 불일치\n'
  python3 -c "import json,sys;print(json.loads(open('$WS/build/ch1/manifest.json').read())['frames'])"
fi

echo "[11] cost_report record/report (§9 비용 실측)"
fresh cost
cat > "$WS/build/fake-result.json" <<'EOF'
{"type": "result", "subtype": "success", "is_error": false, "duration_ms": 62000,
 "num_turns": 7, "result": "완료 보고 텍스트", "session_id": "s",
 "total_cost_usd": 0.42,
 "usage": {"input_tokens": 52000, "output_tokens": 9000,
           "cache_read_input_tokens": 210000, "cache_creation_input_tokens": 18000}}
EOF
expect 0 "record 기록"                  uv run --quiet "$ROOT/scripts/cost_report.py" -C "$WS" \
  record "$WS/build/fake-result.json" --ch ch1 --cmd make-notes --model opus \
  --text-log "$WS/build/logs/make-notes-ch1.log"
TOTAL=$((TOTAL + 1))
if uv run --quiet "$ROOT/scripts/cost_report.py" -C "$WS" report | grep -q '\$0\.420' \
   && grep -q '완료 보고 텍스트' "$WS/build/logs/make-notes-ch1.log"; then
  printf '  \033[1;32m✓\033[0m report 표 + 텍스트 로그 풀기\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m report 출력 불일치\n'
fi

echo "[12] 하드 랩(문단 중간 줄바꿈) → FAIL(2)"
fresh wrap
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "ch1-01-overview.md"
p.write_text(p.read_text().replace(
    "강의 도입부에서 전체 파이프라인의 목적과 구성 요소를 설명한다.",
    "강의 도입부에서 전체 파이프라인의 목적과\n구성 요소를 설명한다."))
EOF
expect 2 "문단 중간 줄바꿈 검출"        uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[12b] 하드랩 오탐 방지 — ▶ 링크 직후 문단·수식 블록은 PASS(0)"
fresh nowrapfp
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "ch1-01-overview.md"
t = p.read_text()
t = t.replace("[▶ 0:30](https://youtu.be/FIXTURE0001?t=30)\n\n",
              "[▶ 0:30](https://youtu.be/FIXTURE0001?t=30)\n링크 바로 아래 문단은 새 문단이다.\n\n")
t += "\n수식 블록:\n\n$$\nE = mc^2\n\\sum_i x_i\n$$\n"
p.write_text(t)
EOF
expect 0 "링크 직후 문단·수식 블록 오탐 없음" uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[13] split=chapter 과분할 → FAIL(2)"
fresh oversplit
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "course.yaml"
p.write_text(p.read_text().replace("split: section", "split: chapter"))
EOF
expect 2 "챕터당 1파일 위반 검출"       uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[13b] split=chapter + 상한 초과 → 크기 분할은 허용 PASS(0)"
fresh sizesplit
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "course.yaml"
p.write_text(p.read_text().replace("split: section", "split: chapter\n  max_chars_per_file: 300"))
EOF
expect 0 "상한 초과 챕터의 2파일 분할 허용"  uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[14] role=fill 인데 practice_filled 없음 → FAIL(2)"
fresh nofill
rm "$WS/build/ch1/practice_filled.ipynb"
expect 2 "fill-materials 미실행 검출"    uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[15] 완성본 정규화 md 없음 → FAIL(2)"
fresh nonorm
rm "$WS/build/ch1/ingested/notebook-ch1.md"
expect 2 "ingested 정규화 누락 검출"     uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[16] 완성본이 docs 본문에 미통합(링크만) → FAIL(2)"
fresh nolink
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "ch1-02-deep-dive.md"
# 링크는 남기되 본문 통합 provenance 만 제거 — 깨진 링크 FAIL 과 섞이지 않게
p.write_text(p.read_text().replace("<!-- src: notebooks/ch1.ipynb cell.2 -->",
                                   "실습 파일은 assets 에서 내려받는다."))
EOF
expect 2 "실습 자료 본문 미통합 검출"    uv run --quiet "$VERIFY" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
# pipefail 때문에 파이프로 받으면 verify 의 exit 2 가 조건을 삼킨다 — 변수로 받는다
set +e; out=$(uv run --quiet "$VERIFY" ch1 --workspace "$WS" 2>&1); set -e
if grep -q '실습완성.*통합되지 않음' <<<"$out"; then
  printf '  \033[1;32m✓\033[0m 실습완성 검사가 원인 (깨진 링크 아님)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m FAIL 원인이 실습완성이 아님\n'
  uv run --quiet "$VERIFY" ch1 --workspace "$WS"
fi

echo
echo "결과: $PASS/$TOTAL 통과"
[[ "$PASS" == "$TOTAL" ]] || exit 1
