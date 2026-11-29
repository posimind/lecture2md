---
description: transcript + frames + slide_timeline 근거로 상세 강의 노트 생성
argument-hint: "chN"
---

# /lecture2md:make-notes $ARGUMENTS

`{{paths.build}}/$ARGUMENTS/manifest.json` 을 읽어 transcript + frames +
slide_timeline + `ingested/*.md`(정규화된 참조·완성 실습 자료)를 근거로
`{{paths.build}}/$ARGUMENTS/notes.md` 를 생성하라.

선행 커맨드: `ingest` → `fill-materials` → **make-notes** → `merge` → `verify`.

## 진입 검증 (필수)

```bash
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" validate
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" get content_type
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" get style.register
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/transcript_qa.py" $ARGUMENTS
```

manifest 가 없으면 중단하고 전처리(`preprocess.sh`)를 안내하라.
**manifest 가 유일한 계약이다** — 프레임 파일명·디렉토리 구조를 직접 해석하지 말 것.

**전사 품질 게이트 (transcript_qa.py)**:
- **exit 2 (FAIL)**: 이 챕터의 전사는 whisper 반복 루프/누락으로 사용 불가.
  **노트를 생성하지 말고 즉시 중단**, 재전사를 안내하라
  (`preprocess.sh --stage transcribe --force`). 전사 없이 프레임·슬라이드만으로
  노트를 "추론"해 만드는 것은 금지다.
- **exit 1 (WARN)**: 보고된 손상 윈도우 구간은 노트 생성 대상에서 제외하고,
  해당 위치에 `> ⚠ 전사 손상 구간 (h:mm:ss ~ h:mm:ss) — 재전사 필요` 블록만
  남겨라. 나머지 구간은 정상 진행.

## 절차

1. **컨텍스트 예산**: 챕터를 30분 서브챕터로 나눠 순차 처리한다.
   서브챕터 간 이월은 "지금까지 생성된 섹션 헤더 목록"만 — 본문 이월 금지.
