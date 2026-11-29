---
description: 2단 검증 — 결정론 검사(스크립트) 통과 후 LLM 의미 검사
argument-hint: "chN"
---

# /lecture2md:verify $ARGUMENTS

## 1단 — 결정론 검사 (exit code 가 게이트)

```bash
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" validate
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/verify_checks.py" $ARGUMENTS
```

검사 항목: 원본불변 / 분할무결성(과분할·없는 헤더 앵커로 가는 링크 포함) / 제목 /
앵커형식 / provenance / 전사품질 / 분량·커버리지 / 프레임활용 / 문체 / 시크릿 / 하드랩 /
원시HTML·숨김주석 / 실습완성.
`제목` 은 마크가 합쳐진 챕터(manifest `doc_slug`)의 파일명·H1 이 챕터 제목(manifest
`title`)과 다르면 REVIEW 다 (챕터 제목을 다시 정한 뒤 merge 를 다시 돌리지 않은 경우).
`원시HTML` 은 docs·index 의 `<a id>`·`<!-- -->`·태그(펜스·인라인 코드 밖)를,
`숨김주석` 은 렌더링에 노출되는 `[//]: # (…)` (괄호 미이스케이프, 문단에 붙음)를
FAIL 로 잡는다.
`문체` 는 코드 블록·인용·헤더·표 밖 문장 어미(`-니다.` 대 `-다.`)를 세어
`style.register` 와 다른 어미가 3문장·5% 이상이면 REVIEW 다 (고칠 몫: merge).
`실습완성` 은 완성본 존재·잔여 빈칸·본문 통합(FAIL) 외에 **구문 오류(FAIL)**,
미정의 이름·잔여 의심 셀, **근거 표식 없는 셀·표식 없는 추정 문구·`[화면]`
주장인데 OCR 에 없는 문구**(`l2m.py fill-audit`), 맥락 작성/영상과 다름 셀의
**가시 경고(`> ⚠️`) 누락**, 실행 출력 미반영(각 REVIEW)까지 본다.
- **exit 2 (FAIL)**: 결과를 보고하고 **2단으로 진행하지 말라.** 원인별 수정
  주체를 안내 (원시 HTML 이 든 기존 문서 → `l2m.py migrate-html` (merge 재실행 없이
  손 편집 보존), 문서 결함·하드랩·과분할 → `/lecture2md:merge` 재실행,
  실습완성(미실행·잔여 빈칸·구문 오류·본문 미통합) → `/lecture2md:fill-materials`
  후 make-notes·merge 재실행, 원본 오염 → 사용자 확인).
- REVIEW 중 근거 표식·추정 문구는 fill-materials 가, 가시 경고·출력 반영은
  merge 가 고칠 몫이다 — 보고에 주체를 적어라.
- **exit 1 (REVIEW)**: `build/logs/review-$ARGUMENTS.md` 에 누적됨을 보고하고 2단 진행.
- **exit 0 (PASS)**: 2단 진행.

## 2단 — LLM 의미 검사 (1단 통과 후)

기계로 판단 불가한 의미 검사만 수행한다:

1. **[통합누락]** `{{paths.build}}/$ARGUMENTS/ingested/*.md` 각 자료의 핵심
   내용이 docs/ 문서에 실제로 반영됐는지 **의미 대조** (provenance 숨김 주석
   존재만으로 판단하지 말고 내용 기준). 반영 안 된 자료·섹션을 나열.
2. **[정합성]** transcript 에서 5~8개 구간을 표본 추출해 해당 docs 서술과
   대조. 사실 왜곡·수치 오류·코드 불일치 의심 구간을 표시.
   실습 코드는 `[화면]` 셀 2~3개를 골라 해당 t 의 OCR 프레임과 **문자 단위**로
   대조한다 (fill-audit 은 문구 존재만 보고, 값·연산자 차이는 못 본다).
3. **[앵커표본]** 섹션 3개를 골라 앵커 t 시점의 transcript 내용과 섹션
   주제가 일치하는지 확인.
4. **[시각자료]** 시연을 서술하는 섹션(명령을 실행하고, 에이전트가 단계를
   진행하고, 결과가 화면에 나왔다고 적은 섹션) 중 **이미지가 하나도 없는**
   섹션을 나열하고, 그 구간의 `kind` ≠ `footage` 프레임 t 를 후보로 함께 적는다.
   프레임은 열지 않는다 — 문서 본문과 manifest 만으로 판단한다. 기준은
   `${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/frames.md` B, 고칠 몫은
   `/lecture2md:add-frames`. (결정론 검사는 문서 이미지가 0개일 때만 잡는다 —
   시연 위주인지는 기계로 가를 수 없어서다.)
5. **[문체]** `l2m.py get style.register` 를 확인하고, 섹션 3개에서 본문 문단을
   표본으로 읽어 문체가 한 가지로 일관된지 본다 (기준:
   `${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/style.md`). 1단은 어미만 센다 —
   여기서는 `polite` 문서에 해요체가 섞였는지, 🎙 블록·`> ⚠️` 안내처럼 1단이 세지
   않는 인용 블록 안 서술, 어미를 바꾸다 확정·추측 구분이 뭉개진 문장을 본다.
   따옴표 인용·코드·헤더·명사형 조각은 대상이 아니다.

## 결과 기록

2단에서 발견한 REVIEW 항목을 `{{paths.build}}/logs/review-$ARGUMENTS.md` 에
**append** 하라 (형식: `- [통합누락|정합성|앵커표본|시각자료|문체] <내용> (근거: ...)`).
자동 수정하지 말 것 — Phase 4 에서 일괄 수동 처리한다.

최종 보고: 1단 exit code, 2단 항목별 결과, 누적 REVIEW 총 건수.
