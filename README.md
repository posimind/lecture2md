# lecture2md

YouTube 영상과 부속 자료(pdf 슬라이드, ipynb, 샘플 코드, md)를 **통합**하여,
분할·네비게이션·타임스탬프 링크가 적용된 상세 markdown 문서 세트를 생성하는
**Claude Code 플러그인**.

두 갈래를 다룬다:

- **부속 자료가 있는 강의** (1~9시간 프리젠테이션·코드 실습) — `content_type: code|theory|mixed`
- **부속 자료가 없는 기술 콘텐츠 영상** (해설·분석·발표·리뷰·인터뷰) — `content_type: talk`.
  슬라이드 pdf 도 실습 자료도 없으므로 골격은 영상의 챕터 마크와 전사의 주제
  전환에서 얻고, 발표된 사실·화자의 해석·작성자의 추론을 구분해 쓴다.

```
YouTube 영상 ──▶ 전처리(전사+프레임+정렬) ──────────────────┐
sources/ 자료 ──▶ /ingest (정규화 md) ──────────────────────┼──▶ /make-notes ──▶ /merge ──▶ docs/
실습 빈칸    ──▶ /fill-materials (영상 근거로 채움 → 정규화 md) ┘
        (자료가 없으면 가운데 두 줄은 건너뛴다)
```

설계 원칙·인터페이스 계약 전문: [.claude/plan/lecture2md-workspace-plan.md](.claude/plan/lecture2md-workspace-plan.md)

---

## 1. 핵심 개념

**도구와 데이터를 분리한다.** 이 저장소(플러그인)는 재사용 도구이고, 강좌마다
별도의 **워크스페이스**를 만들어 소모한다. 워크스페이스는 세 영역으로 나뉜다:

| 디렉토리 | 역할 | 규율 |
|---|---|---|
| `sources/` | 원자료 (사용자가 배치) | **파이프라인이 절대 수정하지 않음** — 해시 스냅샷으로 불변 검증 |
| `build/` | 중간 산출물 (전사·프레임·manifest·노트) | 전부 재생성 가능 — 지워도 됨, .gitignore 대상 |
| `docs/` | 최종 납품물 (분할 md + 색인 + 이미지) | 유일하게 밖으로 나가는 결과물 |

전처리 산출물과 커맨드는 `build/chN/manifest.json` 이라는 **단일 계약**으로만
통신하고, 문서의 모든 섹션 헤더 바로 아래에는 타임스탬프 링크
(`[▶ 1:02:14](https://youtu.be/ID?t=3734)`)가 붙어 원본 영상 구간으로 바로 이동할
수 있다. 이 링크가 섹션 시간의 기계 앵커이기도 하다.

docs/ 에는 **원시 HTML 이 없다.** HTML 을 끈 뷰어(markdown-it `html: False` 등)
에서도 그대로 읽히게 하려는 것이다 — 그런 뷰어에서 `<a id>`·`<!-- -->` 는
`&lt;a id=…&gt;` 처럼 글자로 보인다. 그래서:

| 무엇 | 형식 |
|---|---|
| 섹션 시간 | 헤더 바로 다음 줄 `[▶ h:mm:ss](https://youtu.be/ID?t=초)` — 영상 번호는 ID 로 course.yaml `videos` 에서 찾는다. 예외에만 헤더 아래 `[//]: # (v=1 t=초)` |
| 문서 안·문서 간 링크 | 헤더 자동 앵커 (GFM / github-slugger, 한글 유지, 중복은 `-1`) — `l2m.py anchors <문서.md>` |
| 출처(provenance)·메모 | 블록 뒤 빈 줄로 분리된 독립 줄 `[//]: # (src: slides/ch1.pdf p.12)` — 괄호가 있으면 `[//]: # "src: … (…)"` |

`[//]: # (…)` 는 링크 참조 정의라 HTML 허용·비허용 두 모드 모두 렌더링되지 않는다.
이전 형식으로 만든 docs 는 `l2m.py migrate-html` 로 옮긴다 (§6).