2. **정본 자료 복원 (슬라이드·실습 코드)**: `ingested/` 가 정본이고 프레임 OCR 은
   보조다 (화질·OCR 오류 원천 제거).
   - 슬라이드: manifest `slide_timeline` 이 있으면 해당 구간은 **ingested/ 의
     pdf 원문이 정본**이다.
   - 실습 코드: `ingested/notebook-*.md` · `code-*.md` 가 정본이다. 빈칸 실습
     자료는 `/fill-materials` 가 **이 커맨드보다 먼저** 영상 근거로 채워
     `ingested/` 에 내보낸다 — 그 챕터에서 OCR 로 코드를 복원하고 있다면
     fill-materials 산출물을 놓친 것이니 중단하고 확인하라. 확인 명령:
     `l2m.py materials --ch $ARGUMENTS --role fill` 이 비어 있지 않은데
     `practice_filled.*` 가 없으면 그 상태다. 중단할 때는 사용자에게 질문하지
     말고(배치는 headless 다) 원인과 다음 명령을 보고만 하고 끝내라 —
     notes.md 를 만들지 않으면 배치가 완료로 기록하지 않는다.
   - `ingested/notebook-*.md` 의 코드 블록에는 fill-materials 의 근거 표식이
     남아 있다(`[화면]`/`[음성]`/`[자료]`/`NOTE: 영상 미등장`/`⚠ 문구 추정`/
     `⚠ 영상과 다름`). 노트의 코드 블록에는 기계 앵커 줄을 싣지 말되, 맥락
     작성·영상과 다름 셀은 서술에서 **그 사실을 명시**한다 ("이 셀은 영상에
     없고 …"). 근거 없는 코드를 강사 실연처럼 서술하지 말 것.
   - 강사가 말로만 보충한 내용은 **"🎙 구술 보충"** 으로 구분 표기하라.
3. **content_type 분기** — 해당 참조 문서를 먼저 읽고 따르라:
   - `code` → `${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/code.md`
   - `theory` → `${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/theory.md`
   - `talk` → `${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/talk.md`
   - `mixed` → `${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/mixed.md`
4. **프레임 이미지 포함** (`output.frame_images` 정책, 기본 diagrams):
   섹션별로 manifest `frames` 중 해당 시간 구간의 프레임을 검토한다.
   - **선별은 `${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/frames.md`
     를 읽고 따른다** — 후보 좁히기(kind·OCR), 채택 기준(A 시각 구조 ·
     B 시연의 작업 과정·결과 화면), 같은 상태는 한 장. content_type 과
     무관하게 같은 기준이다. 시연 구간에서 과정·결과 화면을 텍스트 전사만으로
     끝내지 말 것 — 코드·출력은 전사하고 그 상태 화면은 이미지로 **함께** 싣는다.
   - **포함 방법**: 프레임을 `{{paths.assets}}/frames/chN/t<초>.jpg` 로
     복사하고 본문에 링크 + provenance:
     ```markdown
     ![아키텍처 다이어그램: Agent 실행 루프](assets/frames/ch3/t7420.jpg)

     [//]: # (src: frame v=1 t=7420)
     ```
     출처 숨김 주석은 이미지 줄과 **빈 줄로 떼어** 둔다 — 붙이면 이미지 문단의
     이어쓰기가 되어 글자로 노출된다 (SKILL.md §숨김 주석 규칙). 원시 HTML
     (`<!-- … -->`, `<a id>`)은 노트에도 쓰지 않는다.
     캡션·본문 서술은 frames.md §4 를 따른다 (이미지 없이도 읽히게).
   - 링크 경로는 최종 docs/ 기준 상대경로다 — build/chN/notes.md 에서 보면
     깨져 보이는 것이 정상이며 merge 후 유효해진다.
5. **요약 금지 — 상세 서술.** 진행 순서(타임스탬프 순)를 골격으로 유지한다 —
   부속 자료가 없는 영상이면 manifest `chapter_marks` 가 그 골격의 1순위 근거다.
   **문서 제목(H1)**: manifest `doc_slug` 가 있으면(마크가 합쳐진 챕터) H1 은 manifest
   `title` 을 글자 그대로 쓴다 — 문서 파일명이 같은 제목에서 나오므로 H1 을 따로 지으면
   목차 링크 이름과 문서 제목이 어긋난다 (verify `제목` REVIEW).
   **단, 근거 우선이 분량보다 우선한다**: transcript·frames·ingested 에 없는
   내용을 지어내 분량을 채우지 말 것. 근거가 부족한 구간은 짧게 쓰고 그
   사실을 표기하는 것이 정답이다.
   **분량은 목표치가 아니라 사후 신호다.** 기준은 `verify.notes_ratio`
   (강의 0.5~0.7, talk 0.4~0.75) 이고, ▶ 링크·숨김 주석·이미지 줄을 뺀
   **본문** 글자수로 잰다. talk 는 화면 원문도 뺀다 — 코드 블록, 그리고 블록 뒤
   `[//]: # (src: frame v=1 t=…)` 가 가리키는 프레임의 OCR 과 겹치는 목록·표·인용 줄
   (전사에서 온 글자가 아니다). 화면 원문을 옮긴 블록 뒤에는 **그 화면의 프레임 출처를
   단다** — 출처가 없거나 다른 프레임을 가리키면 원문도 전사 대비 분량으로 센다.
   측정은 직접 계산하지 말고 이 명령으로:
   ```bash
   uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" notes-ratio $ARGUMENTS
   ```
   - 초안을 다 쓴 뒤 **한 번** 잰다. `verdict` 가 `ok` 면 끝.
   - `low`(요약으로 퇴화) 또는 상한을 0.1 이상 넘는 `high`(서술 중복) 면 해당
     섹션을 **한 번** 재구성하고 다시 한 번 잰다. 그 결과가 무엇이든 거기서 멈추고
     실측값을 보고한다 — 상한 초과는 verify 에서도 REVIEW 일 뿐 FAIL 이 아니다.
   - **글자 단위로 깎거나 늘리는 Edit 를 반복하지 말 것.** 경계값에 맞추려 문장을
     몇 자씩 다듬는 반복은 내용은 그대로인 채 비용만 쓴다(실측: 0.76→0.7498 을
     맞추느라 Edit 30여 회, 한 챕터 $8). 근거·출처 표기·화면 정보를 줄여 분량을
     맞추는 것은 금지다.
6. **앵커 (§4.1)**: 각 섹션(H2/H3) 헤더 **바로 다음 줄**에 ▶ 링크 — 이 링크가
   독자용 타임스탬프이자 섹션 시간의 정본이다 (헤더 끝 `<!-- v= t= -->` 는 쓰지 않는다):
   ```markdown
   ## 2.3 Lifecycle Management
   [▶ 1:02:14](https://youtu.be/VIDEO_ID?t=3734)
   ```
   - t 는 정수 초 (영상 절대 타임라인). VIDEO_ID 는 manifest `video.id` — 영상
     번호 v 는 이 ID 로 course.yaml `videos` 에서 찾으므로 따로 적지 않는다.
   - ▶ 링크로 표현할 수 없는 예외에만 헤더 바로 아래 `[//]: # (v=1 t=3734)`.
7. **슬러그 고정 (§4.4)** — 파일명용 고정 슬러그(문서 안 링크 앵커는 헤더 자동
   앵커다, SKILL.md §슬러그). 노트 생성/수정 후 반드시 실행:
   ```bash
   uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" sections-sync $ARGUMENTS
   ```
   재실행 시 기존 슬러그가 재사용된다(문서 간 링크 불변).

## 서식 (필수)

**한 문단 = 한 줄, 한 리스트 항목 = 한 줄로 쓴다.** 문단을 80자·화면 폭 같은
임의 기준으로 끊지 말 것 (SKILL.md §마크다운 서식). 이 커맨드 문서를 포함한
지시 문서들은 소스 파일이라 하드 랩되어 있지만, **notes.md 의 서식 본보기가
아니다.** 하드 랩은 merge 이후 `verify_checks.py` 의 `하드랩` 검사에서 FAIL 로
잡히므로, notes 단계에서부터 이어 쓰는 것이 정답이다.

## 문체 (필수)

본문 서술은 course.yaml `style.register` 문체로 쓴다 (기본 `polite` = **합니다체**).
무엇을 바꾸고 무엇을 그대로 두는지(따옴표 인용·코드·헤더·표/목록의 명사형 조각)는
`${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/style.md` 가 정본이다 — 쓰기
전에 읽고 따르라. 지시 문서들의 한다체는 산출물 문체의 본보기가 아니다.

## 완료 보고

섹션 수, notes_ratio 실측값(`l2m.py notes-ratio` 출력), 🎙 구술 보충·화자 해석
블록 수, 사용한 슬라이드 페이지 범위, 프레임 이미지 채택 목록(t · A/B 기준 ·
한 줄 사유)을 보고하라.
