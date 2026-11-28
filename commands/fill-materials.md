---
description: 빈칸 실습 자료(role fill)를 영상 근거로 채움 — 없으면 자동 스킵
argument-hint: "chN"
---

# /lecture2md:fill-materials $ARGUMENTS

fill 자료(빈칸 ipynb, 스켈레톤 코드)를 영상 근거로 채우고, 채운 결과를
**정규화 md 로도 내보내 make-notes·merge 가 정본 근거로 소비**하게 한다.

**fill 여부는 선언이 아니라 기계 검출로 정해진다.** `l2m.py materials` 는
notebook/code 자료의 빈칸 셀(빈 셀·주석만 있는 셀·본문 없는 `def`·`pass`
만 있는 함수·`foo(\n\n)` 빈 호출·구문 오류 셀·**주석 슬롯**(단계 주석 아래가
코드 없이 비어 있는 자리)·TODO 표식)을 세어, `role: reference` 로 선언됐어도
빈칸이 있으면 `role: fill` 로, `fill` 로 선언됐어도 빈칸이 0 이면 `reference` 로
돌려준다(`declared_role` 에 선언값, `blanks`·`blank_cells` 에 검출 결과). course.yaml 주석에 "완성본"이라 적혀 있어도 그
말을 믿지 말 것 — 사람이 잘못 선언해 빈칸 노트북이 통째로 스킵된 사고가 이
규칙의 출처다.

**이 커맨드는 `make-notes` 보다 먼저 실행된다** — 노트가 코드 블록을 쓸 때
완성된 자료가 이미 있어야 하기 때문이다 (순서: ingest → fill-materials →
make-notes → merge → verify).

## 진입 검증 (필수)

```bash
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" validate
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" materials --ch $ARGUMENTS --role fill
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" blanks <fill 자료 경로>
```

**두 번째 명령 결과가 빈 목록이면 "fill 자료 없음 — 스킵" 을 보고하고 즉시
종료하라.** (배치에서 이 케이스는 정상이다.) 목록에 `declared_role: reference`
항목이 있으면 stderr 의 `[l2m] notice` 를 그대로 보고에 옮겨 사용자가
선언 오류를 알게 하라.

세 번째 명령이 채울 범위의 정본이다:
- `items[]` — 확정 빈칸 (`cell` 은 nbformat cells 배열의 0-기반 인덱스).
  `kind: comment-slot` 이면 `slots[]` 에 비어 있는 단계 주석이 적혀 있다.
  `trailing: true` 는 markdown 헤더(또는 노트북 끝) 직전의 꼬리 빈 셀이다 —
  아래 "채울 범위" 3번 참조.
- `suspects[]` — 빈칸으로 세지는 않았지만 채워야 실행되는 후보:
  `undefined-name`(노트북 어디에서도 정의되지 않는 이름을 참조),
  `unused-local`(return 없는 함수 안에서 대입만 하고 읽지 않는 변수 —
  `prompt = ...` 로 끝나고 LLM 호출이 빠진 노드 함수). 하나씩 열어 판단한다.

## 근거 수집 — 전사 전체를 뒤지지 말 것

```bash
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" fill-context $ARGUMENTS [--cells 9,33] [--after <초>]
```

빈칸·의심 셀마다 셀의 식별자·주석·직전 markdown 헤더를 검색어로 삼아
**전사에서 일치가 가장 밀집한 구간**(기본 4분 창)과 그 창의 OCR 프레임을 잘라
markdown 으로 준다. 셀을 순서대로 채우면서 `--after` 에 직전 셀의 t 를 주면
앞으로만 검색해 오매칭이 준다. 창의 프레임 중 `kind=code` 는 반드시 Read 로
열어 화면의 코드와 대조하라 — 코드 화면이 있는데 음성으로 재구성하는 것은
근거 등급을 스스로 낮추는 일이다. "전사에서 검색어 일치 구간 없음" 이 나오면
그 셀은 영상 미등장 후보다 (앞뒤 셀의 t 사이를 직접 훑어 한 번 더 확인).

## 규율

- **원본 불변**: 원본은 `sources/` 에서 읽기만 하고, 결과는
  `{{paths.build}}/$ARGUMENTS/` 에 쓴다. 예:
  `sources/notebooks/ch1.ipynb` → `build/ch1/practice_filled.ipynb`
  (한 챕터에 fill 자료가 여럿이면 `practice_filled-<원본stem>.<ext>`)
- **근거 우선순위**: 코드 화면(OCR 프레임) > 자료 원문(노트북의 정답 셀·
  슬라이드 pdf) > 강사 음성 > 맥락. 충돌하면 화면이 이긴다 — 내레이션이
  "3보다 크면" 이라 해도 화면이 `>= 3` 이면 `>= 3` 이다.
