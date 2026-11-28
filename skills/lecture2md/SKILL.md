---
name: lecture2md
description: >-
  YouTube 영상(강의·기술 해설·발표·인터뷰)과 부속 자료(pdf/ipynb/code/md)를
  통합해 분할·네비게이션이 적용된 markdown 문서를 만들 때의 공통 규칙·계약.
  /lecture2md:* 커맨드 실행 시, 또는 강의 영상 문서화·강의 노트 생성·기술
  콘텐츠 영상 분석/정리·자막 기반 정리 작업 시 사용.
---

# lecture2md — 공통 규칙과 계약

강좌 워크스페이스에서 `/lecture2md:*` 커맨드가 공유하는 규칙. 커맨드 문안과
충돌하면 커맨드가 우선한다.

## 경로 규율 (절대 원칙)

- **sources/ 는 손대지 않고, build/ 는 지워도 되고, docs/ 만 밖으로 나간다.**
  유일한 예외는 `fill.write_back: in_place` 의 `l2m.py write-back` — 채운
  완성본을 원본 자리에 쓰되 원본을 `fill.backup` 에 보존하고 해시 스냅샷을
  갱신한다. 커맨드가 sources/ 를 직접 쓰는 일은 여전히 없다.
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
| `chapter_marks[]` | `{title, t}` — 이 챕터에 흡수된 원래 챕터 경계 (`chapter_min_sec`). 문서 안 H2 골격의 1순위 근거 |
| `doc_slug` | 문서 파일명 `{slug}` — 마크가 합쳐진 챕터만 챕터 제목 슬러그, 그 외 null(→ 첫 섹션 슬러그) |
| `frames[]` | `{file, t, kind, ocr, pdf, pdf_page}` — pdf_page 는 정렬 결과. `kind` 는 결정론 1차 분류(`slide`=pdf 정렬됨 · `code`=OCR 코드 토큰 · `footage`=화면 고유 텍스트 없음 · `unknown`=열람 후보) — 이미지 채택의 확정 판단은 열람으로 |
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
- **요약 금지, 상세 서술**: notes_ratio (notes 본문 글자수/transcript 글자수)
  0.5~0.7 (talk 은 0.4~0.75 — 대본 있는 콘텐츠 영상은 전사가 이미 조밀하다).
  하한 미달은 요약으로의 퇴화. 정본은 course.yaml `verify.notes_ratio`.
  본문은 앵커·▶ 링크·출처 주석·이미지 줄을 뺀 글자로 잰다(`l2m.py notes-ratio`) —
  근거 표기를 성실히 할수록 분량이 늘어 보이면 안 되기 때문이다. **목표치가
  아니라 사후 신호다**: 경계값에 맞추려 글자를 깎는 반복 편집은 금지.
- 충돌 우선순위: 영상 실연 화면 > 부속 자료 원문 > 음성 설명.
- **발언 주체를 뭉개지 말 것**: 원 출처가 발표한 사실 / 화자의 해석·추측 /
  문서 작성자의 추론은 서로 다른 것이다. 셋이 한 문단에 섞이면 문서는 출처로서의
  가치를 잃는다. 화자가 확정으로 말하지 않은 것에 확정 어미를 붙이지 말 것
  (절차는 `references/talk.md`, 강의에서는 "🎙 구술 보충" 이 같은 역할).
- **용어 표기의 정본은 course.yaml `domain_glossary`** 다. 전사는 고유명사에서
  자주 틀리고 같은 대상을 두 가지로 적는다 — 문서에서는 정본 표기로 통일하고
  무엇을 통일했는지 밝힌다. 전사(근거)를 고쳐 쓰는 것이 아니다.
- **`kind: footage` 프레임은 열지 않는다** — 상시 표시 텍스트(워터마크·UI)와
  화면 자막을 걷어내고 나면 화면 고유 텍스트가 남지 않는 프레임, 즉 말하는
  사람·b롤이다. 열람 후보는 `unknown` 이다. (판정이 과하면 `capture.frame_triage: off`)
- 코드 화면은 이미지가 아니라 **전사된 코드 블록**으로 (검색성·용량).
  코드의 정본은 `ingested/` 의 자료 원문이다 — 완성본 노트북이든
  `/fill-materials` 가 영상 근거로 채운 빈칸 실습이든 동등한 정본이며,
  프레임 OCR 은 정본이 없을 때의 보조다.
  **다이어그램·도표·UML·정리 슬라이드·판서는 이미지로 포함한다** —
  `{{paths.assets}}/frames/chN/t<초>.jpg` 사본 + `<!-- src: frame v=N t=N -->`
  provenance. 산문만으로 전달이 손실되는 시각 구조를 버리는 것도 요약으로의
  퇴화다. 선별·포함 절차는 make-notes 커맨드 4번 단계가 정본.
- **빈칸 판정은 기계가 한다**: 자료가 완성본인지 빈칸 실습인지는 course.yaml
  의 `role` 선언이 아니라 `l2m.py materials` 의 빈칸 검출(`blanks`)이 정한다.
  `role: reference` 라도 빈칸이 검출되면 유효 role 은 `fill` 이고, 그 자료는
  ingest 가 아니라 fill-materials 가 처리한다. 반대로 `role: fill` 선언이라도
  빈칸이 0 이면 `reference` 다 (완성본·write-back 된 노트북). 주석·보고서에 "완성본"이라
  적혀 있다는 이유로 검출 결과를 무시하지 말 것.