## 2. 설치·요구 사항

```bash
# 원격 설치 (GitHub) — .claude-plugin/marketplace.json 기반
claude plugin marketplace add posimind/lecture2md
claude plugin install lecture2md@lecture2md

# 로컬 개발 설치 — 저장소를 skills 디렉토리에 심볼릭 링크.
# .claude-plugin/plugin.json 이 있는 디렉토리는 lecture2md@skills-dir
# 플러그인으로 자동 로드된다 (커맨드·스킬 모두 등록).
ln -s /path/to/lecture2md ~/.claude/skills/lecture2md

# 도구 점검
bash /path/to/lecture2md/scripts/check_tools.sh
```

비공개 저장소면 접근 가능한 git URL 로 등록한다:
`claude plugin marketplace add git@github.com:posimind/lecture2md.git`.
원격 설치본은 `claude plugin update lecture2md` 로 갱신한다.

직접 설치가 필요한 것은 **uv 와 ffmpeg** 뿐이다 (`brew install uv ffmpeg`).
나머지(yt-dlp, mlx-whisper, pymupdf, rapidfuzz, nbformat, scenedetect, OCR)는
uv/uvx 가 실행 시점에 자동 해결한다. mlx-whisper 는 Apple Silicon 전용.

---

## 3. 사용 흐름 한눈에

| 단계 | 어디서 | 무엇을 | 결과물 |
|---|---|---|---|
| ① 온보딩 | Claude 세션 | `/lecture2md:init-course <URL> <경로>` | 워크스페이스 골격 + course.yaml 초안 |
| ② 자료 배치 | 사용자 직접 | sources/ 에 pdf·ipynb·코드 복사 → materials 확정 | course.yaml `materials:` |
| ③ 전처리 | **터미널** (장시간) | `preprocess.sh all` | build/ (전사·프레임·manifest) |
| ④ ch1 파일럿 | Claude 세션 | ingest → fill-materials → make-notes → merge → verify | docs/ch1-\*.md + 비용 실측 |
| ⑤ 배치 | 터미널 (headless) | `run_batch.sh ch2 chN` | docs/ 전 챕터 |
| ⑥ 최종화 | Claude 세션 | REVIEW 일괄 검토, `/lecture2md:add-frames` 보강 | 납품 가능한 docs/ |

---

## 4. 단계별 가이드

### ① 강좌 온보딩 — `/lecture2md:init-course`

```
> /lecture2md:init-course https://youtu.be/VIDEO_ID ~/courses/my-course
```

커맨드가 하는 일: 워크스페이스 골격 생성, 영상 메타데이터(길이·챕터·자막 유무)
조회 후 course.yaml 초안 작성, 출력 분할 정책 제안. **사용자 동의를 받은 뒤**
uv 실행 허용 규칙(`.claude/settings.json`)도 복사한다 — 이것이 없으면 headless
배치에서 파이프라인 스크립트 호출이 승인 게이트에 막힌다.

**문서 문체**는 course.yaml `style.register` 로 정한다 — 기본 `polite`(합니다체),
한다체 문서를 원하면 `plain`. 바뀌는 것은 문서가 하는 말(본문·🎙 블록·안내 문장)뿐이고
따옴표 인용·코드·헤더·표/목록의 명사형 조각은 그대로다. 규칙의 정본은
`skills/lecture2md/references/style.md` 하나이고 make-notes·merge·add-frames·ingest 가
이를 따른다. 키가 없는 기존 워크스페이스도 기본값 polite 가 적용된다.

완료 후 구조:

```
~/courses/my-course/
├── course.yaml          # 강좌 프로파일 — 강좌별 차이는 전부 여기에
├── CLAUDE.md            # 워크스페이스 규율 + 강좌 오버라이드
├── .claude/settings.json  # uv run/uvx 허용 (동의 후 복사)
├── .gitignore           # build/ 제외
├── sources/{slides,notebooks,samples,notes,env}/   # 비어 있음 — ②에서 채움
├── build/               # 비어 있음 — ③에서 채워짐
└── docs/assets/         # 비어 있음 — ④⑤에서 채워짐
```