- **ipynb 구조 보호**: NotebookEdit 도구(또는 nbformat)로 **셀 단위 수정**만
  한다. json 을 통째로 재작성하지 말 것 (구조 파손 방지 §8.4).
  먼저 원본을 build/ 로 복사한 뒤 사본을 셀 단위로 수정하라.
- **원본 파손 복구**: 셀이 헤더/본문 중복 붙여넣기·base64 blob 오염 같은
  파손 상태면 복구하되, 셀 상단에 `# ⚠ 원본 파손 복구: <무엇을 어떻게>` 를
  남긴다 (verify 가 원본과 diff 할 때 의도된 변경임을 알아야 한다).
- **실행 불가 셀**: 환경 의존 등으로 실행이 안 되는 셀은 셀 태그(metadata.tags)에
  `skip-execute` 를 추가하고 이유를 셀 상단 주석으로 남긴다.

## 근거 표식 (필수 — 기계 판독 계약)

채운 셀마다 **근거 등급**을 셀 주석으로 남긴다. `l2m.py fill-audit` 과 verify
`실습완성` 이 이 표식을 정규식으로 읽으므로 형식을 지킬 것:

| 표식 | 뜻 |
|---|---|
| `# <!-- v=1 t=4210 --> 강사 구현 (1:10:10) [화면]` | 코드 화면(OCR 프레임)에서 코드를 확인함 |
| `# <!-- v=1 t=4210 --> 강사 구현 (1:10:10) [음성]` | 강사 음성만 근거 — 구조는 확실하나 문구·값은 재구성 |
| `# <!-- v=1 t=4210 --> 강사 제시 (1:10:10) [자료]` | 노트북 정답 셀·슬라이드 원문에서 가져옴 (t 는 강사가 다루는 시점) |
| `# NOTE: 영상 미등장 — 맥락 기반 작성` | 영상에 없어 강의 맥락으로 작성 |
| `# ⚠ 문구 추정` (해당 줄 또는 바로 위 줄) | 문자열 리터럴·매직 값이 전사·OCR·자료에 그대로 없음 |
| `# ⚠ 영상과 다름: <이유>` | 영상과 일부러 다르게 채움 (예: 뒤 셀과 이름 통일) |

- 등급은 셀에서 **가장 약한 근거**가 아니라 **코드 구조의 근거**다. 구조는
  화면에서 봤지만 print 배너·프롬프트 문구·`thread_id` 값이 화면에 없으면
  `[화면]` + 그 줄에 `⚠ 문구 추정` 이 정답이다. 문구를 화면 근거인 양 적는 것이
  이 표식 체계가 막으려는 실패다 — 실측에서 "영상 근거 19/19" 로 보고된 챕터의
  새 문자열 12% 가 전사·OCR 어디에도 없었다.
- `[화면]` 은 그 셀의 문구가 OCR 에 실제로 있어야 한다. fill-audit 이
  `screen_claim_unsupported` 로 대조하니 보이지 않은 것을 봤다고 적지 말 것.
- 표식이 없는 셀(`미표기`)과 표식 없는 추정 문구는 verify REVIEW 로 잡힌다.
  라벨을 붙이는 것이 목적이 아니라 **독자가 어디까지 믿을지 알게 하는 것**이
  목적이다.

## 채울 범위

1. **`items[]` 의 빈칸 전부** — 단, 아래 3번의 꼬리 빈 셀은 예외.
2. **`suspects[]`** — 셀을 열어 실제로 미완성인지 확인하고, 채우면 같은 표식을,
   완성 코드로 판단하면 완료 보고에 사유를 적는다.
3. **꼬리 빈 셀 (`trailing: true`)** — fill-context 에도 앞뒤 t 사이의 전사에도
   근거가 없으면 **채우지 말고** 셀 태그 `no-video` 를 달아 비워 둔다
   (nbformat `metadata.tags`). 태그가 붙은 꼬리 빈 셀은 잔여 검사에서 빠지고
   merge 는 싣지 않는다. 지어낸 코드가 "강사 실습" 으로 문서에 실리는 것이
   빈 셀보다 나쁘다 (SKILL.md 근거 없는 생성 금지가 이 규칙보다 우선한다).
   꼬리 빈 셀이 아닌 빈칸에는 `no-video` 를 쓰지 말 것 — 검출기가 세어 FAIL.
