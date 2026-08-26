---
description: 빈칸 실습 자료(role fill)를 영상 근거로 채움 — 없으면 자동 스킵
argument-hint: "chN"
---

# /lecture2md:fill-materials $ARGUMENTS

`role: fill` 자료(빈칸 ipynb, 스켈레톤 코드)를 영상 근거로 채우고, 채운 결과를
**정규화 md 로도 내보내 make-notes·merge 가 정본 근거로 소비**하게 한다.

**이 커맨드는 `make-notes` 보다 먼저 실행된다** — 노트가 코드 블록을 쓸 때
완성된 자료가 이미 있어야 하기 때문이다 (순서: ingest → fill-materials →
make-notes → merge → verify).

## 진입 검증 (필수)

```bash
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" validate
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" materials --ch $ARGUMENTS --role fill
```

**두 번째 명령 결과가 빈 목록이면 "fill 자료 없음 — 스킵" 을 보고하고 즉시
종료하라.** (배치에서 이 케이스는 정상이다.)

## 규율

- **원본 불변**: 원본은 `sources/` 에서 읽기만 하고, 결과는
  `{{paths.build}}/$ARGUMENTS/` 에 쓴다. 예:
  `sources/notebooks/ch1.ipynb` → `build/ch1/practice_filled.ipynb`
  (한 챕터에 fill 자료가 여럿이면 `practice_filled-<원본stem>.<ext>`)
- **근거**: `{{paths.build}}/$ARGUMENTS/manifest.json` 의 transcript 와
  frames(코드 화면 OCR)에서 강사가 실제로 작성/실행한 코드를 근거로 채운다.
  영상에 등장하지 않는 빈칸은 강의 맥락에 맞게 채우되
  `# NOTE: 영상 미등장 — 맥락 기반 작성` 주석을 남긴다.
- **ipynb 구조 보호**: NotebookEdit 도구(또는 nbformat)로 **셀 단위 수정**만
  한다. json 을 통째로 재작성하지 말 것 (구조 파손 방지 §8.4).
  먼저 원본을 build/ 로 복사한 뒤 사본을 셀 단위로 수정하라.
- **실행 불가 셀**: 환경 의존 등으로 실행이 안 되는 셀은 셀 태그(metadata.tags)에
  `skip-execute` 를 추가하고 이유를 셀 상단 주석으로 남긴다.
- 채운 각 위치에 타임스탬프 근거 주석을 남긴다:
  `# <!-- v=1 t=4210 --> 강사 구현 (1:10:10)`

## 완성본 정규화 (필수)

채운 자료를 `build/chN/` 에만 두면 **문서에 한 줄도 반영되지 않는다.** ingest 와
같은 규칙으로 정규화 md 를 함께 생성해 하류가 소비하게 하라:

- 산출: `{{paths.build}}/$ARGUMENTS/ingested/notebook-<원본stem>.md`
  (스켈레톤 코드 자료는 `code-<원본stem>.md`)
- 변환 규칙은 `${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/ingest-formats.md`
  의 notebook / code 절을 그대로 따른다.
- provenance 는 **원본 기준**으로 남긴다: `<!-- src: notebooks/ch1.ipynb cell.7 -->`
  (영상 근거 타임스탬프는 셀 안 주석으로 이미 남아 있다).
- 빈칸이 아니었던 셀도 함께 내보낸다 — 문서에는 완성된 실습 전체가 필요하다.

이 산출물이 있어야 make-notes 가 OCR 이 아니라 **정본 코드**로 코드 블록을 쓰고,
merge 가 본문에 통합하며, verify 의 `실습완성` 검사를 통과한다.

## 완료 보고

채운 빈칸 수 / 영상 근거 수 / 맥락 기반 작성 수 / skip-execute 셀 수와
생성한 `ingested/*.md` 파일명을 보고하라.