### ② 원자료 배치 — 사용자 직접

보유 자료를 `sources/` 하위에 복사한 뒤, 세션에서 스캔을 요청하면 materials
초안(kind·role·map)을 제안받아 course.yaml 에 확정한다.

```
sources/
├── slides/*.pdf         # 강의 슬라이드   → role: reference, map: by_toc
├── notebooks/ch*.ipynb  # 실습 노트북     → 빈칸이면 role: fill
├── samples/**/*.cpp     # 샘플 코드       → role: reference, map: manual
├── notes/*.md           # 강사 보조 문서  → role: reference
└── env/requirements.txt # 실습 환경 명세
```

**role 의 의미**: `reference`(내용을 문서에 통합) / `fill`(영상 근거로 빈칸
채우기) / `asset`(변환 없이 링크만). 자료가 없어도 파이프라인은 동작한다 —
영상만으로 노트가 생성되고, 프레임이 유일한 시각 근거가 된다.

**빈칸 여부는 기계가 판정한다.** notebook/code 자료는 `l2m.py materials` 가
빈칸 셀(빈 셀·주석만·본문 없는 `def`·`pass` 뿐인 함수·`foo(\n\n)`·구문 오류·
단계 주석 아래가 비어 있는 주석 슬롯·TODO 표식)을
세어, `role: reference` 로 선언했어도 빈칸이 있으면 `fill` 로, `fill` 로
선언했어도 빈칸이 0 이면 `reference` 로 처리한다
(`declared_role` 에 선언값 보존, 매 커맨드 진입 시 `[l2m] notice`). 강사가
영상에서 채워 넣는 노트북은 TODO 표식 없이 시그니처·주석만 남아 있어 눈으로는
완성본처럼 보이기 때문이다. 의도된 빈 셀은 해당 항목에 `blanks: ignore`.
판정 확인: `uv run scripts/lib/l2m.py blanks sources/notebooks/*.ipynb`.

이 시점 이후 **sources/ 는 읽기 전용**이다. 전처리가 전체 해시 스냅샷을 떠서
verify 가 매번 불변을 검증한다. 채운 완성본으로 원본 노트북 자체를 완성시키고
싶으면 course.yaml `fill.write_back: in_place` — fill-materials 뒤에
`l2m.py write-back chN` 이 원본을 `build/sources_original/` 에 보존하고
완성본을 그 자리에 쓴 뒤 스냅샷을 갱신한다 (`--restore` 로 복원).

### ③ 전처리 — `preprocess.sh` (터미널에서, 세션 밖)

다운로드·전사에 수십 분~수 시간이 걸리므로 Claude 세션 안에서 돌리지 않는다.

```bash
cd ~/courses/my-course
bash /path/to/lecture2md/scripts/preprocess.sh all
```

내부 8단계: `fetch → transcribe → chapters → split → capture → ocr → align →
manifest`. 각 단계는 `build/state.json` 에 입력 지문을 기록해 **재실행 시 완료
단계를 건너뛴다** (중단 후 그냥 다시 실행하면 이어서 진행).

사용자 개입이 필요한 두 지점:

- **챕터 확정 (exit 3 으로 멈춘 경우)**: YouTube 챕터도 pdf 목차도 없으면
  `build/chapters.proposed.json`(또는 LLM 분할 프롬프트)이 생성된다.
  경계를 검토·수정한 뒤 확정한다:
  ```bash
  bash .../preprocess.sh chapters --confirm
  bash .../preprocess.sh all        # 나머지 단계 계속
  ```
