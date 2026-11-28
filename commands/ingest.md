---
description: 참조 자료(role reference)를 챕터별 정규화 md 로 변환
argument-hint: "chN"
---

# /lecture2md:ingest $ARGUMENTS

course.yaml materials 중 `role: reference` 를 챕터 매핑 기준으로 처리해
`{{paths.build}}/$ARGUMENTS/ingested/*.md` 를 생성하라.

## 진입 검증 (필수)

```bash
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" validate
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" materials --ch $ARGUMENTS --role reference
```

두 번째 명령의 JSON 이 처리 대상 목록이다. `chapter` 가 이 챕터와 일치하는
자료 + `map: by_toc` 자료(챕터 미배정, slide_timeline 으로 페이지 확정)만 다룬다.
manifest 는 `{{paths.build}}/$ARGUMENTS/manifest.json` 을 읽는다.

`--role reference` 는 **유효 role** 기준이다 — `role: reference` 로 선언된
노트북·코드라도 빈칸 셀이 검출되면 목록에서 빠지고 `/lecture2md:fill-materials`
가 가져간다(stderr 에 `[l2m] notice` 로 알려 준다). 목록에 없는 자료를
"완성본이겠지" 하고 임의로 변환하지 말 것 — 빈칸 스텁이 그대로 정규화되면
make-notes 가 그것을 정본으로 믿는다. 빈칸이 있다고 판단되는 자료를 만나면
변환하지 말고 보고만 하라.

## kind 별 규칙

상세 절차: 스킬 참조 문서 `${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/ingest-formats.md`
를 **먼저 읽고** 따르라. 요약:

- **pdf**: 텍스트+구조(제목/불릿/표)를 추출해 md 화. `map: by_toc` pdf 는
  manifest `slide_timeline` 에 등장하는 페이지만 이 챕터 분량으로 추출.
  다이어그램·그림 페이지는 이미지로 잘라 `{{paths.assets}}` 에 저장 후 링크.
  모든 블록에 출처 숨김 주석 `[//]: # (src: slides/ch1.pdf p.12)` 를 남긴다
  (원시 HTML `<!-- -->` 는 쓰지 않는다 — SKILL.md §원시 HTML 금지).
- **code** (cpp/hpp/rs/py 등): 파일 개요 → 핵심 심볼 설명 → 주석 포함 원문
  코드 블록 순으로 md 화. 영상 매칭을 위해 심볼명을 `##` 헤더로 노출.
- **md**: 챕터 매핑만 확인하고 provenance 숨김 주석을 얹어 통과.

## 규율

- **sources/ 원본은 절대 수정하지 않는다.** 산출물은 build/ 에만 쓴다.
- 매핑 불가(챕터 미배정) 자료는 처리하지 말고 **"미배정" 목록으로 보고**하고
  사용자 확인을 받아라 — course.yaml `chapter_map` 보완을 제안.
- 추출한 원문(pdf 텍스트·md·코드와 주석)은 말투를 고치지 않는다. 직접 쓰는 서술(code 의
  파일 개요·심볼 설명)만 course.yaml `style.register` 문체로 쓴다 —
  `${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/style.md`.
- 산출 파일명: `slides-<원본stem>.md`, `code-<원본stem>.md`, `md-<원본stem>.md`
- 완료 후 생성 파일 목록과 각 파일의 섹션 수를 보고하라.
