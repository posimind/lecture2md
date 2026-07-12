---
name: lecture2md
description: >-
  YouTube 강의 영상과 부속 자료(pdf/ipynb/code/md)를 통합해 분할·네비게이션이
  적용된 markdown 강의 문서를 만들 때의 공통 규칙·계약. /lecture2md:* 커맨드
  실행 시, 또는 강의 영상 문서화·강의 노트 생성·자막 기반 정리 작업 시 사용.
---

# lecture2md — 공통 규칙과 계약

강좌 워크스페이스에서 `/lecture2md:*` 커맨드가 공유하는 규칙. 커맨드 문안과
충돌하면 커맨드가 우선한다.

## 경로 규율 (절대 원칙)

- **sources/ 는 손대지 않고, build/ 는 지워도 되고, docs/ 만 밖으로 나간다.**
- 경로 하드코딩 금지 — `uv run ${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py paths`
  가 돌려주는 course.yaml `paths:` 만 사용한다.
- 모든 커맨드는 진입 시 `l2m.py validate` 로 schema_version 을 검증한다.

## 계약: build/chN/manifest.json (schema 1)

전처리 산출물의 **유일한** 소비 인터페이스. 프레임 파일명이나 디렉토리
구조를 직접 해석하지 말 것.

| 키 | 의미 |
|---|---|
| `video` | `{index, id, t_start, t_end}` — 챕터의 영상 구간(절대 초) |
| `transcript` | `{path, ts_unit: "sec", source: captions\|whisper-turbo}` |
| `frames[]` | `{file, t, kind, ocr, pdf, pdf_page}` — pdf_page 는 정렬 결과. `kind` 는 결정론 1차 분류(`slide`=pdf 정렬됨 · `code`=OCR 코드 토큰 · `unknown`=열람 후보) — 이미지 채택의 확정 판단은 열람으로 |
| `slide_timeline[]` | `{pdf, page, t_first, t_last, score}` — 페이지↔시간 조인 |
| `unaligned` | 정렬 실패 프레임·미등장 페이지 — **삽입 금지, 사용자 확인 대상** |
| `sections[]` | `{slug, title, t}` — **고정 슬러그** (§슬러그) |

## transcript.txt 형식

한 줄 = `[<정수 초>] <텍스트>`. 초는 **영상 절대 타임라인** (챕터 상대 아님).
NFC 정규화 강제.

## 앵커 스펙

- **기계 앵커**: `<!-- v=1 t=1234 -->` — 섹션 헤더(H2/H3) **라인 말미**에 붙인다.
  v 는 videos 목록의 1-기반 인덱스 (단일 영상도 `v=1` 생략 금지), t 는 정수 초.
- **독자용 링크**: 헤더 바로 다음 줄에 `[▶ 1:02:14](https://youtu.be/<ID>?t=3734)`.
  원본 구간 재생으로 바로 이동하는 것이 문서 활용도의 핵심이다.

```markdown
## 2.3 Lifecycle Management <!-- v=1 t=3734 -->
[▶ 1:02:14](https://youtu.be/VIDEO_ID?t=3734)
```

## 슬러그

- 최초 생성된 슬러그는 manifest `sections` 에 고정되고 재실행 시 재사용된다
  (문서 간 링크 불변). 갱신은 반드시 `l2m.py sections-sync chN` 으로 —
  수동으로 슬러그를 새로 만들지 말 것.
- 한글 허용 + NFC 정규화 강제. 소문자·하이픈 연결.

## provenance

통합된 모든 블록에 출처 주석: `<!-- src: slides/ch1.pdf p.12 -->`
(경로는 sources/ 기준 상대). 강사가 말로만 보충한 내용은 "🎙 구술 보충" 표기.

## 품질 기준

- **근거 없는 생성 금지 (최우선)**: 모든 서술은 transcript·frames·ingested
  중 하나에 근거해야 한다. 전사가 무너진 구간(whisper 반복 루프·공백)은
  서술을 생성하지 말고 `> ⚠ 전사 손상 구간` 으로 표기한다. 이 규칙은
  notes_ratio 하한보다 우선한다 — 분량을 채우려 지어내는 것이 최악의 실패다.
  전사 품질은 `transcript_qa.py chN` 으로 기계 판정한다 (exit 2 = 생성 금지).
- **요약 금지, 상세 서술**: notes_ratio (notes 글자수/transcript 글자수)
  0.5~0.7. 하한 미달은 요약으로의 퇴화.
- 충돌 우선순위: 영상 실연 화면 > 부속 자료 원문 > 음성 설명.
- 코드 화면은 이미지가 아니라 **전사된 코드 블록**으로 (검색성·용량).
  **다이어그램·도표·UML·정리 슬라이드·판서는 이미지로 포함한다** —
  `{{paths.assets}}/frames/chN/t<초>.jpg` 사본 + `<!-- src: frame v=N t=N -->`
  provenance. 산문만으로 전달이 손실되는 시각 구조를 버리는 것도 요약으로의
  퇴화다. 선별·포함 절차는 make-notes 커맨드 4번 단계가 정본.
- 대형 챕터는 30분 서브챕터로 순차 처리, 이월은 섹션 헤더 목록만.

## 네비게이션 계약

docs/ 의 각 분할 파일 첫 줄:
`[◀ 이전](prev.md) | [목차](index.md) | [다음 ▶](next.md)`
index.md 헤더에 재배포 금지 고지. 이 계약은 verify_checks.py 가 기계 검증한다.

## 참조 문서 (필요 시점에 읽기)

- `references/ingest-formats.md` — /ingest 의 kind 별 변환 규칙
- `references/code.md` — content_type: code 노트 생성 절차
- `references/theory.md` — content_type: theory 노트 생성 절차
- `references/mixed.md` — content_type: mixed 판별·적용