- **전사 품질 게이트 (exit 2 로 멈춘 경우)**: whisper 반복 루프·침묵 환각이
  감지되면 손상 구간을 보고하고 멈춘다. 모델 변경이나 원인 확인 후:
  ```bash
  bash .../preprocess.sh --stage transcribe --force
  ```

완료 후 구조:

```
build/
├── state.json               # 단계별 완료 지문 (멱등 재개 근거)
├── sources.hashes.json      # 원본 불변 검사 기준
├── chapters.json            # 확정된 챕터 경계
├── media/
│   ├── video.mp4  info.json
│   └── transcript.txt       # 한 줄 = "[절대초] 텍스트"
├── frames_raw/              # 전역 캡처 (장면 전환 + phash 중복 제거)
├── logs/                    # 단계별 로그
└── chN/                     # 챕터마다
    ├── transcript.txt  frames/  frames_ocr/  frames.json
    ├── align.json           # 슬라이드 pdf ↔ 타임라인 정렬 (pdf 있을 때)
    └── manifest.json        # ★ 커맨드가 소비하는 유일한 계약
```

### ④ ch1 파일럿 — Claude 세션에서 (규칙·비용 보정)

배치 전에 챕터 하나로 품질과 토큰 비용을 실측한다. 한 세션 = 한 챕터.

```
> /lecture2md:ingest ch1          # 참조 자료 정규화 → build/ch1/ingested/*.md
> /lecture2md:fill-materials ch1  # 빈칸 실습 채우기 → practice_filled.* + ingested/*.md
> /lecture2md:make-notes ch1      # 상세 강의 노트   → build/ch1/notes.md
>                                 #   (fill 자료 없으면 자동 스킵)
> /lecture2md:merge ch1           # 3원 병합         → docs/ch1-01-슬러그.md (+ 문서가 2개 이상이면 index.md)
> /lecture2md:verify ch1          # 결정론 검사 + LLM 의미 검사
```

각 커맨드 후 생기는 것:

| 커맨드 | 산출물 | 확인 포인트 |
|---|---|---|
| ingest | `build/ch1/ingested/*.md` (출처 숨김 주석 포함) | 미배정 자료 보고 여부 |
| fill-materials | `build/ch1/practice_filled.ipynb` + `ingested/notebook-*.md` | 영상 근거 주석, 정규화 md 생성 여부 |
| make-notes | `build/ch1/notes.md` + manifest `sections` 슬러그 고정 | `l2m.py notes-ratio ch1` 범위(강의 0.5~0.7 · talk 0.4~2.0), 프레임 이미지 채택 목록(A 시각 구조 · B 시연 과정·결과 화면) |
| merge | `docs/ch1-*.md`, `docs/index.md`(문서 2개 이상일 때), `docs/assets/` | 챕터당 1파일 여부·네비게이션 링크·하드 랩 없음·원시 HTML 없음·문체(`style.register`) 통일 |
| verify | `build/logs/verify-ch1.json`, `review-ch1.md` | **exit 0 PASS / 1 REVIEW / 2 FAIL** |

파일럿 결과를 보고 course.yaml(분량·모델 라우팅)과 규칙을 보정한 뒤 배치로
간다. 모델 라우팅은 `models:` (make-notes·merge 상위 / ingest·verify 하위)로
지정하며 `model_aliases:` 로 실제 모델명을 바꿀 수 있다.

**비용 실측**: 파일럿을 headless 로 돌리면(`run_batch.sh ch1 ch1`) 커맨드별
토큰·비용이 `build/logs/costs.jsonl` 에 자동 기록되고, 다음이 전체 강좌
비용을 챕터 길이 비례로 외삽 추정한다:

```bash
uv run /path/to/lecture2md/scripts/cost_report.py report
```

대화형 세션으로 돌린 파일럿은 자동 기록되지 않는다 — 세션 안에서 `/cost` 로
확인한다.

### ⑤ 배치 — `run_batch.sh` (터미널, headless)

```bash
cd ~/courses/my-course
bash /path/to/lecture2md/scripts/run_batch.sh ch2 ch7        # [--yes: 프롬프트 생략]
```

