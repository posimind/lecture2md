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
# run_batch 의 "대상 자료 없으면 건너뜀" 판정이 이 목록에 달려 있다 — 챕터 미배정
# by_toc 슬라이드가 빠지면 자료가 있는 강좌에서 ingest 가 통째로 스킵된다.
if uv run --quiet "$L2M" -C "$WS" materials --ch ch1 --role reference 2>/dev/null | grep -q 'ch1.pdf' \
   && uv run --quiet "$L2M" -C "$WS" materials --ch ch1 --role fill 2>/dev/null | grep -q 'ch1.ipynb'; then
  printf '  \033[1;32m✓\033[0m 챕터 필터가 by_toc 자료를 빠뜨리지 않음 (배치 스킵 판정의 근거)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 챕터별 자료 목록 누락\n'
fi
TOTAL=$((TOTAL + 1))
uv run --quiet "$L2M" -C "$WS" sections-sync ch1 --notes "$WS/build/ch1/notes.md" >/dev/null
if grep -q '"slug": "overview"' "$WS/build/ch1/manifest.json"; then
  printf '  \033[1;32m✓\033[0m sections-sync 슬러그 고정 (t 매칭 재사용)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m sections-sync 슬러그 고정 실패\n'
fi

# 문체(style.register): 기본은 polite(합니다체). fixture 는 한다체 문서라 plain 을 선언한다.
TOTAL=$((TOTAL + 1))
fresh register
python3 - "$WS" <<'EOF'
import sys, pathlib, re
p = pathlib.Path(sys.argv[1]) / "course.yaml"
p.write_text(re.sub(r"(?m)^style:\n  register: .*\n", "", p.read_text()))
EOF
reg_default="$(uv run --quiet "$L2M" -C "$WS" get style.register)"
printf 'style:\n  register: casual\n' >> "$WS/course.yaml"
set +e; uv run --quiet "$L2M" -C "$WS" validate >/dev/null 2>&1; reg_bad=$?; set -e
if [[ "$reg_default" == "polite" && "$reg_bad" != 0 ]]; then
  printf '  \033[1;32m✓\033[0m style.register 기본 polite, 허용 밖 값은 validate 실패\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m style.register 기본값/검증 불일치 (기본=%s, 잘못된 값 exit=%s)\n' "$reg_default" "$reg_bad"
fi
python3 - "$WS" <<'EOF'
import sys, pathlib, re
ws = pathlib.Path(sys.argv[1])
p = ws / "course.yaml"
p.write_text(re.sub(r"(?m)^style:\n  register: casual\n", "", p.read_text()))
# 한다체 문단 하나를 더해 fixture 문장 수에 기대지 않게 한다
d = sorted((ws / "docs").glob("ch1-01-*.md"))[0]
d.write_text(d.read_text() + "\n정렬 단계는 프레임을 슬라이드에 맞춘다. 실패하면 폴백이 동작한다. 결과는 manifest 에 남는다.\n")
EOF
expect 1 "polite 인데 한다체 문서 → 문체 REVIEW(1)" uv run --quiet "$VERIFY" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
if grep -q '\[문체\]' "$WS/build/logs/review-ch1.md"; then
  printf '  \033[1;32m✓\033[0m 문체 REVIEW 가 review 로그에 누적\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 문체 REVIEW 누락\n'