- **채운 코드는 근거 등급을 달고 나간다**: fill-materials 가 채운 셀은
  `[화면]`(OCR 프레임 확인) / `[음성]`(내레이션만) / `[자료]`(정답 셀·슬라이드) /
  `NOTE: 영상 미등장`(맥락) 중 하나를 셀 주석으로 남기고, 전사·OCR·자료에 없는
  문자열에는 `⚠ 문구 추정` 을 단다. 이 표식은 `l2m.py fill-audit` 과 verify 가
  기계 판독하며, merge 는 맥락·추정·영상과 다름 셀에 독자용 `> ⚠️` 를 붙인다.
  "강사 구현" 라벨은 코드 화면을 봤을 때만 `[화면]` 이다 — 음성으로 재구성한
  print 문구를 화면 근거인 양 적는 것이 가장 흔한 실패였다.
- **근거 없는 빈칸은 비워 둔다**: markdown 헤더 직전의 꼬리 빈 셀은 영상에
  없으면 채우지 말고 `no-video` 태그로 비워 둔다. 규칙을 채우려 지어낸 코드가
  실습으로 실리는 것이 빈 셀보다 나쁘다.
- 대형 챕터는 30분 서브챕터로 순차 처리, 이월은 섹션 헤더 목록만.

## 마크다운 서식 (하드 랩 금지)

**한 문단 = 한 줄, 한 리스트 항목 = 한 줄.** 산출물 markdown 에서 문단을
80자·화면 폭 같은 임의 기준으로 끊지 말 것. 줄바꿈은 문단 경계(빈 줄),
리스트 항목 사이, 표 행, 코드 블록 안에서만 쓴다.

```markdown
✅ 컨텍스트 엔지니어링은 모델의 컨텍스트 윈도우에 필요한 정보를 섬세하게 채워 넣는 기술이며, 런타임과 스테이트는 이를 위한 필수 지식이다.

❌ 컨텍스트 엔지니어링은 모델의 컨텍스트 윈도우에 필요한 정보를 섬세하게
   채워 넣는 기술이며, 런타임과 스테이트는 이를 위한 필수 지식이다.
```

- 폭은 렌더러가 정한다. 하드 랩은 diff 를 오염시키고(한 단어 고쳐도 문단
  전체가 다시 흐른다), 한글은 글자 폭이 일정하지 않아 랩 위치가 제각각이 되며,
  재병합·후속 편집에서 줄이 어긋난다.
- 리스트 항목도 hanging indent 로 이어 쓰지 말 것 — 길어도 한 줄로 둔다.
- **이 지시 문서들(SKILL.md·commands/\*.md)은 소스 파일이라 하드 랩되어 있다.
  산출물의 서식 본보기가 아니다 — 흉내 내지 말 것.**
- verify_checks.py `하드랩` 검사가 기계 검증한다 (FAIL).

## 출력 분할 정책

- **기본은 `split: chapter` — 챕터당 1파일.** 섹션마다 파일을 쪼개면 독자는
  한 챕터를 읽는 데 링크를 계속 오가야 하고, 검색·앵커 참조도 흩어진다.
- **챕터는 문서 단위지 주제 마크 단위가 아니다.** 강의 챕터는 수십 분이지만
  콘텐츠 영상의 YouTube 챕터 마크는 30초~몇 분이라 그대로 쪼개면 문장 몇 줄짜리
  문서가 생긴다. `chapter_min_sec` 미만 챕터는 전처리가 이웃에 흡수하고, 흡수된
  경계는 manifest `chapter_marks` 로 남아 문서 안 H2 골격이 된다.
- 파일을 나누는 유일한 기준은 **크기**다: `output.max_chars_per_file`
  (기본 60,000자)을 넘을 때만 가장 가까운 H2 경계에서 추가 분할한다.
- `split: section` 은 사용자가 명시적으로 요구할 때만 쓴다.
- 분할이 일어나면 파일명 `{nn}` 이 01, 02… 로 증가한다 (분할이 없으면 01 하나).

## 네비게이션 계약

docs/ 의 각 문서 파일 첫 줄:
`[◀ 이전](prev.md) | [목차](index.md) | [다음 ▶](next.md)`
(챕터당 1파일이면 prev/next 는 인접 **챕터** 문서를 가리킨다.)
index.md 헤더에 재배포 금지 고지. 이 계약은 verify_checks.py 가 기계 검증한다.

## 참조 문서 (필요 시점에 읽기)

- `references/ingest-formats.md` — /ingest 의 kind 별 변환 규칙
- `references/code.md` — content_type: code 노트 생성 절차
- `references/theory.md` — content_type: theory 노트 생성 절차
- `references/talk.md` — content_type: talk 노트 생성 절차 (부속 자료 없는 기술 콘텐츠 영상)
- `references/mixed.md` — content_type: mixed 판별·적용