- 챕터×커맨드 순서로 `claude -p` 를 호출하고, 완료 단계는 state.json 으로
  스킵한다 — **중단됐으면 같은 명령을 다시 실행하면 그 지점부터 재개**된다.
- ch1 파일럿 완료 기록(`build/logs/verify-ch1.json`)이 없으면 경고한다.
- 일시적 API 오류는 1회 재시도 후, 실패 지점을 명시하고 중단한다.
- verify 게이트: **FAIL(2) → 배치 중단** / REVIEW(1) → `build/logs/review-chN.md`
  에 누적하고 계속.
- 커맨드마다 토큰·비용이 `build/logs/costs.jsonl` 에 실측 기록되고, 배치
  종료 시 챕터×커맨드 비용 표와 미실측 챕터 외삽 추정이 출력된다
  (`cost_report.py report` 로 언제든 재출력).

### ⑥ 보강·최종화 — Claude 세션에서

- **누적 REVIEW 일괄 검토**: `build/logs/review-ch*.md` 를 열어 항목별로 확인.
- **프레임 이미지 증분 보강**: 완성된 문서에 다이어그램·도표·정리 슬라이드나
  시연의 작업 과정·결과 화면이 부족하면 재생성 없이 추가할 수 있다:
  ```
  > /lecture2md:add-frames ch3
  ```
  앵커(t)와 프레임(t)이 같은 타임라인을 쓰므로 정확한 섹션에 삽입되고,
  notes.md 에도 미러링되어 이후 merge 재실행에도 유실되지 않는다.
  선별 기준은 make-notes 와 같은 `skills/lecture2md/references/frames.md` 한 곳이다
  (content_type 무관): **A** 산문으로 전달이 손실되는 시각 구조(다이어그램·도표·
  비교표·판서·정리 슬라이드), **B** 시연의 작업 과정·결과 화면(에이전트 진행 상황·
  검증/테스트 출력·결과 UI·전/후 비교). B 화면의 코드·출력은 여전히 텍스트로 전사하고
  이미지는 함께 싣되, 같은 상태가 이어지면 의미 있는 상태 변화마다 한 장만.
- index.md 목차·저작권 고지(문서가 하나라 index 가 없으면 문서 머리말의 고지·원본 영상 링크) 확인 후 docs/ 를 납품(개인 학습용 내부 보관 한정).

---

## 5. 검증 체계

`/lecture2md:verify chN` 은 2단 구조다. 1단(결정론, `verify_checks.py`)이
기계로 검사 가능한 것을 전부 맡고, 통과 시에만 2단(LLM 의미 검사 — 통합 누락·
정합성 표본 대조·시연 섹션의 이미지 누락·문체 일관성)이 돈다.

