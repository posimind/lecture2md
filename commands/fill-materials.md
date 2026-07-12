---
description: 빈칸 실습 자료(role fill)를 영상 근거로 채움 — 없으면 자동 스킵
argument-hint: "chN"
---

# /lecture2md:fill-materials $ARGUMENTS

`role: fill` 자료(빈칸 ipynb, 스켈레톤 코드)를 영상 근거로 채운다.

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

## 완료 보고

채운 빈칸 수 / 영상 근거 수 / 맥락 기반 작성 수 / skip-execute 셀 수를 보고하라.