4. **인접 셀 보정** — 빈칸 앞뒤의 "완성처럼 보이는" 셀도 강사 코드와 대조하라.
   `compile()` 에 `checkpointer=` 가, `invoke()` 에 `config=` 가 빠진 채 잘린
   셀은 검출기가 잡지 못한다 (실측: 챕터당 3~9셀). 수정하면 같은 표식을 남기고
   완료 보고의 "인접 보정" 에 센다.

## 잔여 검사 (필수)

채운 뒤 원본과 같은 검출기로 **빈칸 0** 과 **근거 감사 통과**를 확인하고 나서
정규화로 넘어간다:

```bash
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" blanks {{paths.build}}/$ARGUMENTS/practice_filled*.ipynb
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" fill-audit $ARGUMENTS
```

- `blanks` exit 1 이면 남은 셀(`items[].cell`)을 마저 채운다. 맥락으로 채운 셀도
  코드가 있어야 하며, 주석 한 줄만 남기는 것은 채운 것이 아니다. `suspects[]`
  가 남아 있으면 확인해 채우거나 사유를 보고한다.
- `fill-audit` exit 1 이면 `summary` 를 보고 고친다: `unlabeled_cells`(표식 없는
  셀), `unmarked_literals`(표식 없는 추정 문구), `screen_claims_unsupported`
  (`[화면]` 인데 OCR 에 없는 문구), `syntax_errors`(구문 오류 — 반드시 0),
  `undefined_names`(노트북 어디에도 정의되지 않은 이름 — 원본의 결함이면 보고).
- 이 검사들은 verify `실습완성` 과 배치의 `stage-check` 가 같은 기준으로 다시
  돌리므로 여기서 통과하지 못하면 어차피 FAIL/REVIEW 다.

## 완성본 정규화 (필수)

채운 자료를 `build/chN/` 에만 두면 **문서에 한 줄도 반영되지 않는다.** ingest 와
같은 규칙으로 정규화 md 를 함께 생성해 하류가 소비하게 하라:

- 산출: `{{paths.build}}/$ARGUMENTS/ingested/notebook-<원본stem>.md`
  (스켈레톤 코드 자료는 `code-<원본stem>.md`)
- 변환 규칙은 `${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/ingest-formats.md`
  의 notebook / code 절을 그대로 따른다.
- provenance 는 **원본 기준**으로 남긴다: `[//]: # (src: notebooks/ch1.ipynb cell.7)`
  (영상 근거 타임스탬프는 셀 안 주석으로 이미 남아 있다). 셀 안의
  `# <!-- v=1 t=… -->` 근거 표식은 코드 주석이라 그대로 두되, md 산문 쪽에는
  원시 HTML 을 쓰지 않는다.
- 근거 표식 주석은 코드 블록 안에 **그대로 남긴다** — merge 가 이를 읽어 독자용
  `> ⚠️` 경고로 바꾸고 기계 앵커 줄만 걷어낸다. `no-video` 셀은 내보내지 않는다.
- 빈칸이 아니었던 셀도 함께 내보낸다 — 문서에는 완성된 실습 전체가 필요하다.

이 산출물이 있어야 make-notes 가 OCR 이 아니라 **정본 코드**로 코드 블록을 쓰고,
merge 가 본문에 통합하며, verify 의 `실습완성` 검사를 통과한다.

## 원본 되돌려 쓰기 (course.yaml `fill.write_back: in_place` 일 때)

```bash
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" write-back $ARGUMENTS
```

완성본(`practice_filled.*`)을 **sources/ 원본 자리에 복사**하고, 원본은
`fill.backup`(기본 `build/sources_original/`)에 최초 1회 보존하며, 해시
스냅샷을 갱신해 verify `원본불변` 이 통과하게 한다. sources/ 를 쓰는 유일한
경로이며, 잔여 빈칸이 있으면 쓰지 않는다. `write_back: none`(기본) 이면 no-op.
배치(run_batch)는 fill-materials 산출물 검사 뒤 자동으로 호출한다.
되돌려 쓴 자료는 다음 실행에서 빈칸이 없으므로 reference 로 처리된다 —
처음부터 다시 채우려면 `write-back $ARGUMENTS --restore` 로 원본을 먼저 복원하라.

## 완료 보고

다음을 표로 보고하라: 검출 빈칸 수(`items`) / 채운 수 / `no-video` 로 둔 꼬리
빈 셀 / 의심 셀 처리(채움·완성 판정) / 인접 보정 셀 / 근거 등급별 수
(화면·음성·자료·맥락) / `⚠ 문구 추정` 수 / `⚠ 영상과 다름` 수 / skip-execute 셀 /
생성한 `ingested/*.md` 파일명 / `blanks` 잔여(0) 와 `fill-audit` exit 코드.