| 1단 검사 | 내용 | 위반 시 |
|---|---|---|
| 원본불변 | sources/ 해시가 스냅샷과 동일 | FAIL |
| 분할무결성 | prev/next/index 링크, 깨진 상대 링크, 대상 문서의 헤더 자동 앵커에 없는 `#앵커` 링크, 챕터당 1파일(과분할), index 가 필요한데 없음 | FAIL |
| 제목 | 마크가 합쳐진 챕터(manifest `doc_slug`)의 파일명·H1 이 챕터 제목(manifest `title`)과 다름 | REVIEW |
| 분할무결성(고지) | index.md 의 재배포 금지 고지 / index 를 만들지 않는 강좌면 각 문서 머리말의 고지·원본 영상 링크, 남아 있는 index.md | REVIEW |
| 앵커형식 | 섹션 헤더 아래 ▶ 링크(·`[//]: # (v= t=)`) 문법, 영상 ID ↔ course.yaml videos, 시간 단조성, ▶ 링크 ID·t 일치 | FAIL/REVIEW |
| provenance | 통합 블록의 출처 숨김 주석(`[//]: # (src: …)`, 이전 형식 `<!-- src: -->` 도 읽음), ingested 반영 여부 | REVIEW |
| 전사품질 | 밀도·고유율·반복 점유율 (whisper 환각 검출) | FAIL |
| 분량·커버리지 | notes_ratio 범위(마크업 제외 본문 기준 — talk 는 코드 블록과 출처 프레임 OCR 과 겹치는 화면 원문 줄도 제외), 10분 버킷 커버리지 | REVIEW |
| 프레임활용 | 프레임이 있는데 문서 이미지 0개 | REVIEW |
| 시크릿 | 토큰·키 패턴 유출 스캔 | FAIL |
| 실습완성 | fill 자료(선언 또는 빈칸 검출)의 완성본 존재·잔여 빈칸 0·구문 오류 0·docs 본문 통합 | FAIL |
| 실습완성(근거) | 채운 셀의 근거 표식(`[화면]`/`[음성]`/`[자료]`/맥락)·전사/OCR 에 없는 문구의 `⚠ 문구 추정` 표식·`[화면]` 주장 대조(`l2m.py fill-audit`)·미정의 이름·맥락 셀의 가시 경고·실행 출력 반영 | REVIEW |
| 하드랩 | 문단 중간 줄바꿈 (한 문단 = 한 줄 계약) | FAIL |
| 원시HTML | docs·index 의 `<a id>`·`<!-- -->`·HTML 태그 (펜스·인라인 코드 속은 제외, 허용 태그는 `verify.allow_html_tags` — 기본 없음) | FAIL |
| 숨김주석 | 렌더링에 노출되는 `[//]: # (…)` — 괄호 안 괄호, 문단·목록·표에 빈 줄 없이 붙음 | FAIL |
| 문체 | 코드·인용·헤더·표 밖 문장 어미(`-니다.` 대 `-다.`)가 `style.register` 와 다른 문장이 3개·5% 이상 | REVIEW |

전사 품질은 독립 실행도 가능: `uv run scripts/transcript_qa.py [chN]`
(exit 2 = 사용 불가, make-notes 가 진입 시 자동 게이트). 불량 판정이면 반복 루프
구간을 `transcript.ignore_ranges` 후보로 출력한다 — 그 구간에 나레이션이 없으면
(본편 뒤에 붙인 원본 영상·음악·긴 휴식) 재전사가 아니라 선언이 정답이다.

## 6. 트러블슈팅