fi
TOTAL=$((TOTAL + 1))
# 어미 분류 단위 검사: 인용·코드·헤더·표·인용 블록·발언자 줄·숨김 주석의 한다체는
# 세지 않고, "아니다" 는 한다체, "아닙니다" 는 합니다체다 (실측 문서에서 나온 오분류).
if python3 - <<EOF
import sys
sys.path.insert(0, "$ROOT/scripts")
from verify_checks import register_sentences as rs
polite = '''## 3단계 기능 추가
[▶ 10:00](https://youtu.be/VIDEO_ID?t=600)

화자는 "버그는 재현부터 한다." 라고 말합니다. 검증 스킬이 앱을 직접 띄웁니다.

[//]: # (메모: 이 줄은 독자에게 보이지 않는다.)

\`\`\`console
RESULT persist: PASS. 통과했다.
\`\`\`
| 단계 | 내용 |
|---|---|
| 재현 | 실패를 먼저 본다. |
> 원문: 소프트웨어 공장이 아니라 주방이다.
**Lauren Tan**: 하나를 믿기 전에 백 개를 돌리면 안 된다.
- 재현 → 수정 → 재확인
- 이 규칙은 코드가 아니라 문장입니다.
결론은 단순합니다. 자동화는 맨 마지막이 아닙니다.
'''
got = rs(polite)
plain = [w for _, r, w in rs("이건 회사가 아니다. 앱을 띄운다. 확인합니다.") if r == "plain"]
sys.exit(0 if got and all(r == "polite" for _, r, _ in got) and len(got) == 5
         and plain == ["아니다", "띄운다"] else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m 문체 어미 분류: 인용·코드·표·인용 블록 제외, 아니다/아닙니다 구분\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 문체 어미 분류 오류\n'
fi
TOTAL=$((TOTAL + 1))
# 문체 규칙은 references/style.md 한 곳 — 본문을 쓰거나 검사하는 커맨드는 모두 그 문서를 가리킨다
miss=""
for c in make-notes merge add-frames ingest verify; do
  grep -q 'references/style.md' "$ROOT/commands/$c.md" || miss="$miss $c"
done
if [[ -z "$miss" ]]; then
  printf '  \033[1;32m✓\033[0m 본문을 쓰는 커맨드가 모두 references/style.md 를 참조\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m style.md 참조 누락:%s\n' "$miss"
fi

echo "[3] 원본불변 위반 → FAIL(2)"
fresh tamper
echo "tampered" >> "$WS/sources/notebooks/ch1.ipynb"
expect 2 "sources 변경 검출"            uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[4] 앵커 문법 오류 → FAIL(2)"
# 섹션 시간의 정본은 헤더 바로 아래 ▶ 링크다 — t 가 정수가 아니면 시간을 잃는다.
fresh anchor
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "ch1-02-deep-dive.md"
p.write_text(p.read_text().replace("?t=700)", "?t=oops)"))
EOF
expect 2 "깨진 ▶ 링크 검출"             uv run --quiet "$VERIFY" ch1 --workspace "$WS"
fresh anchor_note
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "ch1-02-deep-dive.md"
p.write_text(p.read_text().replace("## 마무리 Wrap Up\n", "## 마무리 Wrap Up\n[//]: # (v=1 t=oops)\n"))
EOF
expect 2 "깨진 앵커 숨김 주석 검출"     uv run --quiet "$VERIFY" ch1 --workspace "$WS"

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
lines = [l for l in text.splitlines() if l.startswith(("#", "[▶", "[//]")) or not l.strip()]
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
p.write_text(p.read_text().replace("[//]: # (src: notebooks/ch1.ipynb cell.1)",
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

echo "[17] 빈칸 검출기 — 종류별 판정과 오탐 방지 (l2m blanks)"
fresh blanks
python3 - "$WS" <<'PYEOF'
import sys, json, pathlib
ws = pathlib.Path(sys.argv[1])
def nb(cells):
    return {"nbformat": 4, "nbformat_minor": 5,
            "metadata": {"kernelspec": {"language": "python", "name": "python3"}},
            "cells": [{"cell_type": t, "metadata": {}, "source": s,
                       **({"outputs": [], "execution_count": None} if t == "code" else {})}
                      for t, s in cells]}
blank = [
    ("markdown", "# 실습"),
    ("code", ""),                                                   # empty
    ("code", "# 패키지 설치\n"),                                     # comment-only
    ("code", "# [Node 1] 이메일 읽기\ndef read_email():\n"),         # def-only
    ("code", "@tool\ndef multiply(a: int, b: int) -> int:\n    \"\"\"두 수를 곱한다\"\"\"\n"),  # docstring-only
    ("code", "def route(state):\n    pass\n"),                     # pass-only
    ("code", "builder.add_conditional_edges(\n\n)\n"),             # empty-call
    ("code", "# (여기에 코드를 작성하세요)\nresult = None\n"),        # marker
    ("code", "class State(TypedDict):\n"),                         # def-only (class, 본문 없음)
]
done = [
    ("code", "!pip install langgraph\n"),
    ("code", "def g(a, b):\n    # 더하기\n    return a + b\n"),
    ("code", "prompt = \"\"\"아래 자료를 바탕으로 뉴스레터를 작성하세요.\nTODO 목록도 포함.\"\"\"\nprint(prompt)\n"),
    ("code", "class E(Exception):\n    pass\n"),
    ("code", "builder.add_conditional_edges(\n    'a',\n    route,\n)\n"),
    ("code", "class State(TypedDict):\n    messages: list\n"),
    ("code", "@tool\ndef search(q: str) -> str:\n    \"\"\"검색\n    여러 줄 docstring\n    \"\"\"\n    return api(q)\n"),
]
(ws / "blank.ipynb").write_text(json.dumps(nb(blank), ensure_ascii=False))
(ws / "done.ipynb").write_text(json.dumps(nb(done), ensure_ascii=False))
PYEOF
expect 1 "빈칸 노트북 → exit 1"          uv run --quiet "$L2M" -C "$WS" blanks "$WS/blank.ipynb"
expect 0 "완성 노트북(오탐 후보 포함) → exit 0" uv run --quiet "$L2M" -C "$WS" blanks "$WS/done.ipynb"
TOTAL=$((TOTAL + 1))
set +e; out=$(uv run --quiet "$L2M" -C "$WS" blanks "$WS/blank.ipynb" 2>/dev/null); set -e
if python3 - "$out" <<'PYEOF'
import sys, json
r = json.loads(sys.argv[1])[0]
kinds = [i["kind"] for i in r["items"]]
want = ["empty", "comment-only", "def-only", "docstring-only", "pass-only", "empty-call", "marker", "def-only"]
sys.exit(0 if r["units"] == 8 and r["blanks"] == 8 and kinds == want else 1)
PYEOF
then
  printf '  \033[1;32m✓\033[0m 종류별 판정 (empty/comment-only/def-only/docstring-only/pass-only/empty-call/marker)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 종류별 판정 불일치\n'; echo "$out"
fi

echo "[18] role=reference 선언 + 빈칸 검출 → fill 승격 (선언보다 실측)"
fresh promote
python3 - "$WS" <<'PYEOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "course.yaml"
p.write_text(p.read_text().replace("role: fill", "role: reference"))
PYEOF
TOTAL=$((TOTAL + 1))
set +e; out=$(uv run --quiet "$L2M" -C "$WS" materials --ch ch1 --role fill 2>/dev/null); set -e
if grep -q '"declared_role": "reference"' <<<"$out" && grep -q 'ch1.ipynb' <<<"$out"; then
  printf '  \033[1;32m✓\033[0m materials --role fill 이 승격된 노트북을 돌려줌\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 승격 실패\n'; echo "$out"
fi
TOTAL=$((TOTAL + 1))
if [[ "$(uv run --quiet "$L2M" -C "$WS" materials --ch ch1 --role reference 2>/dev/null | grep -c 'ch1.ipynb')" == "0" ]]; then
  printf '  \033[1;32m✓\033[0m --role reference 목록에서는 빠짐 (ingest 가 스텁을 변환하지 않음)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m reference 목록에 빈칸 노트북이 남아 있음\n'
fi
expect 0 "완성본이 갖춰져 있으면 PASS"   uv run --quiet "$VERIFY" ch1 --workspace "$WS"
rm "$WS/build/ch1/practice_filled.ipynb"
expect 2 "practice_filled 없음 → 실습완성 FAIL (선언이 reference 여도)" uv run --quiet "$VERIFY" ch1 --workspace "$WS"
python3 - "$WS" <<'PYEOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "course.yaml"
p.write_text(p.read_text().replace("role: reference\n    map: by_filename",
                                   "role: reference\n    blanks: ignore\n    map: by_filename"))
PYEOF
expect 0 "blanks: ignore 옵트아웃 → reference 로 유지, PASS" uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[19] 채운 뒤에도 빈칸 잔존 → FAIL(2)"
fresh residual
python3 - "$WS" <<'PYEOF'
import sys, json, pathlib
p = pathlib.Path(sys.argv[1]) / "build" / "ch1" / "practice_filled.ipynb"
nb = json.loads(p.read_text())
nb["cells"][1]["source"] = "# <!-- v=1 t=700 --> 강사 구현 (11:40)\ndef run_pipeline(stage):\n"
p.write_text(json.dumps(nb, ensure_ascii=False))
PYEOF
expect 2 "잔여 빈칸 검출"               uv run --quiet "$VERIFY" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
set +e; out=$(uv run --quiet "$VERIFY" ch1 --workspace "$WS" 2>&1); set -e
if grep -q '실습완성.*잔존' <<<"$out"; then
  printf '  \033[1;32m✓\033[0m 실습완성 검사가 원인 (cell.1 def-only)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m FAIL 원인이 잔여 빈칸이 아님\n'; echo "$out"
fi

echo "[20] stage-check — 커맨드 산출물 없으면 배치가 완료로 기록하지 않음"
fresh stage
expect 0 "make-notes 산출물 있음"       uv run --quiet "$L2M" -C "$WS" stage-check ch1 make-notes
expect 0 "fill-materials 산출물 있음"   uv run --quiet "$L2M" -C "$WS" stage-check ch1 fill-materials
expect 0 "merge 산출물 있음"            uv run --quiet "$L2M" -C "$WS" stage-check ch1 merge
rm "$WS/build/ch1/notes.md"
expect 1 "notes.md 없음 → make-notes 미완료" uv run --quiet "$L2M" -C "$WS" stage-check ch1 make-notes
rm "$WS/build/ch1/practice_filled.ipynb"
expect 1 "practice_filled 없음 → fill-materials 미완료" uv run --quiet "$L2M" -C "$WS" stage-check ch1 fill-materials
rm "$WS"/docs/ch1-*.md
expect 1 "docs 없음 → merge 미완료"     uv run --quiet "$L2M" -C "$WS" stage-check ch1 merge

echo "[21] 검출기 확장 — 주석 슬롯·구문 오류·빈 dict·꼬리 빈 셀·no-video·의심 셀"
fresh blanks2
python3 - "$WS" <<'PYEOF'
import sys, json, pathlib
ws = pathlib.Path(sys.argv[1])
def cell(t, s, tags=None):
    c = {"cell_type": t, "metadata": ({"tags": tags} if tags else {}), "source": s}
    if t == "code": c.update({"outputs": [], "execution_count": None})
    return c
cells = [
    cell("markdown", "# 실습"),
    cell("code", "print(decision.category)\n"),                                   # 1 suspect: undefined-name
    cell("code", "def h(state):\n    prompt = f'x {state}'\n"),                     # 2 suspect: unused-local
    cell("code", "def f(state):\n    x = state['a']\n    # 2. 실행\n\n    # 3. 반환\n"),  # 3 comment-slot
    cell("code", "def v(x):\n    while True:\n        if x:\n            return 1\n        else:\n            # 실패 시 재질문\n"),  # 4 syntax-error
    cell("code", "cmd = Command(\n    update={\n\n    }\n)\n"),                    # 5 empty-call ({})
    cell("code", ""),                                                             # 6 trailing empty (blank)
    cell("markdown", "## 다음 절"),
    cell("code", "", ["no-video"]),                                               # 8 trailing + no-video (exempt)
    cell("markdown", "## 끝"),
    cell("code", "def g(state):\n    # 여러 줄 주석\n    # 이어지는 설명\n    return state\n"),  # 완성 (슬롯 아님)
    cell("code", "# 섹션 주석\n\nx = 1\n"),                                          # 완성 (최상위 빈 줄 1)
]
nb = {"nbformat": 4, "nbformat_minor": 5,
      "metadata": {"kernelspec": {"language": "python", "name": "python3"}}, "cells": cells}
(ws / "ext.ipynb").write_text(json.dumps(nb, ensure_ascii=False))
PYEOF
expect 1 "확장 빈칸 노트북 → exit 1"      uv run --quiet "$L2M" -C "$WS" blanks "$WS/ext.ipynb"
TOTAL=$((TOTAL + 1))
set +e; out=$(uv run --quiet "$L2M" -C "$WS" blanks "$WS/ext.ipynb" 2>/dev/null); set -e
if python3 - "$out" <<'PYEOF'
import sys, json
r = json.loads(sys.argv[1])[0]
kinds = {i["cell"]: i["kind"] for i in r["items"]}
trailing = [i["cell"] for i in r["items"] if i.get("trailing")]
sus = {(s["cell"], s["kind"]) for s in r["suspects"]}
ok = (kinds == {3: "comment-slot", 4: "syntax-error", 5: "empty-call", 6: "empty"}
      and r["blanks"] == 4 and trailing == [6] and r["no_video"] == [8]
      and sus == {(1, "undefined-name"), (2, "unused-local")}
      and r["items"][0].get("slots") == ["# 2. 실행", "# 3. 반환"])
if not ok: print(json.dumps(r, ensure_ascii=False, indent=1))
sys.exit(0 if ok else 1)
PYEOF
then
  printf '  \033[1;32m✓\033[0m comment-slot/syntax-error/empty-call({})/trailing/no-video/suspects 판정\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 확장 판정 불일치\n'
fi

echo "[22] fill-audit — 근거 표식·전사에 없는 문구"
fresh audit
expect 0 "기준 fixture ([음성] 표식, 문구 전사 일치) → exit 0" uv run --quiet "$L2M" -C "$WS" fill-audit ch1
python3 - "$WS" <<'PYEOF'
import sys, json, pathlib
p = pathlib.Path(sys.argv[1]) / "build" / "ch1" / "practice_filled.ipynb"
nb = json.loads(p.read_text())
nb["cells"][1]["source"] = ("# <!-- v=1 t=700 --> 강사 구현 (11:40) [음성]\n"
                            "from l2m_fixture import run_pipeline\n"
                            "run_pipeline(stage='align', label='초기화 단계 라벨 문자열')")
p.write_text(json.dumps(nb, ensure_ascii=False))
PYEOF
expect 1 "전사에 없는 문구 + 표식 없음 → exit 1"  uv run --quiet "$L2M" -C "$WS" fill-audit ch1
TOTAL=$((TOTAL + 1))
set +e; out=$(uv run --quiet "$L2M" -C "$WS" fill-audit ch1 2>/dev/null); set -e
if python3 -c "import sys,json; s=json.loads(sys.argv[1])[0]['summary']; sys.exit(0 if s['unmarked_literals']==1 and s['unsupported_literals']==1 and not s['unlabeled_cells'] else 1)" "$out"; then
  printf '  \033[1;32m✓\033[0m unmarked_literals=1 로 보고\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 감사 요약 불일치\n'; echo "$out"
fi
python3 - "$WS" <<'PYEOF'
import sys, json, pathlib
p = pathlib.Path(sys.argv[1]) / "build" / "ch1" / "practice_filled.ipynb"
nb = json.loads(p.read_text())
nb["cells"][1]["source"] = ("# <!-- v=1 t=700 --> 강사 구현 (11:40) [음성]\n"
                            "from l2m_fixture import run_pipeline\n"
                            "# ⚠ 문구 추정 — label 값은 음성에 없음\n"
                            "run_pipeline(stage='align', label='초기화 단계 라벨 문자열')")
p.write_text(json.dumps(nb, ensure_ascii=False))
PYEOF
expect 0 "⚠ 문구 추정 표식을 달면 → exit 0"     uv run --quiet "$L2M" -C "$WS" fill-audit ch1
python3 - "$WS" <<'PYEOF'
import sys, json, pathlib
p = pathlib.Path(sys.argv[1]) / "build" / "ch1" / "practice_filled.ipynb"
nb = json.loads(p.read_text())
nb["cells"][1]["source"] = "# 강사 구현\nfrom l2m_fixture import run_pipeline\nrun_pipeline(stage='align')"
p.write_text(json.dumps(nb, ensure_ascii=False))
PYEOF
expect 1 "근거 표식 없는 셀(미표기) → exit 1"    uv run --quiet "$L2M" -C "$WS" fill-audit ch1
expect 1 "verify 도 같은 감사로 REVIEW(1)"      uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[23] 맥락 작성 셀이 docs 에 가시 경고 없이 실림 → REVIEW(1)"
fresh hidden
python3 - "$WS" <<'PYEOF'
import sys, json, pathlib
p = pathlib.Path(sys.argv[1]) / "build" / "ch1" / "practice_filled.ipynb"
nb = json.loads(p.read_text())
nb["cells"][1]["source"] = ("# NOTE: 영상 미등장 — 맥락 기반 작성\n"
                            "from l2m_fixture import run_pipeline\nrun_pipeline(stage='align')")
p.write_text(json.dumps(nb, ensure_ascii=False))
PYEOF
expect 1 "숨김 주석만 있는 맥락 셀 검출"       uv run --quiet "$VERIFY" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
set +e; out=$(uv run --quiet "$VERIFY" ch1 --workspace "$WS" 2>&1); set -e
if grep -q '가시 경고' <<<"$out"; then
  printf '  \033[1;32m✓\033[0m REVIEW 원인이 가시 경고 누락\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 원인이 가시 경고가 아님\n'; echo "$out"
fi
python3 - "$WS" <<'PYEOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "ch1-02-deep-dive.md"
p.write_text(p.read_text().replace(
    "[//]: # (src: notebooks/ch1.ipynb cell.1)",
    "[//]: # (src: notebooks/ch1.ipynb cell.1)\n\n> ⚠️ 이 셀은 영상에 등장하지 않아 강의 맥락으로 작성했다."))
PYEOF
expect 0 "독자용 > ⚠️ 블록을 두면 PASS"        uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[24] OCR 텍스트 중복 제거 → manifest 제외 / Colab 화면 kind=code"
fresh dedup
TOTAL=$((TOTAL + 1))
if python3 - "$WS" "$L2M" <<'PYEOF'
import sys, json, pathlib, importlib.util
ws = pathlib.Path(sys.argv[1])
ch = ws / "build" / "ch1"
(ch / "frames_ocr").mkdir(exist_ok=True)
code = "def agent_node(state):\n    ctx = state.get('context', {})\n    return {'messages': [x]}\n" * 3
colab = "\n".join(["파일", "수정 보기", "삽입", "런타임", "도구 도움말", "목차", "실행", "RAM", "디스크",
                   "Node 정의", "그래프 생성"]) + "\n" + code
frames = [{"file": "frames/0001.jpg", "t": 100}, {"file": "frames/0002.jpg", "t": 130},
          {"file": "frames/0003.jpg", "t": 160}]
(ch / "frames_ocr" / "0001.txt").write_text(colab)
(ch / "frames_ocr" / "0002.txt").write_text(colab + "\n")            # 같은 화면 (중복)
(ch / "frames_ocr" / "0003.txt").write_text(colab + "\napp = workflow.compile(checkpointer=memory)\nresult = app.invoke(x)\nprint(result)\nfor m in result['messages']:\n    print(m.content)\n")  # 타이핑 진행
spec = importlib.util.spec_from_file_location("l2m", sys.argv[2])
l2m = importlib.util.module_from_spec(spec); spec.loader.exec_module(l2m)
texts = {f["file"]: (ch / "frames_ocr" / (pathlib.Path(f["file"]).stem + ".txt")).read_text() for f in frames}
marked = l2m.ocr_dedup(frames, texts, 0.97)
assert [f.get("dup_of") for f in marked] == [None, "frames/0001.jpg", None], marked
assert l2m.classify_frame_kind(colab, None) == "code"
(ch / "frames.json").write_text(json.dumps(marked))
(ch / "align.json").write_text(json.dumps({"frames": {}, "slide_timeline": [], "unaligned": {"frames": [], "pdf_pages": []}}))
PYEOF
then
  printf '  \033[1;32m✓\033[0m ocr_dedup 가 두 번째 프레임을 dup_of 로 표시, Colab 화면은 code\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m ocr_dedup/classify_frame_kind\n'
fi
expect 0 "build_manifest 재생성"        uv run --quiet "$ROOT/scripts/build_manifest.py" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
if python3 - "$WS" <<'PYEOF'
import sys, json, pathlib
m = json.loads((pathlib.Path(sys.argv[1]) / "build" / "ch1" / "manifest.json").read_text())
files = [f["file"] for f in m["frames"]]
sys.exit(0 if files == ["frames/0001.jpg", "frames/0003.jpg"] and all(f["kind"] == "code" for f in m["frames"]) else 1)
PYEOF
then
  printf '  \033[1;32m✓\033[0m manifest 에서 dup_of 프레임 제외 (2/3), kind=code\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m manifest 프레임 목록 불일치\n'
  python3 -c "import json;print(json.load(open('$WS/build/ch1/manifest.json'))['frames'])"
fi

echo "[25] limit-wait — 429 리셋 문구 파싱"
TOTAL=$((TOTAL + 1))
set +e; secs=$(uv run --quiet "$L2M" limit-wait --text "You've hit your session limit · resets 2pm (Asia/Seoul)" 2>/dev/null); rc=$?; set -e
if [[ $rc -eq 0 && "$secs" =~ ^[0-9]+$ && $secs -gt 0 && $secs -le 86520 ]]; then
  printf '  \033[1;32m✓\033[0m "resets 2pm (Asia/Seoul)" → %s초\n' "$secs"; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m limit-wait 파싱 실패 (rc=%s, out=%s)\n' "$rc" "$secs"
fi
expect 1 "리셋 문구 없음 → exit 1"      uv run --quiet "$L2M" limit-wait --text "Connection closed"
printf '%s\n' '{"is_error":true,"api_error_status":429,"result":"You'"'"'ve hit your session limit · resets 11:30pm (Asia/Seoul)"}' > "$TMP/r429.json"
expect 0 "--result-json 429 → 대기 초"   uv run --quiet "$L2M" limit-wait --result-json "$TMP/r429.json"
printf '%s\n' '{"is_error":false,"result":"done"}' > "$TMP/rok.json"
expect 1 "--result-json 비-429 → exit 1" uv run --quiet "$L2M" limit-wait --result-json "$TMP/rok.json"

echo "[26] write-back — 완성본을 원본 자리에, 백업·스냅샷·복원"
fresh writeback
expect 0 "write_back: none 이면 no-op (exit 0)" uv run --quiet "$L2M" -C "$WS" write-back ch1
TOTAL=$((TOTAL + 1))
if cmp -s "$WS/sources/notebooks/ch1.ipynb" "$WS/build/ch1/practice_filled.ipynb"; then
  printf '  \033[1;31m✗\033[0m none 인데 원본이 바뀜\n'
else
  printf '  \033[1;32m✓\033[0m none 이면 원본 불변\n'; PASS=$((PASS + 1))
fi
printf 'fill:\n  write_back: in_place\n' >> "$WS/course.yaml"
expect 0 "in_place write-back 실행"        uv run --quiet "$L2M" -C "$WS" write-back ch1
TOTAL=$((TOTAL + 1))
if cmp -s "$WS/sources/notebooks/ch1.ipynb" "$WS/build/ch1/practice_filled.ipynb" \
   && [[ -f "$WS/build/sources_original/notebooks/ch1.ipynb" ]] \
   && grep -q 'TODO' "$WS/build/sources_original/notebooks/ch1.ipynb"; then
  printf '  \033[1;32m✓\033[0m 원본 = 완성본, 백업에 빈칸 원본 보존\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m write-back 결과 불일치\n'
fi
expect 0 "스냅샷 갱신 → verify 원본불변 PASS"   uv run --quiet "$VERIFY" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
if [[ "$(uv run --quiet "$L2M" -C "$WS" materials --ch ch1 --role fill 2>/dev/null | grep -c 'ch1.ipynb')" == "0" ]]; then
  printf '  \033[1;32m✓\033[0m 되돌려 쓴 뒤에는 fill 목록에서 빠짐 (reference 로 처리)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 여전히 fill 로 잡힘\n'
fi
expect 0 "--restore 로 원본 복원"          uv run --quiet "$L2M" -C "$WS" write-back ch1 --restore
TOTAL=$((TOTAL + 1))
if grep -q 'TODO' "$WS/sources/notebooks/ch1.ipynb" \
   && [[ "$(uv run --quiet "$L2M" -C "$WS" materials --ch ch1 --role fill 2>/dev/null | grep -c 'ch1.ipynb')" == "1" ]]; then
  printf '  \033[1;32m✓\033[0m 복원 후 빈칸 원본으로 돌아오고 다시 fill 로 잡힘\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 복원 실패\n'
fi
expect 0 "복원 후에도 스냅샷 일치 → verify PASS" uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[27] 나레이션 없는 구간(transcript.ignore_ranges) — 게이트·챕터·분할·verify"
fresh ignore
# 본편은 0~1190초, 그 뒤 600초는 해설 없는 원본 영상 → whisper 반복 루프.
# 재전사해도 오디오가 같아 결과가 같은 상황이므로 선언으로만 풀려야 한다.
python3 - "$WS" <<'EOF'
import sys, pathlib
ws = pathlib.Path(sys.argv[1])
p = ws / "build" / "ch1" / "transcript.txt"
real = [l for l in p.read_text().splitlines() if l.startswith("[") and int(l[1:l.index("]")]) < 1200]
loop = [f"[{t}] 다음 영상에서 만나요." for t in range(1200, 1800, 30)]
text = "\n".join(real + loop) + "\n"
p.write_text(text)
(ws / "build" / "media").mkdir(parents=True, exist_ok=True)
(ws / "build" / "media" / "transcript.txt").write_text(text)
EOF
expect 2 "선언 전: 반복 루프로 게이트 차단" \
  uv run --quiet "$ROOT/scripts/transcript_qa.py" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
# pipefail 이 있어 exit 2 인 게이트를 파이프로 물리면 grep 결과가 가려진다 — 먼저 받는다
set +e; qa_out="$(uv run --quiet "$ROOT/scripts/transcript_qa.py" ch1 --workspace "$WS" 2>/dev/null)"; set -e
if grep -q 'ignore_ranges:' <<<"$qa_out" && grep -q -- '- \[1200, 1800\]' <<<"$qa_out"; then
  printf '  \033[1;32m✓\033[0m 불량 판정이 ignore_ranges 후보(구간 포함)를 출력\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m ignore_ranges 후보 미출력\n'
  printf '%s\n' "$qa_out"
fi

python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "course.yaml"
p.write_text(p.read_text().replace(
    "content_type: mixed\n",
    "content_type: mixed\ntranscript:\n  ignore_ranges: [[1200, 1800]]\n"))
EOF
expect 0 "선언 후: 게이트 PASS (재전사 없이)" \
  uv run --quiet "$ROOT/scripts/transcript_qa.py" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
# 분모(챕터 길이)만 줄고 분자(전사)가 남으면 밀도가 무너진다 — 둘 다 보정되는지
if uv run --quiet "$VERIFY" ch1 --workspace "$WS" 2>&1 | grep -q '전사 불량'; then
  printf '  \033[1;31m✗\033[0m verify 전사품질이 여전히 FAIL\n'
else
  printf '  \033[1;32m✓\033[0m verify 전사품질도 통과 (분자·분모 동시 보정)\n'; PASS=$((PASS + 1))
fi

# chapters: 무시 구간에 통째로 들어가는 챕터는 버리고, 걸친 챕터는 경계를 자른다
python3 - "$WS" <<'EOF'
import sys, json, pathlib
media = pathlib.Path(sys.argv[1]) / "build" / "media"
media.mkdir(parents=True, exist_ok=True)
(media / "info.json").write_text(json.dumps({
    "duration": 1800,
    "chapters": [
        {"title": "본편 앞", "start_time": 0, "end_time": 900},
        {"title": "본편 뒤", "start_time": 900, "end_time": 1500},
        {"title": "원본 영상 첨부", "start_time": 1500, "end_time": 1800},
    ],
}, ensure_ascii=False))
EOF
expect 0 "chapters 재확정"              uv run --quiet "$ROOT/scripts/chapters.py" --workspace "$WS"
TOTAL=$((TOTAL + 1))
if python3 - "$WS" <<'EOF'
import sys, json, pathlib
ch = json.loads((pathlib.Path(sys.argv[1]) / "build" / "chapters.json").read_text())["chapters"]
got = [(c["id"], c["t_start"], c["t_end"]) for c in ch]
sys.exit(0 if got == [("ch1", 0, 900), ("ch2", 900, 1200)] else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m 통째 무시 챕터 제외 + 걸친 챕터 경계 절단\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 챕터 절단/제외 결과 불일치\n'
  cat "$WS/build/chapters.json"
fi
TOTAL=$((TOTAL + 1))
if uv run --quiet "$ROOT/scripts/split_transcript.py" --workspace "$WS" >/dev/null 2>&1 \
   && ! grep -q '다음 영상에서 만나요' "$WS/build/ch2/transcript.txt"; then
  printf '  \033[1;32m✓\033[0m split 이 무시 구간 전사를 버림\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 무시 구간 전사가 챕터에 남음\n'
fi

echo "[28] 부속 자료 없는 콘텐츠 영상 (content_type: talk) — 마크 병합·프레임 트리아지"
fresh talk
python3 - "$WS" <<'EOF'
import sys, json, pathlib
ws = pathlib.Path(sys.argv[1])
# 부속 자료가 없는 기술 콘텐츠 영상의 워크스페이스 — materials 없음, talk
(ws / "course.yaml").write_text("""schema_version: 1
title: "Fixture 콘텐츠 영상"
language: ko
videos:
  - url: "https://youtu.be/FIXTURE0001"
content_type: talk
chapter_min_sec: 300
materials: []
""", encoding="utf-8")
# 짧은 마크(120s·100s)와 긴 마크(780s·800s)가 섞인 챕터 — 콘텐츠 영상의 전형
media = ws / "build" / "media"; media.mkdir(parents=True, exist_ok=True)
(media / "info.json").write_text(json.dumps({"duration": 1800, "chapters": [
    {"title": "여는 말", "start_time": 0},
    {"title": "본론 1", "start_time": 120},
    {"title": "짧은 전환", "start_time": 900},
    {"title": "본론 2", "start_time": 1000},
]}, ensure_ascii=False))
EOF
TOTAL=$((TOTAL + 1))
if [[ "$(uv run --quiet "$L2M" -C "$WS" get verify.notes_ratio)" == "[0.4, 2.0]" ]]; then
  printf '  \033[1;32m✓\033[0m talk 기본 notes_ratio = 0.4~2.0\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m talk 기본 notes_ratio 불일치\n'
fi
expect 0 "chapters 확정"                uv run --quiet "$ROOT/scripts/chapters.py" --workspace "$WS"
TOTAL=$((TOTAL + 1))
if python3 - "$WS" <<'EOF'
import sys, json, pathlib
ch = json.loads((pathlib.Path(sys.argv[1]) / "build" / "chapters.json").read_text())["chapters"]
got = [(c["id"], c["t_start"], c["t_end"], c["title"], [m["title"] for m in c["marks"]]) for c in ch]
# 첫 마크는 앞이 없어 뒤로, 가운데 짧은 마크는 앞으로 흡수. 제목은 더 긴 쪽이 남는다.
sys.exit(0 if got == [
    ("ch1", 0, 1000, "본론 1", ["여는 말", "본론 1", "짧은 전환"]),
    ("ch2", 1000, 1800, "본론 2", ["본론 2"]),
] else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m 짧은 마크 흡수 + 제목은 긴 쪽 + marks 보존\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 마크 병합 결과 불일치\n'; cat "$WS/build/chapters.json"
fi

# 프레임 트리아지: 워터마크(상시 표시) + 화면 자막(전사 중복) 을 걷어내면 남는 게 없는 프레임
python3 - "$WS" <<'EOF'
import sys, json, pathlib
ws = pathlib.Path(sys.argv[1]); ch = ws / "build" / "ch1"
(ch / "frames_ocr").mkdir(parents=True, exist_ok=True)
frames = [{"file": f"frames/{i:04d}.jpg", "t": t} for i, t in enumerate([100,200,300,400,500,600], 1)]
(ch / "frames.json").write_text(json.dumps(frames))
WATERMARK = "채널구독과좋아요부탁드립니다"
for i, f in enumerate(frames, 1):
    sub = f"이 구간에서는 파이프라인의 동작 원리와 검증 절차 항목 {f['t']//10}번을 상세히 설명한다."
    lines = [WATERMARK, sub]
    if f["t"] == 600:   # 이 프레임만 화면 고유 정보(발표 자료)를 갖는다
        lines.append("시스템 아키텍처: 수집기 → 정규화 → 색인 → 질의")
    (ch / "frames_ocr" / f"{i:04d}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
EOF
expect 0 "manifest 생성"                uv run --quiet "$ROOT/scripts/build_manifest.py" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
if python3 - "$WS" <<'EOF'
import sys, json, pathlib, collections
m = json.loads((pathlib.Path(sys.argv[1]) / "build" / "ch1" / "manifest.json").read_text())
kinds = collections.Counter(f["kind"] for f in m["frames"])
own = [f["t"] for f in m["frames"] if f["kind"] == "unknown"]
sys.exit(0 if kinds == {"footage": 5, "unknown": 1} and own == [600]
         and len(m["chapter_marks"]) == 3 else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m 워터마크·화면자막만인 프레임 → footage, 자료 화면만 unknown\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 프레임 트리아지 결과 불일치\n'
  python3 -c "import json,sys;m=json.load(open('$WS/build/ch1/manifest.json'));print([(f['t'],f['kind']) for f in m['frames']], len(m['chapter_marks']))"
fi
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "course.yaml"
p.write_text(p.read_text() + "capture:\n  frame_triage: off\n")
EOF
expect 0 "frame_triage: off 로 재생성"  uv run --quiet "$ROOT/scripts/build_manifest.py" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
if ! grep -q '"kind": "footage"' "$WS/build/ch1/manifest.json"; then
  printf '  \033[1;32m✓\033[0m off 면 footage 판정을 하지 않음 (탈출구)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m off 인데 footage 가 남음\n'
fi
TOTAL=$((TOTAL + 1))
# 영상 전체가 한 챕터가 되면 첫 마크 제목이 아니라 영상 제목을 쓴다
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "course.yaml"
p.write_text(p.read_text().replace("chapter_min_sec: 300", "chapter_min_sec: 2000"))
EOF
uv run --quiet "$ROOT/scripts/chapters.py" --workspace "$WS" >/dev/null 2>&1
if python3 - "$WS" <<'EOF'
import sys, json, pathlib
ch = json.loads((pathlib.Path(sys.argv[1]) / "build" / "chapters.json").read_text())["chapters"]
sys.exit(0 if len(ch) == 1 and ch[0]["title"] == "Fixture 콘텐츠 영상"
         and len(ch[0]["marks"]) == 4 else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m 전체가 한 챕터면 제목은 영상 제목, 마크 4개 보존\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 단일 챕터 제목/마크 불일치\n'; cat "$WS/build/chapters.json"
fi

echo "[29] 프레임 트리아지가 코드 강의·시연 화면을 버리지 않는다 + 선별 기준 단일 정본"
fresh codeframes
# 코드 강의의 두 전형: (A) 타이핑하며 코드가 쌓임 (B) 같은 코드 화면이 챕터의 대부분
# 둘 다 앞선 코드 줄이 여러 프레임에 걸쳐 나타난다 — 이것을 워터마크로 오인하면
# 코드 화면이 통째로 footage 로 버려진다.
python3 - "$WS" <<'EOF'
import sys, json, pathlib
ch = pathlib.Path(sys.argv[1]) / "build" / "ch1"
(ch / "frames_ocr").mkdir(parents=True, exist_ok=True)
CHROME = ["Notebook ch1.ipynb", "Python 3 (ipykernel)"]
CODE = ["def run_pipeline(stage):", "    cfg = load_config(stage)",
        "    return execute(cfg, retries=3)", "result = run_pipeline('align')"]
screens = [CODE[:1], CODE[:2], CODE[:3], CODE, CODE, CODE]   # A 누적 → B 고정
frames = [{"file": f"frames/{i:04d}.jpg", "t": t}
          for i, t in enumerate([100, 200, 300, 400, 500, 600], 1)]
(ch / "frames.json").write_text(json.dumps(frames))
for i, body in enumerate(screens, 1):
    (ch / "frames_ocr" / f"{i:04d}.txt").write_text(
        "\n".join(CHROME + body) + "\n", encoding="utf-8")
EOF
expect 0 "manifest 생성"                uv run --quiet "$ROOT/scripts/build_manifest.py" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
if python3 - "$WS" <<'EOF'
import sys, json, pathlib
m = json.loads((pathlib.Path(sys.argv[1]) / "build" / "ch1" / "manifest.json").read_text())
kinds = [f["kind"] for f in m["frames"]]
# 코드 화면은 하나도 footage 로 빠지지 않고, 코드 줄이 충분한 프레임은 code 로 남는다
sys.exit(0 if "footage" not in kinds and kinds[-3:] == ["code"] * 3 else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m 반복되는 코드 줄을 워터마크로 오인하지 않음 (footage 0개)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 코드 화면이 footage 로 버려짐\n'
  python3 -c "import json;m=json.load(open('$WS/build/ch1/manifest.json'));print([(f['t'],f['kind']) for f in m['frames']])"
fi
TOTAL=$((TOTAL + 1))
# 불변식 단위 검사: 트리아지로 고유 텍스트가 전부 사라져도 코드 화면은 code 다
if python3 - <<EOF
import sys
sys.path.insert(0, "$ROOT/scripts/lib")
from l2m import frame_kind
raw = "def f(x):\n    return x + 1\nprint(f(2))\nclass A:\n    pass"
sys.exit(0 if frame_kind(raw, "", None) == "code"
         and frame_kind("워터마크", "", None) == "footage" else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m frame_kind 불변식: 코드 화면은 footage 로 내려가지 않음\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m frame_kind 불변식 위반\n'
fi

# 시연 화면(에이전트 진행·검증 출력·결과 UI)도 footage 로 내려가면 안 된다 — 이미지
# 선별 기준 B(references/frames.md)의 후보가 열람 전에 사라진다. pstack 실측 화면의
# OCR 을 본뜬다: 채널 워터마크는 매 프레임, 터미널 크롬은 시연 프레임 절반 이상(상시
# 표시로 걸러짐), 화자가 에이전트 메시지를 소리 내어 읽는 구간(화면 자막으로 걸러짐).
fresh demoframes
python3 - "$WS" <<'EOF'
import sys, json, pathlib
ch = pathlib.Path(sys.argv[1]) / "build" / "ch1"
(ch / "frames_ocr").mkdir(parents=True, exist_ok=True)
WM = ["김플립"]
CHROME = ["auto mode on", "esc to interrupt"]
screens = {   # t: (화면 OCR 줄, 그 시점 내레이션 = 화면 자막)
    100: ([], "이분 요즘 자꾸 알고리즘에 뜨는데 누굴까요"),
    200: (CHROME + ["/pstack:create-verification-skill", "Running 2 shell commands…",
                    "cat .gitignore index.html app.js"], "사람이 아니라 저장소를 인터뷰합니다"),
    300: (CHROME + ["Update Todos", "☒ how 로 바뀔 부분 파악하기", "☒ architect 로 설계부터",
                    "☐ 처리량 점검을 할 일 네 개로 적기", "☐ 실제 화면에서 확인하기", "☐ PR 열기"],
          "그다음 병렬로 나눌 수 있는지 점검을 합니다"),
    400: ([], "숫자보다 중요한 건 이 사람이 어떤 방식으로 일하느냐입니다"),
    500: (CHROME + ["Bash(node .claude/skills/verify-todo/scripts/drive.mjs persist)",
                    "PASS 새로고침 뒤 항목 1개 유지", "PASS 새로고침 뒤 체크 상태 유지",
                    "RESULT persist: PASS"], "아마 될 거예요는 통과가 아니죠"),
    600: (["127.0.0.1:4317", "할 일", "할 일을 입력하세요", "연도. 월. 일.", "추가",
           "마감 없음", "지난 마감 2026-10-21"], "이게 생기면 고쳐줘만 해도"),
    700: (["자동화"], "그런데 이건 맨 마지막에 해야 되는 거예요"),
    800: (CHROME + ["같은 서버와 같은 여정으로 다시 돌렸습니다", "RESULT toggle: PASS"],
          "같은 서버와 같은 여정으로 다시 돌렸습니다"),
    900: ([], "한 사람의 일하는 방식을 담은 겁니다"),
    1000: (CHROME + ["Update(app.js)", "Updated app.js with 1 addition and 3 removals",
                     "- todos.push({ id: Date.now(), title, done: false });",
                     "+ dispatch({ type: \"add\", todo });"], "매번 아까 못 박은 테스트가 통과하는지 봅니다"),
}
frames = [{"file": f"frames/{i:04d}.jpg", "t": t} for i, t in enumerate(screens, 1)]
(ch / "frames.json").write_text(json.dumps(frames))
for i, (t, (lines, said)) in enumerate(screens.items(), 1):
    (ch / "frames_ocr" / f"{i:04d}.txt").write_text(
        "\n".join(WM + lines + [said]) + "\n", encoding="utf-8")
(ch / "transcript.txt").write_text(
    "".join(f"[{t}] {said}\n" for t, (_, said) in screens.items()), encoding="utf-8")
EOF
expect 0 "manifest 생성"                uv run --quiet "$ROOT/scripts/build_manifest.py" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
if python3 - "$WS" <<'EOF'
import sys, json, pathlib
m = json.loads((pathlib.Path(sys.argv[1]) / "build" / "ch1" / "manifest.json").read_text())
footage = sorted(f["t"] for f in m["frames"] if f["kind"] == "footage")
# 말하는 사람·b롤(워터마크+자막뿐, 라벨 하나짜리 그림)만 footage, 시연 화면 6장은 남는다
sys.exit(0 if footage == [100, 400, 700, 900] else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m 시연 화면(에이전트 진행·검증 PASS·결과 UI·diff)은 footage 로 내려가지 않음\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 시연 화면이 footage 로 버려짐\n'
  python3 -c "import json;m=json.load(open('$WS/build/ch1/manifest.json'));print([(f['t'],f['kind']) for f in m['frames']])"
fi
TOTAL=$((TOTAL + 1))
# 선별 기준은 references/frames.md 한 곳에만 둔다 — 이미지를 고르는 커맨드는 그 문서를
# 가리킨다. 두 곳에 적혀 있으면 한쪽만 고쳐진다(add-frames 가 make-notes 에 없는
# "불릿 슬라이드 제외" 를 따로 갖던 전례).
defs="$(grep -rlE '^### [AB]\. ' "$ROOT/commands" "$ROOT/skills" | sed "s|$ROOT/||" | sort -u)"
if [[ "$defs" == "skills/lecture2md/references/frames.md" ]] \
   && grep -q 'references/frames.md' "$ROOT/commands/make-notes.md" \
   && grep -q 'references/frames.md' "$ROOT/commands/add-frames.md"; then
  printf '  \033[1;32m✓\033[0m 이미지 선별 기준은 frames.md 한 곳 — make-notes·add-frames 가 참조\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 선별 기준이 여러 곳에 정의되었거나 참조가 빠짐: %s\n' "$defs"
fi

echo "[30] notes_ratio 는 마크업을 세지 않는다 (근거 표기가 분량 상한을 밀어 올리지 않게)"
fresh markup
# 기준 fixture 본문은 그대로 두고, 스킬이 요구하는 마크업(출처 주석·▶ 링크·이미지 줄)만
# 전사 글자수의 30% 가량 덧붙인다. 전체 글자로 세면 상한(0.7)을 넘어 REVIEW 가 되고,
# make-notes 는 그걸 맞추려 본문을 깎게 된다 — 실측 사고의 재현.
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "build" / "ch1" / "notes.md"
extra = []
for t in range(0, 1800, 45):
    extra.append(f"[//]: # (src: frame v=1 t={t})")
    extra.append(f"[▶ {t//60}:{t%60:02d}](https://youtu.be/FIXTURE0001?t={t})")
    extra.append(f"![](assets/frames/ch1/t{t}.jpg)")
p.write_text(p.read_text() + "\n" + "\n".join(extra) + "\n")
EOF
TOTAL=$((TOTAL + 1))
if python3 - "$ROOT" "$WS" <<'EOF'
import sys, json, subprocess
out = subprocess.run(["uv", "run", "--quiet", f"{sys.argv[1]}/scripts/lib/l2m.py", "-C", sys.argv[2],
                      "notes-ratio", "ch1"], capture_output=True, text=True).stdout
r = json.loads(out)
total = r["notes_chars"] / r["transcript_chars"]
# 전체로 세면 상한 초과, 본문으로 세면 범위 안
sys.exit(0 if total > 0.7 and r["verdict"] == "ok" and r["markup_chars"] > 0 else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m notes-ratio: 마크업 제외 본문 기준 (전체 기준이면 상한 초과였을 노트가 ok)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m notes-ratio 가 마크업을 세고 있음\n'
  uv run --quiet "$L2M" -C "$WS" notes-ratio ch1
fi
expect 0 "verify 도 같은 측정 — 마크업만 늘린 노트는 PASS" uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[31] OCR 언어: course.yaml language(ISO 639-1) → Apple Vision 로케일"
# language 는 whisper --language 용 짧은 코드(en, ko …)인데 Apple Vision 은 en-US·ko-KR
# 같은 로케일만 받는다. language: en 영어 영상에서 ["en", "en-US"] 가 넘어가
# ValueError 로 ocr 단계가 죽은 실측 사고의 재현.
TOTAL=$((TOTAL + 1))
if python3 - "$ROOT" <<'EOF'
import sys
sys.path.insert(0, f"{sys.argv[1]}/scripts")
from ocr_frames import ocr_languages, VISION_LOCALES
cases = {"ko": ["ko-KR", "en-US"], "en": ["en-US"], "ja": ["ja-JP", "en-US"],
         "zh-Hant": ["zh-Hant", "en-US"], "xx": ["en-US"]}
ok = all(ocr_languages(k) == v for k, v in cases.items())
sys.exit(0 if ok and all("-" in v for v in VISION_LOCALES.values()) else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m ocr_languages: 짧은 코드 → 로케일, 중복 없음, 모르는 코드는 en-US 만\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m ocr_languages 가 Apple Vision 이 거부하는 코드를 넘김\n'
fi

echo "[32] 문서 파일명 슬러그(doc_slug): 마크가 합쳐진 챕터는 챕터 제목, 아니면 null"
# 9분 영상의 마크 6개를 한 챕터로 합쳤더니 merge 가 '첫 섹션 슬러그 = 챕터 대표'
# 규칙으로 영상 전체 문서에 첫 마크 이름(ch1-01-너무-뻔해-보였던-…)을 붙인 실측 사고.
fresh docslug
python3 - "$WS" <<'EOF'
import sys, json, pathlib
ws = pathlib.Path(sys.argv[1])
(ws / "course.yaml").write_text("""schema_version: 1
title: "Fixture 콘텐츠 영상"
language: ko
videos:
  - url: "https://youtu.be/FIXTURE0001"
content_type: talk
chapter_min_sec: 2000
materials: []
""", encoding="utf-8")
media = ws / "build" / "media"; media.mkdir(parents=True, exist_ok=True)
(media / "info.json").write_text(json.dumps({"duration": 1800, "chapters": [
    {"title": "여는 말", "start_time": 0},
    {"title": "본론", "start_time": 120},
    {"title": "맺음", "start_time": 1500},
]}, ensure_ascii=False))
EOF
uv run --quiet "$ROOT/scripts/chapters.py" --workspace "$WS" >/dev/null 2>&1
expect 0 "합쳐진 챕터 manifest 생성"     uv run --quiet "$ROOT/scripts/build_manifest.py" ch1 --workspace "$WS"
fresh docslug_lecture
expect 0 "단일 마크 챕터 manifest 생성"  uv run --quiet "$ROOT/scripts/build_manifest.py" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
if python3 - "$TMP" <<'EOF'
import sys, json, pathlib
tmp = pathlib.Path(sys.argv[1])
talk = json.loads((tmp / "docslug" / "build" / "ch1" / "manifest.json").read_text())
lect = json.loads((tmp / "docslug_lecture" / "build" / "ch1" / "manifest.json").read_text())
# 합쳐진 챕터: 첫 섹션·첫 마크("여는 말")가 아니라 챕터 제목(= 영상 제목)
# 단일 마크(강의): null → merge 는 기존대로 첫 섹션 슬러그 (기존 docs 파일명 불변)
sys.exit(0 if talk.get("doc_slug") == "fixture-콘텐츠-영상"
         and "doc_slug" in lect and lect["doc_slug"] is None else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m doc_slug: 합쳐진 챕터 = 챕터 제목 슬러그, 단일 마크 = null(기존 규칙)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m doc_slug 불일치\n'
  grep -h '"doc_slug"' "$TMP/docslug/build/ch1/manifest.json" "$TMP/docslug_lecture/build/ch1/manifest.json"
fi

echo "[33] 헤더 자동 앵커 — GFM(github-slugger) 규칙, 한글 유지, 같은 제목은 -1 접미사"
# docs 는 <a id> 를 넣지 않는다. index·문서 안 링크는 렌더러가 헤더 텍스트로 만드는
# id 에 걸리므로, merge 가 쓰는 id 와 verify 가 검사하는 id 가 같은 함수에서 나와야 한다.
TOTAL=$((TOTAL + 1))
if python3 - "$ROOT" <<'EOF'
import sys
sys.path.insert(0, f"{sys.argv[1]}/scripts/lib")
from l2m import gfm_slug, heading_plain, md_headings
cases = {
    "1.1 오프닝": "11-오프닝",
    "1.17.1 라우터 · 작업 규칙 · 답변 규칙": "1171-라우터--작업-규칙--답변-규칙",  # 하이픈을 합치지 않는다
    "1.2 Lauren Tan(@poteto)은 누구인가": "12-lauren-tanpoteto은-누구인가",
    "1.8 실전: 투두앱으로 0~7단계": "18-실전-투두앱으로-07단계",
    "Foo — Bar": "foo--bar",
    "snake_case 와 C++ & C#": "snake_case-와-c--c",
    "🚀 Rocket": "-rocket",
    "ⓐ 원 문자": "ⓐ-원-문자",
}
bad = {k: (gfm_slug(k), v) for k, v in cases.items() if gfm_slug(k) != v}
# 인라인 마크업은 렌더링된 글자로 (GitHub 은 렌더 결과에서 슬러그를 만든다)
plain = {"결국 `SKILL.md`": "결국 SKILL.md", "**굵게** _기울임_": "굵게 기울임",
         "[링크](https://x.y) 뒤": "링크 뒤", "레거시 <!-- v=1 t=0 -->": "레거시"}
bad |= {k: (heading_plain(k), v) for k, v in plain.items() if heading_plain(k) != v}
doc = "# 제목\n\n## 예제\n\n```\n## 코드 속 헤더\n```\n\n### 예제\n\n## 예제-1\n\n## 예제 ##\n"
ids = [h["id"] for h in md_headings(doc)]
if ids != ["제목", "예제", "예제-1", "예제-1-1", "예제-2"]:
    bad["dup"] = ids
print(bad) if bad else None
sys.exit(1 if bad else 0)
EOF
then
  printf '  \033[1;32m✓\033[0m gfm_slug·heading_plain·md_headings (중복 -1·펜스 속 헤더 제외)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 헤더 앵커 규칙 불일치\n'
fi
fresh anchors
TOTAL=$((TOTAL + 1))
set +e; out=$(uv run --quiet "$L2M" anchors "$WS/docs/ch1-02-deep-dive.md" 2>/dev/null); set -e
if python3 - "$out" <<'EOF'
import sys, json
h = json.loads(sys.argv[1])["headings"]
sys.exit(0 if [(x["id"], x["t"]) for x in h] ==
         [("ch1--심화", None), ("심화-deep-dive", 700), ("마무리-wrap-up", 1300)] else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m l2m.py anchors: 헤더 id + ▶ 링크에서 읽은 섹션 시간\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m anchors 출력 불일치\n'; echo "$out"
fi
expect 0 "slugify --gfm CLI"            bash -c "[[ \"\$(uv run --quiet '$L2M' slugify --gfm '1.17.1 라우터 · 작업 규칙')\" == '1171-라우터--작업-규칙' ]]"

echo "[34] 원시 HTML 노출 → FAIL(2) / 코드·자동 링크는 HTML 이 아니다 / 허용 목록"
# HTML 을 끈 뷰어(markdown-it html:false)에서 <a id> · <!-- --> 는 &lt;a id=…&gt; 로 보인다.
fresh rawhtml
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "ch1-01-overview.md"
p.write_text(p.read_text().replace("## 개요 Overview\n", "## 개요 Overview <!-- v=1 t=30 -->\n"))
EOF
expect 2 "헤더 끝 기계 앵커 주석 검출"   uv run --quiet "$VERIFY" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
set +e; out=$(uv run --quiet "$VERIFY" ch1 --workspace "$WS" 2>&1); set -e
if grep -q 'FAIL.*원시HTML.*<!-- v=1 t=30 -->' <<<"$out"; then
  printf '  \033[1;32m✓\033[0m FAIL 원인이 원시HTML (조각 위치 표시)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 원시HTML 원인 아님\n'; echo "$out"
fi
fresh rawhtml2
printf '\n<a id="x"></a>\n\n본문 줄바꿈<br>태그.\n' >> "$WS/docs/ch1-01-overview.md"
expect 2 "<a id>·<br> 검출"             uv run --quiet "$VERIFY" ch1 --workspace "$WS"
fresh notraw
cat >> "$WS/docs/ch1-01-overview.md" <<'EOF'

원본 영상: <https://youtu.be/FIXTURE0001> · 메일 <someone@example.com> · 부등호 a < b, 5<7.

코드 속 HTML 은 글자 그대로가 의도다: `<a id="x"></a>` 와 `<!-- 주석 -->`, 제네릭 `List<String>`.

```html
<details><summary>펼치기</summary><!-- 코드 --></details>
```
EOF
expect 0 "자동 링크·인라인 코드·펜스는 오탐 없음" uv run --quiet "$VERIFY" ch1 --workspace "$WS"
printf '\n<details>\n<summary>긴 출력</summary>\n\n접힌 내용.\n\n</details>\n' >> "$WS/docs/ch1-01-overview.md"
expect 2 "<details> 는 기본 금지"        uv run --quiet "$VERIFY" ch1 --workspace "$WS"
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "course.yaml"
p.write_text(p.read_text().replace("verify:\n", "verify:\n  allow_html_tags: [details, summary]\n"))
EOF
expect 0 "verify.allow_html_tags 로 명시 허용" uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[35] 숨김 주석 [//]: # (…) — 이스케이프 규칙과 노출 검출"
# 링크 참조 정의의 (…) title 은 괄호를 품을 수 없다. 괄호를 지우면 근거가 바뀌므로
# 괄호가 있으면 큰따옴표 title "…" 로 쓴다 (안의 " 와 \ 는 백슬래시 이스케이프).
TOTAL=$((TOTAL + 1))
if python3 - "$ROOT" <<'EOF'
import sys
sys.path.insert(0, f"{sys.argv[1]}/scripts/lib")
from l2m import hidden_note, parse_hidden_note
cases = {
    "src: frame v=1 t=43": '[//]: # (src: frame v=1 t=43)',
    "src: web https://a.b/c (2026-11-28 확인)": '[//]: # "src: web https://a.b/c (2026-11-28 확인)"',
    'src: 인용 "따옴표" (괄호)': '[//]: # "src: 인용 \\"따옴표\\" (괄호)"',
    "src: C:\\path\\(x)": '[//]: # "src: C:\\\\path\\\\(x)"',
    "src: cell.7 [화면]": '[//]: # (src: cell.7 [화면])',
}
bad = {k: hidden_note(k) for k, v in cases.items() if hidden_note(k) != v}
bad |= {k: parse_hidden_note(hidden_note(k)) for k in cases if parse_hidden_note(hidden_note(k)) != k}
# 손으로 쓴 다른 유효 형식도 읽는다
bad |= {k: parse_hidden_note(k) for k, v in {
    "[//]: # (src: a \\(b\\))": "src: a (b)", "[//]: # 'src: a (b)'": "src: a (b)"}.items()
    if parse_hidden_note(k) != v}
if parse_hidden_note("[//]: # (src: a (b))") is not None:
    bad["unescaped"] = "괄호 안 괄호를 정의로 읽음"
print(bad) if bad else None
sys.exit(1 if bad else 0)
EOF
then
  printf '  \033[1;32m✓\033[0m hidden_note ↔ parse_hidden_note 왕복 (괄호→큰따옴표, \\ " 이스케이프)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 숨김 주석 이스케이프 규칙 불일치\n'
fi
fresh notefmt
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "ch1-01-overview.md"
p.write_text(p.read_text().replace("[//]: # (src: slides/ch1.pdf p.1)",
                                   "[//]: # (src: slides/ch1.pdf p.1 (표지))"))
EOF
expect 2 "괄호 안 괄호 — 정의가 깨져 노출" uv run --quiet "$VERIFY" ch1 --workspace "$WS"
fresh noteglue
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "ch1-01-overview.md"
p.write_text(p.read_text().replace("구성 요소를 설명한다.",
                                   "구성 요소를 설명한다.\n[//]: # (src: frame v=1 t=40)"))
EOF
expect 2 "문단에 빈 줄 없이 붙은 주석 — 노출" uv run --quiet "$VERIFY" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
set +e; out=$(uv run --quiet "$VERIFY" ch1 --workspace "$WS" 2>&1); set -e
if grep -q 'FAIL.*숨김주석.*빈 줄 없이' <<<"$out"; then
  printf '  \033[1;32m✓\033[0m FAIL 원인이 숨김주석 배치\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 숨김주석 원인 아님\n'; echo "$out"
fi
fresh noteok
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "ch1-01-overview.md"
p.write_text(p.read_text().replace(
    "구성 요소를 설명한다.",
    "구성 요소를 설명한다.\n\n[//]: # \"src: web https://example.com (2026-11-28 확인)\"\n[//]: # (불일치: 자료 구버전)"))
EOF
expect 0 "큰따옴표 title·연속 주석은 PASS" uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[36] 문서 안 앵커 링크 — 헤더 자동 앵커에 없는 #앵커 → FAIL(2)"
fresh frag
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "index.md"
p.write_text(p.read_text().replace("#심화-deep-dive", "#deep-dive"))  # 옛 고정 슬러그 = <a id> 가 있어야 동작
EOF
expect 2 "index 의 옛 슬러그 앵커 검출"  uv run --quiet "$VERIFY" ch1 --workspace "$WS"
fresh frag2
printf '\n같은 문서 [위로](#ch1--개요) · [없는 곳](#nowhere)\n' >> "$WS/docs/ch1-01-overview.md"
expect 2 "같은 문서의 없는 #앵커 검출"   uv run --quiet "$VERIFY" ch1 --workspace "$WS"
fresh frag3
printf '\n[위로](#ch1--개요) · [심화](ch1-02-deep-dive.md#%%EC%%8B%%AC%%ED%%99%%94-deep-dive)\n' >> "$WS/docs/ch1-01-overview.md"
expect 0 "유효한 #앵커 (퍼센트 인코딩 포함) PASS" uv run --quiet "$VERIFY" ch1 --workspace "$WS"

echo "[37] migrate-html — 옛 docs 를 merge 없이 새 형식으로 (멱등·dry-run·백업·본문 불변)"
WS="$TMP/migrate"
uv run --quiet "$ROOT/tests/make_fixture.py" --out "$WS" --legacy-docs >/dev/null 2>&1
mkdir -p "$TMP/migrate-orig" && cp "$WS"/docs/*.md "$TMP/migrate-orig/"
expect 2 "이행 전: 원시 HTML·옛 앵커 링크 FAIL" uv run --quiet "$VERIFY" ch1 --workspace "$WS"
expect 0 "dry-run (옮길 수 있는 것만 있으면 exit 0)" uv run --quiet "$L2M" -C "$WS" migrate-html --dry-run
TOTAL=$((TOTAL + 1))
if diff -rq "$TMP/migrate-orig" "$WS/docs" --exclude assets >/dev/null && [[ ! -e "$WS/build/review" ]]; then
  printf '  \033[1;32m✓\033[0m dry-run 은 쓰지도 백업하지도 않음\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m dry-run 이 파일을 바꿈\n'
fi
expect 0 "migrate-html 실행"            uv run --quiet "$L2M" -C "$WS" migrate-html
expect 0 "이행 후 verify PASS"           uv run --quiet "$VERIFY" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
if python3 - "$ROOT" "$WS" "$TMP/migrate-orig" <<'EOF'
import sys, pathlib
sys.path.insert(0, f"{sys.argv[1]}/scripts/lib")
from l2m import raw_html
ws, orig = pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3])
docs = ws / "docs"
ov, dd, ix = ((docs / n).read_text() for n in ("ch1-01-overview.md", "ch1-02-deep-dive.md", "index.md"))
want = [
    "| 정렬 | 음성 [▶ 0:05:00](https://youtu.be/FIXTURE0001?t=300) [▶ 0:05:30](https://youtu.be/FIXTURE0001?t=330) |",
    "| 앵커 | 화면 [▶ 0:05:20](https://youtu.be/FIXTURE0001?t=320) |\n\n[//]: # (src: frame v=1 t=320)\n",
    "- 둘째 항목은 앵커다.\n\n[//]: # (src: frame v=1 t=340)\n",          # 목록 전체 뒤로
    '[//]: # "src: web https://example.com/a (2026-11-28 확인)"',             # 괄호 보존
    "![파이프라인 다이어그램](assets/frames/ch1/t350.jpg)\n\n[//]: # (src: frame v=1 t=350)\n",
    '[//]: # "불일치: 자료는 v2 (구버전)"',
    "`<!-- 이건 코드다 -->`", '<a id="code"></a><!-- 코드 속 HTML -->',       # 코드는 그대로
    "### 예제\n[//]: # (v=1 t=500)\n[▶ 8:18]",                               # 어긋난 앵커 보존
    "## 개요 Overview\n[▶ 0:30]",
]
bad = [w for w in want if w not in ov]
if "```\n\n[//]: # (src: notebooks/ch1.ipynb cell.1)\n" not in dd: bad.append("펜스 뒤 출처")
if "[앞 문서](ch1-01-overview.md#개요-overview)" not in dd: bad.append("문서 간 링크")
for frag in ("#개요-overview", "#예제)", "#예제-1)", "#심화-deep-dive", "#마무리-wrap-up"):
    if frag not in ix: bad.append(f"index {frag}")
if any(raw_html(x) for x in (ov, dd, ix)): bad.append("원시 HTML 잔존")
backups = list((ws / "build" / "review").glob("*/migrate-html-*"))
if len(backups) != 1 or sorted(p.name for p in backups[0].iterdir()) != sorted(p.name for p in orig.iterdir()):
    bad.append(f"백업 {backups}")
elif any((backups[0] / p.name).read_text() != p.read_text() for p in orig.iterdir()):
    bad.append("백업 내용이 원본과 다름")
print(bad) if bad else None
sys.exit(1 if bad else 0)
EOF
then
  printf '  \033[1;32m✓\033[0m 표 안 앵커→▶ 링크, 출처는 블록 뒤 숨김 주석, 괄호 보존, 코드 불변, 링크 재작성, 백업\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 이행 결과 불일치\n'
fi
TOTAL=$((TOTAL + 1))
# 보이는 글자 불변: 원본을 HTML 허용으로, 이행본을 HTML 비허용으로 렌더해 비교 (링크 대상 제외).
# 표 안 앵커는 보이는 ▶ 링크가 되는 것이 의도이므로 그 글자만 뺀다.
if uv run --quiet --no-project --with markdown-it-py python3 - "$TMP/migrate-orig" "$WS/docs" <<'EOF'
import sys, re, html, pathlib
from markdown_it import MarkdownIt
def visible(src, allow_html):
    out = MarkdownIt("commonmark", {"html": allow_html}).enable("table").render(src)
    code = "".join(re.findall(r"<code[^>]*>.*?</code>", out, flags=re.S))
    body = re.sub(r"<code[^>]*>.*?</code>", " ", out, flags=re.S)
    leaked = "&lt;" in body or "[//]" in body
    body = re.sub(r"<!--.*?-->", " ", body, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", " ", body))
    text = re.sub(r"▶ \d+:\d\d:\d\d", " ", text)
    return " ".join(text.split()) + code, leaked
bad = []
for f in sorted(pathlib.Path(sys.argv[1]).glob("*.md")):
    a, _ = visible(f.read_text(), True)
    b, leaked = visible((pathlib.Path(sys.argv[2]) / f.name).read_text(), False)
    if a != b: bad.append(f"{f.name}: 보이는 글자가 바뀜")
    if leaked: bad.append(f"{f.name}: HTML 비허용 렌더에 &lt; 또는 [//] 노출")
print(bad) if bad else None
sys.exit(1 if bad else 0)
EOF
then
  printf '  \033[1;32m✓\033[0m markdown-it: 원본(html 허용)과 이행본(html 비허용)의 보이는 글자 동일, 노출 0\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 렌더 결과가 다르거나 노출됨\n'
fi
cp -R "$WS/docs" "$TMP/migrate-once"
set +e; out=$(uv run --quiet "$L2M" -C "$WS" migrate-html 2>/dev/null); set -e
TOTAL=$((TOTAL + 1))
if grep -q '"changed": \[\]' <<<"$out" && diff -rq "$TMP/migrate-once" "$WS/docs" >/dev/null \
   && [[ "$(ls -d "$WS"/build/review/*/migrate-html-* | wc -l | tr -d ' ')" == "1" ]]; then
  printf '  \033[1;32m✓\033[0m 두 번째 실행은 no-op (멱등, 새 백업 없음)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 재실행이 문서를 바꿈\n'; echo "$out"
fi
fresh migrate_new
set +e; out=$(uv run --quiet "$L2M" -C "$WS" migrate-html 2>/dev/null); set -e
TOTAL=$((TOTAL + 1))
if grep -q '"changed": \[\]' <<<"$out" && [[ ! -e "$WS/build/review" ]]; then
  printf '  \033[1;32m✓\033[0m 이미 새 형식인 docs 에는 no-op\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 새 형식 docs 를 바꿈\n'; echo "$out"
fi
fresh migrate_left
printf '\n<details><summary>접기</summary>내용</details>\n' >> "$WS/docs/ch1-01-overview.md"
expect 1 "옮길 수 없는 HTML 이 남으면 exit 1 (보고)" uv run --quiet "$L2M" -C "$WS" migrate-html --dry-run

echo "[38] sections-sync — 새 형식(▶ 링크)·레거시(헤더 끝 주석)·숨김 앵커 모두 섹션 시간으로"
fresh secsync
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "build" / "ch1" / "notes.md"
t = p.read_text()
t = t.replace("## 개요 Overview\n", "## 개요 Overview <!-- v=1 t=30 -->\n")            # 레거시
t = t.replace("## 마무리 Wrap Up\n", "## 마무리 Wrap Up\n[//]: # (v=1 t=1302)\n")      # 숨김 앵커 우선
p.write_text(t + "\n```\n## 코드 속 헤더\n[▶ 0:01](https://youtu.be/FIXTURE0001?t=1)\n```\n")
EOF
uv run --quiet "$L2M" -C "$WS" sections-sync ch1 >/dev/null
TOTAL=$((TOTAL + 1))
if python3 - "$WS" <<'EOF'
import sys, json, pathlib
m = json.loads((pathlib.Path(sys.argv[1]) / "build" / "ch1" / "manifest.json").read_text())
got = [(s["slug"], s["title"], s["t"]) for s in m["sections"]]
sys.exit(0 if got == [("overview", "개요 Overview", 30), ("deep-dive", "심화 Deep Dive", 700),
                      ("wrap-up", "마무리 Wrap Up", 1302)] else (print(got) or 1))
EOF
then
  printf '  \033[1;32m✓\033[0m 섹션 시간·고정 슬러그 유지 (펜스 속 헤더 제외)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m sections-sync 결과 불일치\n'
fi

echo "[39] output.index: auto — 챕터 문서가 하나면 index.md 를 만들지 않는다"
# 문서 하나짜리 강좌의 index.md 는 링크 하나짜리 페이지다. auto 는 챕터 문서가 2개
# 이상일 때만 index 를 요구하고, 없을 때는 고지·원본 영상 링크를 문서 머리말에서 찾는다.
fresh idx_multi
TOTAL=$((TOTAL + 1))
set +e; out=$(uv run --quiet "$L2M" -C "$WS" index-policy 2>/dev/null); set -e
if python3 -c 'import json,sys; d=json.loads(sys.argv[1]); sys.exit(0 if d["mode"]=="auto" and d["index"] and len(d["docs"])==2 else 1)' "$out"; then
  printf '  \033[1;32m✓\033[0m 기본값 auto + 문서 2개 → index 생성\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 문서 2개인데 index 판정 false\n'; echo "$out"
fi
rm "$WS/docs/index.md"
expect 2 "문서 2개인데 index.md 없음 → FAIL" uv run --quiet "$VERIFY" ch1 --workspace "$WS"

fresh idx_single
# 두 문서를 한 문서로 합치고(split: chapter) index 를 지운 뒤, 고지·원본 링크를 머리말로
python3 - "$WS" <<'EOF'
import sys, pathlib
ws = pathlib.Path(sys.argv[1]); docs = ws / "docs"
a = (docs / "ch1-01-overview.md").read_text()
b = (docs / "ch1-02-deep-dive.md").read_text()
body = a[a.index("## 개요 Overview"):] + "\n" + b[b.index("## 심화 Deep Dive"):]
head = ("# ch1 — Fixture\n\n"
        "> 원본 영상: <https://youtu.be/FIXTURE0001> (fixture). "
        "본 문서는 개인 학습용 내부 보관 자료입니다. 재배포를 금지합니다.\n\n")
(docs / "ch1-01-overview.md").write_text(head + body)
(docs / "ch1-02-deep-dive.md").unlink()
(docs / "index.md").unlink()
y = ws / "course.yaml"
y.write_text(y.read_text().replace("split: section", "split: chapter"))
EOF
TOTAL=$((TOTAL + 1))
set +e; out=$(uv run --quiet "$L2M" -C "$WS" index-policy 2>/dev/null); set -e
if python3 -c 'import json,sys; d=json.loads(sys.argv[1]); sys.exit(0 if d["mode"]=="auto" and not d["index"] else 1)' "$out"; then
  printf '  \033[1;32m✓\033[0m 챕터 1개·문서 1개 → index 만들지 않음\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 단일 문서인데 index 판정 true\n'; echo "$out"
fi
expect 0 "index 없음 + 머리말 고지·링크 → PASS (상단 index 링크 REVIEW 없음)" \
  uv run --quiet "$VERIFY" ch1 --workspace "$WS"
cp "$WS/docs/ch1-01-overview.md" "$TMP/idx_single.md"
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "ch1-01-overview.md"
p.write_text("\n".join(l for l in p.read_text().splitlines() if not l.startswith("> 원본 영상")) + "\n")
EOF
expect 1 "머리말 고지·링크 누락 → REVIEW" uv run --quiet "$VERIFY" ch1 --workspace "$WS"
TOTAL=$((TOTAL + 1))
set +e; out=$(uv run --quiet "$VERIFY" ch1 --workspace "$WS" 2>&1); set -e
if grep -q 'REVIEW.*머리말에 재배포 금지 고지 없음' <<<"$out" && grep -q 'REVIEW.*원본 영상 링크 없음' <<<"$out"; then
  printf '  \033[1;32m✓\033[0m REVIEW 원인이 머리말의 고지·원본 영상 링크\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m REVIEW 원인 불일치\n'; echo "$out"
fi
cp "$TMP/idx_single.md" "$WS/docs/ch1-01-overview.md"
printf '# 목차\n\n> 재배포를 금지합니다.\n\n- [문서](ch1-01-overview.md)\n' > "$WS/docs/index.md"
expect 1 "index 를 안 만드는 강좌에 남은 index.md → REVIEW" uv run --quiet "$VERIFY" ch1 --workspace "$WS"
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "course.yaml"
p.write_text(p.read_text().replace("split: chapter", "split: chapter\n  index: true"))
EOF
TOTAL=$((TOTAL + 1))
set +e; out=$(uv run --quiet "$L2M" -C "$WS" index-policy 2>/dev/null); set -e
if python3 -c 'import json,sys; d=json.loads(sys.argv[1]); sys.exit(0 if d["mode"]=="explicit" and d["index"] else 1)' "$out"; then
  printf '  \033[1;32m✓\033[0m output.index: true 명시 → 단일 문서라도 index 사용\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 명시값을 따르지 않음\n'; echo "$out"
fi
expect 1 "index: true 인데 문서 상단 목차 링크 없음 → REVIEW" uv run --quiet "$VERIFY" ch1 --workspace "$WS"
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "docs" / "ch1-01-overview.md"
p.write_text("[목차](index.md)\n\n" + p.read_text())
EOF
expect 0 "index: true + 목차 링크 → PASS" uv run --quiet "$VERIFY" ch1 --workspace "$WS"

fresh idx_false
# 문서 2개라도 index: false 를 명시하면 index 를 요구하지 않는다 — 전에는 REVIEW 가 떴다
python3 - "$WS" <<'EOF'
import sys, pathlib
ws = pathlib.Path(sys.argv[1]); docs = ws / "docs"
note = ("> 원본 영상: <https://youtu.be/FIXTURE0001>. "
        "본 문서는 개인 학습용 내부 보관 자료입니다. 재배포를 금지합니다.\n\n")
for name in ("ch1-01-overview.md", "ch1-02-deep-dive.md"):
    p = docs / name
    t = p.read_text().replace("[목차](index.md) | ", "").replace(" | [목차](index.md)", "")
    i = t.index("\n## ") + 1
    p.write_text(t[:i] + note + t[i:])
(docs / "index.md").unlink()
y = ws / "course.yaml"
y.write_text(y.read_text().replace("split: section", "split: section\n  index: false"))
EOF
expect 0 "index: false 명시 + 문서 2개 → index 없이 PASS" uv run --quiet "$VERIFY" ch1 --workspace "$WS"
fresh idx_bad
python3 - "$WS" <<'EOF'
import sys, pathlib
y = pathlib.Path(sys.argv[1]) / "course.yaml"
y.write_text(y.read_text().replace("split: section", "split: section\n  index: maybe"))
EOF
expect 1 "output.index 잘못된 값 → validate 실패" uv run --quiet "$L2M" -C "$WS" validate

echo "[40] 흡수된 챕터 제목 — 원래 마크 길이로 고르고 일반 제목 제외, course.yaml 로 제목만 고정"
# 실측(mattpocock-skills, 22분 영상): YouTube 챕터 13개를 chapter_min_sec 300 으로 흡수하자
# 쌍별 병합이 누적 조각 길이로 제목을 골라 0~755초 문서(마크 7개)의 제목·파일명·H1 이
# 첫 마크 "오프닝" 이 될 뻔했다. 제안 파일을 고쳐 --confirm 한 우회는 chapters 단계가
# 다시 돌면 되돌아갔다.
fresh chtitle
python3 - "$WS" <<'EOF'
import sys, json, pathlib
ws = pathlib.Path(sys.argv[1])
(ws / "course.yaml").write_text("""schema_version: 1
title: "Fixture 해설 영상"
language: ko
videos:
  - url: "https://youtu.be/FIXTURE0001"
content_type: talk
chapter_min_sec: 300
materials: []
""", encoding="utf-8")
media = ws / "build" / "media"; media.mkdir(parents=True, exist_ok=True)
marks = [(0, "오프닝"), (60, "맷 포칵은 누구인가"), (110, "그래서 맷 스킬이 뭔데?"),
         (207, "gstack, pstack, 그리고 맷"), (285, "특징 1: 일 시작 전에 질문 폭격"),
         (486, "특징 2: 우리끼리 쓰는 단어장"), (562, "특징 3: 기억은 이슈 트래커에"),
         (755, "실전: 투두앱에 반복 할 일 붙이기"), (1075, "원리가 좋은 스킬 하나 더"),
         (1126, "정직하게 덧붙일 점"), (1180, "그래서, 두 스킬 중 누가 유리할까"),
         (1230, "하네스의 원리: 기억은 바깥에 둔다"), (1304, "정리")]
(media / "info.json").write_text(json.dumps({"duration": 1351, "chapters": [
    {"title": t, "start_time": s} for s, t in marks]}, ensure_ascii=False))
(media / "transcript.txt").write_text(
    "".join(f"[{t}] 구간 {t}초의 해설 문장입니다.\n" for t in range(0, 1351, 15)), encoding="utf-8")
EOF
expect 0 "chapters 확정 (YouTube 챕터 13개 → 흡수)" uv run --quiet "$ROOT/scripts/chapters.py" --workspace "$WS"
TOTAL=$((TOTAL + 1))
if python3 - "$WS" <<'EOF'
import sys, json, pathlib
ch = json.loads((pathlib.Path(sys.argv[1]) / "build" / "chapters.json").read_text())["chapters"]
got = [(c["t_start"], c["t_end"], c["title"], len(c["marks"])) for c in ch]
# ch1 은 0~755초 마크 7개 — 가장 긴 원래 마크(285~486초, 201초)의 제목. "오프닝" 이 아니다.
sys.exit(0 if got == [(0, 755, "특징 1: 일 시작 전에 질문 폭격", 7),
                      (755, 1351, "실전: 투두앱에 반복 할 일 붙이기", 6)] else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m 흡수된 챕터 제목 = 가장 긴 원래 마크 (누적 조각의 첫 마크 "오프닝" 아님)\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 흡수된 챕터 제목 불일치\n'; cat "$WS/build/chapters.json"
fi
TOTAL=$((TOTAL + 1))
if python3 - "$ROOT" <<'EOF'
import sys
sys.path.insert(0, f"{sys.argv[1]}/scripts/lib")
from l2m import is_generic_title, merge_short_chapters
generic = ["오프닝", "Intro", "1. 인트로", "0:00 Opening", "Outro 🎬", "마무리!", "엔딩", "Part 2 - Wrap-up"]
content = ["인트로: 왜 하네스인가", "특징 1: 일 시작 전에 질문 폭격", "정리하는 습관", "Introduction to RAG"]
def chs(*spec):
    out, t = [], 0
    for title, span in spec:
        out.append({"title": title, "t_start": t, "t_end": t + span}); t += span
    return out
# 가장 긴 조각이 일반 제목이면 건너뛴다 / 모두 일반 제목이면 그중 가장 긴 것 / 동률이면 앞 조각
a = merge_short_chapters(chs(("오프닝", 250), ("요점", 40), ("Outro", 30)), 400)
b = merge_short_chapters(chs(("Intro", 120), ("Outro", 90)), 400)
c = merge_short_chapters(chs(("앞", 100), ("뒤", 100)), 400)
# 흡수되지 않은 챕터는 일반 제목이라도 그대로 (사용자가 나눈 경계)
d = merge_short_chapters(chs(("Intro", 600), ("본론", 900)), 300)
ok = (all(is_generic_title(x) for x in generic) and not any(is_generic_title(x) for x in content)
      and [x["title"] for x in a] == ["요점"] and [x["title"] for x in b] == ["Intro"]
      and [x["title"] for x in c] == ["앞"] and [x["title"] for x in d] == ["Intro", "본론"]
      and all("_pieces" not in x for x in a + b + c + d))
sys.exit(0 if ok else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m 일반 제목(오프닝·Intro·Outro…) 제외, 전부 일반이면 가장 긴 것, 동률은 앞, 미흡수 챕터 불변\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 제목 선택 규칙 불일치\n'
fi

# 영구 고정: chapters: 에 t_start 없이 title 만 — 경계·마크는 자동 그대로, 제목만 덮어쓴다
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "course.yaml"
p.write_text(p.read_text() + """chapters:
  - title: "Matt Pocock 스킬의 정체와 세 가지 특징"
  - title: ~
""")
EOF
expect 0 "제목만 고정한 chapters: 는 validate 통과" uv run --quiet "$L2M" -C "$WS" validate
expect 0 "chapters 재실행 (제목 고정 적용)"         uv run --quiet "$ROOT/scripts/chapters.py" --workspace "$WS"
uv run --quiet "$ROOT/scripts/split_transcript.py" --workspace "$WS" >/dev/null
for c in ch1 ch2; do mkdir -p "$WS/build/$c"; echo '[]' > "$WS/build/$c/frames.json"; done
expect 0 "manifest 재생성"                          uv run --quiet "$ROOT/scripts/build_manifest.py" --workspace "$WS"
TOTAL=$((TOTAL + 1))
if python3 - "$WS" <<'EOF'
import sys, json, pathlib
b = pathlib.Path(sys.argv[1]) / "build"
data = json.loads((b / "chapters.json").read_text())
ch = data["chapters"]
m1 = json.loads((b / "ch1" / "manifest.json").read_text())
m2 = json.loads((b / "ch2" / "manifest.json").read_text())
sys.exit(0 if data["source"] == "youtube+titles"
         and [(c["t_start"], c["t_end"], c["title"], len(c["marks"])) for c in ch] == [
             (0, 755, "Matt Pocock 스킬의 정체와 세 가지 특징", 7),
             (755, 1351, "실전: 투두앱에 반복 할 일 붙이기", 6)]
         and m1["title"] == "Matt Pocock 스킬의 정체와 세 가지 특징"
         and m1["doc_slug"] == "matt-pocock-스킬의-정체와-세-가지-특징"
         and m2["doc_slug"] == "실전-투두앱에-반복-할-일-붙이기" else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m 제목 고정: 경계·마크 유지, ~ 는 자동 제목, manifest title·doc_slug 가 따라감\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 제목 고정 결과 불일치\n'; cat "$WS/build/chapters.json"
fi

# 파일명·H1 이 챕터 제목과 어긋나면 verify `제목` REVIEW
python3 - "$WS" <<'EOF'
import sys, pathlib
ws = pathlib.Path(sys.argv[1]); docs = ws / "docs"; docs.mkdir(exist_ok=True)
body = ("> 원본 영상: <https://youtu.be/FIXTURE0001>. 본 문서는 개인 학습용 내부 보관 자료입니다. "
        "재배포를 금지합니다.\n\n## 1.1 오프닝\n[▶ 0:00:00](https://youtu.be/FIXTURE0001?t=0)\n\n본문입니다.\n")
(docs / "ch1-01-matt-pocock-스킬의-정체와-세-가지-특징.md").write_text(
    "# Matt Pocock 스킬의 정체와 세 가지 특징\n\n" + body, encoding="utf-8")
(docs / "ch2-01-오프닝.md").write_text("# 오프닝\n\n" + body.replace("1.1 오프닝", "2.1 실전")
    .replace("t=0)", "t=755)").replace("0:00:00", "0:12:35"), encoding="utf-8")
EOF
TOTAL=$((TOTAL + 1))
set +e; uv run --quiet "$VERIFY" ch1 --workspace "$WS" > "$TMP/chtitle-ch1.out" 2>&1
uv run --quiet "$VERIFY" ch2 --workspace "$WS" > "$TMP/chtitle-ch2.out" 2>&1; set -e
if ! grep -q "제목" "$TMP/chtitle-ch1.out" \
   && grep -q "REVIEW.*제목: ch2-01-오프닝.md: 파일명" "$TMP/chtitle-ch2.out" \
   && grep -q "REVIEW.*제목: ch2-01-오프닝.md: H1 '오프닝'" "$TMP/chtitle-ch2.out"; then
  printf '  \033[1;32m✓\033[0m verify 제목: 일치하면 조용, 파일명·H1 이 챕터 제목과 다르면 REVIEW\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m verify 제목 검사 불일치\n'; grep -h "제목" "$TMP"/chtitle-ch*.out
fi

# 경계가 바뀌어 개수가 안 맞으면 엉뚱한 챕터에 제목을 붙이지 않고 멈춘다
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "course.yaml"
p.write_text(p.read_text().replace("chapter_min_sec: 300", "chapter_min_sec: 2000"))
EOF
expect 1 "제목 고정 개수 ≠ 챕터 개수 → chapters 실패" uv run --quiet "$ROOT/scripts/chapters.py" --workspace "$WS"
python3 - "$WS" <<'EOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "course.yaml"
p.write_text(p.read_text().replace("chapter_min_sec: 2000", "chapter_min_sec: 300")
             .replace("  - title: ~\n", "  - title: ~\n    t_start: 755\n"))
EOF
expect 1 "t_start 가 일부만 있는 chapters: → validate 실패" uv run --quiet "$L2M" -C "$WS" validate

echo "[41] talk notes_ratio 는 화면 원문을 세지 않는다 (출처 프레임 OCR 과 대조)"
# 실측(mattpocock-skills): GitHub SKILL.md 영문 인용·라벨 표·터미널 화면이 노트에 그대로
# 실려 당시 talk 상한 0.75 를 구조적으로 넘었다(2.12·2.71). 전사에서 오지 않은 글자다. 단,
# 블록 종류만으로 빼면 LLM 이 정리한 표·🎙 해석까지 빠져 분량 팽창을 숨긴다 — 출처가
# 가리키는 프레임 OCR 과 줄 단위로 겹치는 것만 뺀다.
fresh screenratio
python3 - "$WS" <<'EOF'
import sys, json, pathlib
ws = pathlib.Path(sys.argv[1]); ch = ws / "build" / "ch1"
(ws / "course.yaml").write_text("""schema_version: 1
title: "Fixture 해설 영상"
language: ko
videos:
  - url: "https://youtu.be/FIXTURE0001"
content_type: talk
materials: []
""", encoding="utf-8")
(ch / "frames_ocr").mkdir(parents=True, exist_ok=True)
quotes = ["Break the work into tracer bullet tickets.",
          "Each slice cuts a narrow but complete path through every layer.",
          "A completed slice is demoable or verifiable on its own.",
          "Each slice is sized to fit in a single fresh context window."]
(ch / "frames_ocr" / "0001.txt").write_text(
    "SOURCE GITHUB.COM/MATTPOCOCK/SKILLS\n3. Draft vertical slices\n" + "\n".join(quotes) + "\n",
    encoding="utf-8")
(ch / "frames_ocr" / "0002.txt").write_text("완전히 다른 화면\n", encoding="utf-8")
(ch / "manifest.json").write_text(json.dumps({"frames": [
    {"file": "frames/0001.jpg", "t": 851, "kind": "unknown", "ocr": "frames_ocr/0001.txt"},
    {"file": "frames/0002.jpg", "t": 900, "kind": "unknown", "ocr": "frames_ocr/0002.txt"}]}))
say = "화자는 티켓을 층별이 아니라 기능 단위로 자르라고 설명합니다. "
(ch / "transcript.txt").write_text(
    "".join(f"[{800 + i}] {say}\n" for i in range(30)), encoding="utf-8")
verbatim = "\n".join(f'- "{q}"' for q in quotes)
notes = f"""# 실전

## 2.1 티켓 나누기
[▶ 0:13:20](https://youtu.be/FIXTURE0001?t=800)

{say * 8}

{verbatim}

[//]: # (src: frame v=1 t=851)

| 단계 | 화자의 비유 |
|---|---|
| Draft vertical slices | 케이크를 층별이 아니라 한 조각 안에 모든 층이 들어가게 자른다는 비유입니다 |

[//]: # (src: frame v=1 t=851)

> 🎙 화자 해석: 이번 시연에서 1번 티켓만 끝나도 매일 반복되는 할 일을 바로 써 볼 수 있다고 말합니다.

[//]: # (src: frame v=1 t=851)

```text
> /to-tickets
● Write(.scratch/recurring-todos/tickets.md)
  └ Wrote 40 lines to .scratch/recurring-todos/tickets.md
```

{verbatim}

[//]: # (src: frame v=1 t=900)
"""
(ch / "notes.md").write_text(notes, encoding="utf-8")
EOF
TOTAL=$((TOTAL + 1))
if python3 - "$ROOT" "$WS" <<'EOF'
import sys, json, subprocess, pathlib
root, ws = sys.argv[1], pathlib.Path(sys.argv[2])
sys.path.insert(0, f"{root}/scripts/lib")
from l2m import screen_verbatim_lines, frame_ocr_lookup
ch = ws / "build" / "ch1"
lines = (ch / "notes.md").read_text().split("\n")
frames = json.loads((ch / "manifest.json").read_text())["frames"]
drop = screen_verbatim_lines(lines, frame_ocr_lookup(ch, frames))
dropped = [lines[k] for k in sorted(drop)]
quotes_first = [l for l in lines[:20] if l.startswith('- "')]
fence = [l for l in lines if l.startswith(("```", "> /to-", "● Write", "  └"))]
# 뺀 것: 출처 프레임 OCR 과 겹치는 원문 인용 4줄 + 코드 블록 전체
# 남긴 것: 같은 프레임 출처지만 화자 비유를 정리한 표·🎙 해석, 다른 프레임(OCR 불일치)을 가리킨 인용
ok = (dropped == quotes_first + fence
      and not any("🎙" in l or "케이크" in l or "단계 |" in l for l in dropped))
def ratio(ct):
    y = ws / "course.yaml"
    y.write_text(y.read_text().replace("content_type: talk", f"content_type: {ct}")
                 .replace("content_type: mixed", f"content_type: {ct}"))
    out = subprocess.run(["uv", "run", "--quiet", f"{root}/scripts/lib/l2m.py", "-C", str(ws),
                          "notes-ratio", "ch1"], capture_output=True, text=True).stdout
    return json.loads(out)
talk, lect = ratio("talk"), ratio("mixed")
ratio("talk")
want = len("\n".join(dropped)) + 1
ok = ok and talk["screen_chars"] > 0 and abs(talk["screen_chars"] - want) <= len(dropped) \
    and talk["prose_chars"] + talk["screen_chars"] == lect["prose_chars"] \
    and lect["screen_chars"] == 0 and talk["verdict"] == "ok" and lect["verdict"] == "high"
# 기본 범위: talk 0.4~2.0 (오너 결정), 강의는 0.5~0.7 그대로
ok = ok and talk["band"] == [0.4, 2.0] and lect["band"] == [0.5, 0.7]
# course.yaml 에 직접 적은 범위가 기본값보다 우선한다 (옛 talk 값을 적어 둔 워크스페이스)
y = ws / "course.yaml"
base = y.read_text()
y.write_text(base + "verify:\n  notes_ratio: [0.4, 0.75]\n")
pinned = json.loads(subprocess.run(["uv", "run", "--quiet", f"{root}/scripts/lib/l2m.py", "-C", str(ws),
                                    "notes-ratio", "ch1"], capture_output=True, text=True).stdout)
y.write_text(base)
ok = ok and pinned["band"] == [0.4, 0.75]
if not ok:
    print(dropped, talk, lect, file=sys.stderr)
sys.exit(0 if ok else 1)
EOF
then
  printf '  \033[1;32m✓\033[0m talk: OCR 과 겹치는 원문 인용·코드 블록만 제외, 정리 표·🎙·출처 불일치 인용은 센다 / 강의 측정은 불변 / 기본 범위 talk 0.4~2.0·강의 0.5~0.7, 명시값 우선\n'; PASS=$((PASS + 1))
else
  printf '  \033[1;31m✗\033[0m 화면 원문 제외 판정 불일치\n'
fi

echo
echo "결과: $PASS/$TOTAL 통과"
[[ "$PASS" == "$TOTAL" ]] || exit 1