| 증상 | 원인·처치 |
|---|---|
| 배치가 조용히 멈춤 | 로그(`build/logs/<cmd>-<ch>.log`) 확인 → 같은 명령 재실행으로 재개 |
| headless 에서 uv 호출이 거부됨 | 워크스페이스를 대화형으로 한 번 열어 신뢰 승인 (settings.json 활성화). run_batch 는 `--allowedTools` 로 이중 방어됨 |
| 전사가 같은 문구 반복(환각 루프) | `transcript_qa.py` 가 검출. **그 구간에 나레이션이 있으면** 모델 교체 후 `preprocess.sh --stage transcribe --force` 재전사(임계치는 course.yaml `verify.transcript_*`). **나레이션이 없으면**(본편 뒤 원본 영상·음악·긴 휴식) 재전사해도 같다 — 게이트가 출력한 구간을 `transcript.ignore_ranges` 에 선언하고 `preprocess.sh` 재실행(재전사 없이 게이트만 다시 돈다) |
| 본편이 끝난 뒤 원본 영상이 길게 붙어 있음 | `transcript.ignore_ranges: [[시작초, 끝초]]` — 전사 줄·챕터·커버리지 버킷에서 모두 빠진다. 그 구간만인 챕터는 `chapters` 단계가 버린다 |
| yt-dlp 다운로드 실패 | fetch 가 원인(연령 제한/멤버십/비공개/지역)을 구분 보고 — `--cookies-from-browser` 인증 안내 참고 |
| 챕터 경계가 이상함 | `build/chapters.proposed.json` 수정 → `preprocess.sh chapters --confirm`, 또는 course.yaml `chapters:` 에 수동 지정 (최우선) |
| 챕터 제목(→ 파일명·H1)이 문서를 대표하지 못함 | 마크가 합쳐진 챕터의 제목은 원래 마크 중 가장 긴 것(오프닝·인트로·마무리 같은 일반 제목 제외)이다. 경계는 그대로 두고 제목만 바꾸려면 course.yaml `chapters:` 를 **t_start 없이** `[{title: "…"}, {title: ~}]` 로 적는다(확정된 챕터 순서대로, `~` 는 자동 제목). 제안 파일을 고쳐 `--confirm` 한 제목은 chapters 단계가 다시 돌면(`--force`·전사 변경) 되돌아가지만 course.yaml 은 매번 다시 적용된다. 적용: `preprocess.sh --stage chapters` → `--stage split` → `--stage manifest`(manifest `title`·`doc_slug` 갱신) → `/lecture2md:merge chN`. 챕터 개수가 바뀌면 chapters 단계가 목록을 보여 주고 멈춘다 |
| talk 문서가 `notes_ratio` 상한(2.0) 초과로 REVIEW | talk 는 화면 원문(코드 블록, 출처 프레임 OCR 과 겹치는 목록·표·인용 줄)을 빼고 잰다 — `l2m.py notes-ratio chN` 의 `screen_chars` 가 뺀 글자수다. 화면 원문 블록 뒤에 그 프레임의 `[//]: # (src: frame v=1 t=…)` 가 없으면 빠지지 않는다. 그래도 넘으면 REVIEW 는 보고 대상일 뿐이다 — 화면 정보·근거를 깎아 맞추지 않는다. 상한이 0.75 로 찍히면 course.yaml 에 `verify.notes_ratio: [0.4, 0.75]` 가 직접 적혀 있는 것이다 — 그 줄을 지워야 talk 기본값 0.4~2.0 이 적용된다 |
| 챕터가 잘게 쪼개져 문장 몇 줄짜리 문서가 나옴 | 콘텐츠 영상의 YouTube 챕터 마크는 30초~몇 분 단위다 — `chapter_min_sec` 을 올려 이웃에 흡수시킨다. 흡수된 경계는 manifest `chapter_marks` 로 남아 문서 안 H2 골격이 되므로 주제 구분을 잃지 않는다 |
| 말하는 사람·b롤 프레임이 너무 많아 열람 비용이 큼 | 전처리가 상시 표시 텍스트(워터마크·UI)와 화면 자막을 걷어낸 뒤 화면 고유 텍스트가 없는 프레임을 `kind: footage` 로 내린다(실측: 152장 중 84장). make-notes 는 이 프레임을 열지 않는다. 라벨 적은 다이어그램까지 걸러지면 `capture.frame_triage: off` |
| 완성 문서에 다이어그램이나 시연 화면(에이전트 진행·PASS·결과 앱)이 빠짐 | `/lecture2md:add-frames chN` 으로 재생성 없이 증분 삽입. verify 2단 `[시각자료]` 가 이미지 없는 시연 섹션과 후보 프레임 t 를 적어 둔다 |
| 기존 docs 가 한다체라 verify 가 `문체` REVIEW | `style.register` 기본값이 polite(합니다체)로 바뀌었다. 한다체를 유지하려면 course.yaml 에 `style: {register: plain}`, 합니다체로 바꾸려면 `/lecture2md:merge chN` 재실행(병합하면서 어미를 맞춘다) |
| crv 캡처 도구 | 스텁 상태 — `L2M_CRV_CMD` 템플릿 주입 전까지 alt 폴백(scenedetect+phash) 자동 사용 |
| 코드 화면 프레임이 수십 분씩 없음 | 타이핑 화면은 장면 전환이 없다 — `capture.sample_every_sec`(code/mixed 기본 30초) 주기 샘플링 + OCR 텍스트 중복 제거(`ocr_dedup_ratio`)로 `preprocess.sh --stage capture --force` 재캡처 |
| 배치가 세션 한도(429)로 멈춤 | run_batch 가 결과 json 의 "resets …" 를 읽어 리셋까지 대기 후 재시도한다(최대 3회). 기다리지 않으려면 `L2M_BATCH_NO_WAIT=1` |
| 되돌려 쓴(write-back) 노트북을 처음부터 다시 채우고 싶음 | `l2m.py write-back chN --restore` 로 원본 복원 후 fill-materials 재실행 — 복원 없이는 빈칸이 없어 reference 로 처리된다 |
| 채운 실습이 지어낸 것 같음 | `uv run scripts/lib/l2m.py fill-audit chN` — 셀별 근거 등급·전사/OCR 에 없는 문구·`[화면]` 주장 대조 결과를 보여 준다 |
| 문서에 `&lt;a id=…&gt;`·`&lt;!-- v=1 t=0 --&gt;` 가 보임 / verify `원시HTML` FAIL | 이전 형식 docs 다. 워크스페이스에서 `uv run <플러그인>/scripts/lib/l2m.py migrate-html --dry-run --diff` 로 바뀔 내용을 본 뒤 `migrate-html` 실행. merge 를 다시 돌리지 않으므로 손으로 고친 내용은 그대로이고, 실행 전 원본을 `build/review/<날짜>/migrate-html-<시각>/` 에 백업한다. 멱등이라 다시 돌려도 바뀌지 않는다. 옮길 수 없는 HTML(`<details>` 등)이 남으면 exit 1 로 목록을 보고한다 |
| 헤더를 고쳤더니 index 링크가 FAIL | 문서 안 링크는 헤더 텍스트로 만든 자동 앵커에 걸린다 — `l2m.py anchors docs/<문서>.md` 의 `id` 로 링크를 고친다 |

## 7. 저장소 구조 (플러그인)

```
.claude-plugin/              plugin.json + marketplace.json (원격 설치용)
commands/                    슬래시 커맨드 7종 (init-course, ingest, make-notes,
                             fill-materials, merge, verify, add-frames)
skills/lecture2md/           공통 규칙·계약 + content_type/kind 별 참조 문서
scripts/                     전처리·정렬·검증·배치 (uv 인라인 스크립트)
  lib/l2m.py                 course.yaml·state.json 유일 접근 계층 (CLI) — blanks(빈칸·의심 셀 검출),
                             fill-context(빈칸별 전사·OCR 슬라이스), fill-audit(채운 코드 근거 감사),
                             limit-wait(429 리셋 대기 계산), write-back(완성본을 원본 자리에),
                             anchors(헤더 자동 앵커 id·섹션 시간), migrate-html(원시 HTML 이행)
  preprocess.sh              전처리 8단계 드라이버 (멱등)
  transcript_qa.py           전사 품질 게이트
  verify_checks.py           결정론 검사 — exit PASS(0)/REVIEW(1)/FAIL(2)
  run_batch.sh               headless 배치 (재시도·재개·verify 게이트·비용 실측)
  cost_report.py             토큰·비용 실측 기록/보고 + 전체 강좌 외삽 추정
  alt/                       capture 폴백 (scenedetect + phash + 주기 샘플링)
templates/                   course.yaml / CLAUDE.md / gitignore / settings.json
tests/                       fixture 생성기 + 구조 자동 검증
```

## 8. 회귀 테스트

```bash
bash tests/run_structure_tests.sh
```

구조 검증(앵커·링크·원시 HTML·provenance·전사품질·분량·시크릿·migrate-html)은 자동,
`[37]` 은 markdown-it-py 로 HTML 비허용 렌더 결과까지 확인한다. LLM 출력의 내용
diff 는 수동 검토 대상이다. 커맨드·SKILL 개정 시 반드시 실행한다.
