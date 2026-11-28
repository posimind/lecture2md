# lecture2md — 강의 자료 통합 문서화 플러그인 구축 계획

> 프리젠테이션 위주의 장시간(1~9시간) YouTube 강의 영상과 부속 강의 자료
> (pdf 슬라이드, ipynb, md, cpp 등 샘플 코드)를 **통합**하여, 분할·네비게이션이
> 적용된 상세 markdown 강의 문서 세트를 생성하는 재사용 가능한
> Claude Code 플러그인 구축 계획.

---

## 1. 목표와 설계 원칙

**목표**: 강좌 하나를 넣으면 `docs/` 아래에 챕터·섹션 단위로 분할되고
목차·전후 링크·타임스탬프 링크가 걸린 markdown 강의 노트 세트가 나온다.
도구는 플러그인에 축적되어 여러 강좌에 재사용된다.

| 원칙 | 내용 |
|---|---|
| 도구-데이터 분리 | 개선은 플러그인에 축적, 강좌는 소모성 워크스페이스 |
| 입력-중간-출력 분리 | sources 는 절대 수정 금지, build 는 재생성 가능, docs 만 납품물 |
| 프로파일 수렴 | 강좌별 차이(경로 포함)는 전부 course.yaml |
| 계약 기반 연동 | 전처리 스크립트 ↔ 커맨드는 `manifest.json` 으로만 통신, 파일명 파싱 금지 |
| 3원 근거 + 통합 | 음성·프레임·부속 자료를 근거로 쓰고, 참조 자료는 내용까지 통합 |
| 타임스탬프/챕터 앵커 | 영상계 자료는 `v/t` 앵커, 문서계 자료는 페이지↔타임라인 정렬로 조인 |
| 단원 단위 세션 | 한 Claude Code 세션 = 한 챕터 |
| 자막 우선 / 파일럿 우선 | 공식 자막이 있으면 전사 생략, ch1 파일럿으로 규칙 보정 후 배치 |
| 결정론 우선 검증 | 기계로 검사 가능한 것은 스크립트가, 의미 판단만 LLM 이 수행 |

---

## 2. 전체 아키텍처

```
┌─ 재사용 도구 = 이 저장소 (lecture2md 플러그인) ──────────────────────┐
│  ├─ .claude-plugin/plugin.json                                      │
│  ├─ commands/  init-course, ingest, make-notes, fill-materials,     │
│  │             merge, verify                                        │
│  ├─ skills/    lecture2md (규칙·절차 + content_type/kind 별 참조 문서)│
│  ├─ scripts/   전처리·정렬·검증·배치 드라이버 (+alt 폴백)             │
│  ├─ templates/ course.yaml, CLAUDE.md, .gitignore                   │
│  └─ tests/     fixture 강의 + 구조 검증 스크립트                     │
└──────────────────────────────────────────────────────────────────┘
                          │ /lecture2md:init-course 로 강좌마다 인스턴스화
                          ▼
┌─ 강좌별 워크스페이스 (플러그인 저장소 밖, 예: ~/courses/<name>) ──────┐
│  ├─ course.yaml   프로파일 (경로·자료·챕터·출력 정책)                 │
│  ├─ CLAUDE.md     공통 템플릿 + 강좌 오버라이드                       │
│  ├─ sources/      [입력] 원자료 — 읽기 전용                           │
│  ├─ build/        [중간물] 전사·프레임·OCR·manifest·중간본            │
│  └─ docs/         [최종물] 분할된 md 문서 세트 + index                │
└──────────────────────────────────────────────────────────────────┘
```

**데이터 흐름 (3원 통합)**

```
YouTube 영상 ──▶ 전처리(전사+프레임+정렬) ──────────────────┐
sources/ 자료 ──▶ /ingest (정규화 md) ──────────────────────┼──▶ /make-notes ──▶ /merge ──▶ docs/
실습 빈칸    ──▶ /fill-materials (영상 근거로 채움 → 정규화 md) ┘
```

---

## 3. 플러그인 패키징·설치

- **이 저장소가 플러그인 본체다.** 별도 `~/tools/` 복사본을 두지 않는다.
- 개발·사용은 로컬 설치로 시작: `claude plugin` 로컬 경로 등록 또는
  `--plugin-dir` 지정. marketplace 배포는 안정화 후 선택 사항.
- 커맨드 문안에서 스크립트를 참조할 때는 절대경로를 하드코딩하지 않고
  **`${CLAUDE_PLUGIN_ROOT}/scripts/...`** 를 사용한다.
- 커맨드 이름 `/merge`, `/verify` 등은 범용어라 타 플러그인·스킬과 충돌할 수
  있으므로, 문서·스크립트·배치 드라이버에서는 항상 **네임스페이스 호출**
  (`/lecture2md:merge`) 을 기본 표기로 쓴다.
- course.yaml 에 `schema_version: 1` 을 두고 커맨드 진입 시 검증한다.
  플러그인이 스키마를 올릴 때는 마이그레이션 절차를 CHANGELOG 에 기록한다.

---

## 4. 인터페이스 계약 (전처리 ↔ 커맨드)

### 4.1 앵커 스펙

- **기계용 앵커**: `<!-- v=1 t=1234 -->` (v: videos 목록의 1-기반 인덱스,
  t: 정수 초). 단일 영상 강좌도 `v=1` 을 생략하지 않는다 — 파서 단일화.
- **독자용 링크**: 각 섹션 헤더 아래에 가시적 타임스탬프 링크를 함께 출력한다.
  예: `[▶ 1:02:14](https://youtu.be/VIDEO_ID?t=3734)`. 학습 시 원본 구간
  재생으로 바로 이동할 수 있게 하는 것이 문서 활용도의 핵심이다.

### 4.2 `build/chN/manifest.json` — 챕터 계약 (schema 1)

전처리 산출물의 **유일한** 소비 인터페이스. 커맨드는 프레임 파일명이나
디렉토리 구조를 직접 해석하지 않는다.

```json
{
  "schema": 1,
  "video": {"index": 1, "id": "VIDEO_ID", "t_start": 3600, "t_end": 7200},
  "transcript": {"path": "transcript.txt", "ts_unit": "sec", "source": "captions|whisper-turbo"},
  "chapter_marks": [{"title": "...", "t": 0}],
  "frames": [
    {"file": "frames/0042.jpg", "t": 3721, "kind": "slide", "ocr": "frames_ocr/0042.txt", "pdf_page": 12},
    {"file": "frames/0043.jpg", "t": 3735, "kind": "code",  "ocr": "frames_ocr/0043.txt", "pdf_page": null}
  ],
  "slide_timeline": [
    {"pdf": "slides/ch1.pdf", "page": 12, "t_first": 3721, "t_last": 3892, "score": 0.91}
  ],
  "unaligned": {"frames": ["frames/0087.jpg"], "pdf_pages": [15, 16]},
  "sections": [
    {"slug": "lifecycle-management", "title": "2.3 Lifecycle Management", "t": 3600}
  ]
}
```

### 4.3 슬라이드↔타임라인 정렬 (핵심 명세)

챕터 단위 매핑만으로는 병합이 불가능하다. **"pdf 몇 페이지가 영상 몇 초
구간인가"** 를 전처리 단계에서 확정해 manifest 에 기록한다.

- `scripts/align_slides.py`:
  1. pymupdf 로 pdf 페이지별 텍스트 추출·정규화
  2. 프레임 OCR 텍스트와 토큰 유사도 매칭 (rapidfuzz), 시간 순서 단조성
     제약으로 오매칭 억제 (슬라이드는 대체로 순방향 진행)
  3. 결과를 `frames[].pdf_page` + `slide_timeline` 으로 기록
  4. 임계치(기본 0.55) 미달 프레임·미등장 페이지는 `unaligned` 로 보고 —
     /merge 가 사용자 확인 대상으로 표시
- /make-notes 는 `slide_timeline` 이 있으면 프레임 OCR 대신 **pdf 원문을
  슬라이드 복원의 정본**으로 사용한다 (화질·OCR 오류 원천 제거). 강사가
  말로만 보충한 내용은 pdf 내용과 구분해 표기한다.

### 4.4 섹션 슬러그 안정성

최초 생성된 슬러그를 manifest `sections` 에 고정하고 재실행 시 재사용한다
(문서 간 링크 불변). 한글 슬러그 허용 + **NFC 정규화 강제** (macOS NFD 이슈).

### 4.5 `build/state.json` — 증분 처리/멱등성

단계별 입력 해시를 기록해 상류 변경 시에만 하류를 재생성한다.
배치 중단 후 재개의 근거이기도 하다.

```json
{"ch1": {
  "transcribe":  {"in": "sha256:ab..", "done": "2026-07-09T10:00"},
  "align":       {"in": "sha256:bc..", "done": "2026-07-09T10:20"},
  "make-notes":  {"in": "sha256:cd..", "done": null}
}}
```

---

## 5. course.yaml — 강좌 프로파일

```yaml
schema_version: 1
title: "Adaptive AUTOSAR 심화"          # 예시: C++ 코드 강의
language: ko

# ── 영상 (복수 영상/플레이리스트를 스키마로 수용, 구현은 단일 영상 우선) ──
videos:
  - url: "https://youtu.be/VIDEO_ID"    # index 1 (앵커의 v=1)
# playlist: "https://youtube.com/playlist?list=..."   # 추후 확장 슬롯

# ── 경로 (상대/절대·외부 스토리지 모두 허용) ─────────────────────────
paths:
  sources: sources/            # 원자료 (읽기 전용)
  build:   build/              # 중간물 (재생성 가능)
  docs:    docs/               # 최종 markdown 산출물
  assets:  docs/assets/        # 문서가 참조하는 이미지·원본 사본

# ── 전사 / 챕터 / 캡처 ──────────────────────────────────────────────
transcript:
  source: auto                 # auto: 공식 자막 우선, 없으면 whisper
  whisper_model: mlx-community/whisper-large-v3-turbo
  ignore_ranges: []            # 나레이션 없는 구간 [[시작초, 끝초], ...] (끝 null = 영상 끝)
                               # 품질 게이트·챕터·분할·verify 가 없는 것으로 취급
domain_glossary: [AUTOSAR, ara::com, SOME/IP, Adaptive Platform, Execution Management]
chapters: auto                 # §7.2 의 3단계 폴백. 수동 지정 시 목록 기입
chapter_min_sec: 0             # 이보다 짧은 챕터는 이웃에 흡수 (0 = 끔).
                               # 흡수된 경계는 manifest chapter_marks 로 보존
content_type: code             # code | theory | mixed | talk — make-notes 절차 분기
capture:
  tool: crv                    # 폴백: alt/ (scenedetect + phash)
  min_gap_sec: 2               # 캡처 프레임 간 최소 간격
  dedup: phash                 # 유사 프레임 제거 방식
  frame_triage: auto           # auto|off — 화면 고유 텍스트 없는 프레임을 footage 로

# ── 자료 (role 로 처리 방식 선언) ───────────────────────────────────
materials:
  - kind: pdf                  # 강의 슬라이드 원본
    path: sources/slides/*.pdf
    role: reference            # 내용을 문서에 통합
    map: by_toc                # 챕터 매핑: by_toc | by_filename | manual
  - kind: notebook
    path: sources/notebooks/ch*.ipynb
    role: fill                 # 빈칸 채우기 대상
    map: by_filename
  - kind: code                 # C++ 샘플 코드
    path: sources/samples/**/*.{cpp,hpp,rs}
    role: reference
    map: manual
    chapter_map: {ch2: ["samples/ipc/*"], ch4: ["samples/em/*"]}
  - kind: md                   # 강사 제공 보조 문서
    path: sources/notes/*.md
    role: reference
    map: by_filename
  - kind: dataset              # 문서에 통합하지 않고 링크만
    path: sources/data/*.csv
    role: asset
env_manifest: sources/env/requirements.txt

# ── 출력 분할 정책 ─────────────────────────────────────────────────
output:
  split: chapter               # chapter: 챕터당 1파일(기본) | section: H2 단위 분할
  max_chars_per_file: 60000    # 초과 시 가장 가까운 섹션(H2) 경계에서 분할
  filename: "{{ch}}-{{nn}}-{{slug}}.md"   # 예: ch1-02-lifecycle-management.md
  index: true                  # docs/index.md 목차 + 각 파일 prev/next 링크
  toc_depth: 2
  frame_images: diagrams       # §10.3: 시각 구조 + 시연 과정·결과 화면만 이미지, 코드는 텍스트

# ── 문서 문체 ─────────────────────────────────────────────────────
style:
  register: polite             # polite: 합니다체(기본) | plain: 한다체 — 본문 서술에만

# ── 모델 라우팅 (파일럿 실측 후 조정) ────────────────────────────────
models:
  make-notes: high             # 상위 모델
  merge: high
  ingest: low                  # 하위 모델
  verify: low

verify: {notes_ratio: [0.5, 0.7], coverage_bucket_min: 5}
```

**materials.role 의미**

| role | 처리 | 대표 예 |
|---|---|---|
| reference | /ingest 로 정규화 md 변환 → /merge 가 본문에 통합 | pdf 슬라이드, 보조 md, 샘플 cpp |
| fill | /fill-materials 로 영상 근거 빈칸 채우기 → ingested/ 정규화 → /merge 가 본문에 통합 | 빈칸 있는 ipynb, 스켈레톤 코드 |
| asset | 변환 없이 docs/assets/ 사본 + 링크만 | 데이터셋, 대용량 첨부 |

**유효 role (선언보다 실측)**: notebook/code 자료는 `l2m.py materials` 가
빈칸 셀을 기계 검출(`blanks`)해 `reference` 선언이라도 빈칸이 있으면 `fill`
로 돌려준다. `--role` 필터·verify `실습완성`·배치 `stage-check` 모두 이 유효
role 을 쓴다. 의도된 빈 셀은 항목별 `blanks: ignore`. 검출 종류: empty ·
comment-only · marker(TODO/빈칸/___) · def-only(본문 없는 def/class) ·
docstring-only · pass-only · empty-call(`foo(\n\n)`).

---

## 6. 강좌 워크스페이스 디렉토리

```
<workspace>/
├── course.yaml
├── CLAUDE.md
├── sources/                     # [입력] 읽기 전용 — 파이프라인이 절대 수정 안 함
│   ├── slides/*.pdf
│   ├── notebooks/ch*.ipynb      # 빈칸 원본
│   ├── samples/**/*.cpp
│   ├── notes/*.md
│   └── env/requirements.txt
├── build/                       # [중간물] 전부 재생성 가능 — .gitignore 대상
│   ├── state.json               # 증분 처리 상태 (§4.5)
│   ├── logs/<cmd>-<ch>.log
│   ├── ch1/
│   │   ├── manifest.json        # 챕터 계약 (§4.2)
│   │   ├── transcript.txt
│   │   ├── frames/  frames_ocr/
│   │   ├── ingested/            # /ingest·/fill-materials 산출: 정규화 md
│   │   │   ├── slides-ch1.md    #   (출처·페이지 provenance 주석 포함)
│   │   │   └── samples-ipc.md
│   │   ├── notes.md             # /make-notes 산출
│   │   └── practice_filled.ipynb
│   └── ch2/ ...
└── docs/                        # [최종물] 납품 문서 세트
    ├── index.md                 # 전체 목차 + markmap
    ├── ch1-01-overview.md       # output 정책에 따라 분할된 파일들
    ├── ch1-02-lifecycle.md      #   각 파일 상단: prev / index / next 링크
    ├── ...
    └── assets/                  # 다이어그램 이미지, filled ipynb 최종본, asset 사본
```

경로 규율 세 줄 요약: **sources 는 손대지 않고, build 는 지워도 되고,
docs 만 밖으로 나간다.** 커맨드와 스크립트는 경로를 하드코딩하지 않고
course.yaml `paths:` 를 통해서만 접근한다 (외부 스토리지 지정 가능).

---

## 7. 전처리 파이프라인 (세션 밖 실행)

9시간 영상의 다운로드·전사·프레임 추출은 수십 분~수 시간이 걸리므로
**Claude Code 세션 안에서 동기 실행하지 않는다.** 통합 드라이버
`scripts/preprocess.sh` 를 터미널에서 직접(또는 세션에서 백그라운드로)
실행하고, 커맨드는 완료된 manifest 만 소비한다.

### 7.1 단계

```
preprocess.sh [chN|all]
  1. fetch        yt-dlp 로 영상·자막·챕터 메타데이터 확보
  2. transcribe   공식 자막 있으면 변환만, 없으면 mlx-whisper turbo
  3. chapters     §7.2 폴백 규칙으로 챕터 경계 확정 → 사용자 확인
  4. split        챕터별 transcript / 구간 분할
  5. capture      crv (폴백: scenedetect+phash) 로 프레임 추출·중복 제거
  6. ocr          프레임 OCR (frames_ocr/)
  7. align        align_slides.py — pdf 페이지↔타임라인 정렬 (§4.3)
  8. manifest     챕터별 manifest.json 생성, state.json 갱신
```

각 단계는 state.json 해시를 확인해 이미 완료된 단계를 건너뛴다(멱등).

### 7.2 챕터 결정 폴백 (chapters: auto)

1. **YouTube 챕터 메타데이터**가 있으면 그대로 사용
2. 없고 슬라이드 pdf 에 목차가 있으면 **by_toc + 정렬 결과(slide_timeline)**
   로 경계 추정
3. 둘 다 없으면 **전사 기반 LLM 분할**: 30분 윈도우로 주제 전환 후보를
   뽑아 경계 목록을 제안 → **사용자 확인 후 확정** (자동 확정 금지)

수동 지정(`chapters:` 에 목록 기입)이 항상 최우선.

### 7.3 다운로드 유의사항

연령 제한·멤버십·비공개 영상은 yt-dlp 쿠키 인증(`--cookies-from-browser`)이
필요할 수 있다. preprocess.sh 는 fetch 실패 시 원인(인증/지역/삭제)을
구분해 보고한다.

---

## 8. 슬래시 커맨드 (6종)

모든 커맨드는 진입 시 course.yaml `schema_version` 을 검증하고, 스크립트는
`${CLAUDE_PLUGIN_ROOT}/scripts/` 로 참조한다.

### 8.1 `/lecture2md:init-course <URL> [이름]`

1. 워크스페이스 골격 생성: course.yaml(템플릿), CLAUDE.md, sources/ 하위
   골격(slides/notebooks/samples/notes/env), .gitignore
2. 영상 메타데이터(길이·챕터 유무·자막 유무)를 조회해 course.yaml 초안 기입
3. 사용자에게 보유 자료를 sources/ 에 배치하도록 안내한 뒤 스캔하여
   materials 초안을 kind·role·map 과 함께 제안
4. output.split / max_chars_per_file 초기값 제안 — 기본 split: chapter 를
   유지하고, 사용자가 섹션 단위 파일을 명시적으로 원할 때만 section 제안
5. 전처리 실행 안내: `preprocess.sh` 를 터미널에서 실행하도록 명령어 출력

### 8.2 `/lecture2md:ingest chN` — 참조 자료 정규화

```markdown
course.yaml materials 중 role: reference 를 chN 매핑 기준으로 처리해
{{paths.build}}/chN/ingested/*.md 를 생성하라.

kind 별 규칙 (상세: skills references/ingest-formats.md):
- pdf: 텍스트+구조(제목/불릿/표) 추출, 다이어그램은 이미지로 잘라
  {{paths.assets}} 에 저장 후 링크. 모든 블록에 출처 주석
  <!-- src: slides/ch1.pdf p.12 --> 를 남긴다
- code(cpp/rs/py 등): 파일 개요 → 핵심 심볼 설명 → 주석 포함 원문 코드 블록
  순으로 md 화. 영상에서 다루는 부분과의 매칭을 위해 심볼명을 헤더로 노출
- md: 챕터 매핑만 확인하고 provenance 주석을 얹어 통과
- 챕터 매핑: map 규칙(by_toc/by_filename/manual) 적용, 매핑 불가 자료는
  "미배정" 목록으로 보고하고 사용자 확인을 받는다

원칙: sources/ 원본은 절대 수정하지 않는다. 산출물은 build/ 에만 쓴다.
```

### 8.3 `/lecture2md:make-notes chN` — 강의 노트 생성

```markdown
build/chN/manifest.json 을 읽어 transcript + frames + slide_timeline 을
근거로 {{paths.build}}/chN/notes.md 를 생성하라.

절차:
1. 컨텍스트 예산: 챕터를 30분 서브챕터로 나눠 순차 처리. 서브챕터 간
   이월은 "생성된 섹션 헤더 목록"만 (본문 이월 금지)
2. 슬라이드 복원: slide_timeline 이 있으면 pdf 원문(ingested)이 정본,
   프레임 OCR 은 보조. 강사가 말로만 보충한 내용은 "🎙 구술 보충" 으로
   구분 표기
3. content_type 분기 (상세: skills references/{code,theory,mixed}.md):
   - code: 코드 화면은 이미지가 아니라 전사된 코드 블록으로 복원,
     실행 결과·데모 동작을 서술
   - theory: 개념·논증 구조를 슬라이드 순서로 상세 서술
   - mixed: 섹션별로 위 둘을 판별 적용
4. 요약 금지 — 상세 서술. 목표 분량은 notes_ratio (notes 글자수 /
   transcript 글자수) 0.5~0.7
5. 각 섹션 헤더에 기계 앵커 <!-- v=1 t=NNNN --> + 독자용 ▶ 링크 (§4.1)
6. 섹션 슬러그는 manifest sections 에 기록·고정 (§4.4)
```

### 8.4 `/lecture2md:fill-materials chN`

fill 자료(빈칸 ipynb, 스켈레톤 코드 — 선언 또는 빈칸 검출)를 영상 근거로
채운다. 원본은 sources/ 에서 읽고 결과는 build/chN/ 에 쓴다 (원본 불변 규율).
ipynb 는 nbformat 으로 셀 단위 수정해 구조 파손을 방지하고, 실행 불가
셀은 `# skip-execute` 태그로 표시한다. fill 자료가 없으면 자동 스킵.
채운 뒤 `l2m.py blanks practice_filled*` 로 잔여 빈칸 0 을, `l2m.py fill-audit chN`
으로 근거 감사 통과를 확인한다.

채울 범위는 `l2m.py blanks` 가 준다: 확정 빈칸 `items[]`(빈 셀·주석만·def
스텁·구문 오류·주석 슬롯·빈 호출)과 의심 셀 `suspects[]`(미정의 이름·미사용
지역변수). 근거는 `l2m.py fill-context chN` 이 셀별 전사 창 + OCR 프레임으로
잘라 준다. 채운 셀에는 **근거 등급 표식**(`[화면]`/`[음성]`/`[자료]`/`NOTE: 영상
미등장`)을, 전사·OCR·자료에 없는 문구에는 `⚠ 문구 추정` 을, 의도적 변경에는
`⚠ 영상과 다름:` 을 남긴다 — fill-audit 과 verify 가 기계 판독하고 merge 가
독자용 `> ⚠️` 로 바꾼다. markdown 헤더 직전의 꼬리 빈 셀은 근거가 없으면
채우지 않고 `no-video` 태그로 비워 둔다 (근거 없는 생성 금지 우선).

**make-notes 보다 먼저 실행된다** — 노트가 코드 블록을 쓸 때 완성된 자료가
이미 있어야 하기 때문. 채운 결과는 build/chN/ 에만 두지 않고 ingest 와 같은
규칙으로 `ingested/notebook-<stem>.md`(코드 자료는 `code-<stem>.md`)로 내보내,
make-notes 가 OCR 이 아닌 **정본 코드**로 복원하고 merge 가 본문에 통합하게
한다. provenance 는 원본(sources/) 기준, 영상 근거 t 는 셀 안 주석.

### 8.5 `/lecture2md:merge chN` — 3원 병합 + 분할 출력

```markdown
build/chN/ 의 notes.md + practice_filled + ingested/*.md 를 병합하여
course.yaml output 정책에 따라 {{paths.docs}} 에 분할 저장하라.

병합 규칙:
1. 기본 골격은 notes.md (강사의 진행 순서 = 타임스탬프 순)
2. ingested 자료 삽입 위치는 manifest 의 slide_timeline / 앵커로 결정:
   - 슬라이드 pdf: 해당 시간 구간 섹션의 슬라이드 정본으로 병합 (중복 제거)
   - 샘플 코드: 강사가 해당 코드를 다루는 시점에 "전체 코드" 서브섹션으로
   - 완성된 실습 자료(role: fill): 링크가 아니라 **본문에 코드 블록으로 통합**
     (완성본 파일 링크는 병기) — 링크만이면 verify 실습완성 FAIL
   - 보조 md: 관련 섹션 말미에 "참고 자료" 블록으로
   - manifest unaligned 목록의 자료는 삽입하지 말고 사용자 확인 요청
3. 충돌 시 우선순위: 영상 실연 화면 > 부속 자료 원문 > 음성 설명
   (자료가 구버전일 수 있음 — 불일치는 주석으로 보고)
4. 모든 통합 블록에 provenance 주석 유지

서식 규칙:
5. 한 문단 = 한 줄, 한 리스트 항목 = 한 줄 (하드 랩 금지 — §10.5)

분할 규칙 (output 정책):
6. 기본 split: chapter = 챕터당 1파일. max_chars_per_file 초과 시에만
   가장 가까운 H2 경계에서 추가 분할. split: section 은 명시된 경우만
7. 파일명은 output.filename 패턴, 각 파일 상단에 prev | index | next 링크
8. docs/index.md 갱신 (전체 목차, toc_depth 적용, 저작권 고지 헤더 §10.4)
```

### 8.6 `/lecture2md:verify chN` — 2단 검증

**1단 — 결정론 검사** (`scripts/verify_checks.py`, exit code 가 게이트):

| 검사 | 내용 |
|---|---|
| 원본불변 | sources/ 파일 해시가 파이프라인 전후 동일 |
| 분할무결성 | prev/next 링크 연결성, index 누락 항목, 깨진 상대 링크, 챕터당 1파일(과분할) |
| 앵커형식 | `<!-- v=N t=N -->` 문법, 시간 단조성, ▶ 링크 URL 유효성 |
| provenance | 통합 블록의 출처 주석 존재 |
| 분량 | notes_ratio 범위, 타임라인 커버리지 버킷 ≥ coverage_bucket_min |
| 시크릿 | docs/·build/ 산출물에 토큰·키 패턴 유출 스캔 |
| 실습완성 | fill 자료(선언 또는 빈칸 검출)의 완성본 존재 · 잔여 빈칸 0 · 구문 오류 0 · docs 본문 통합 (링크만 = 미통합); REVIEW: 근거 표식 없는 셀·표식 없는 추정 문구·`[화면]` 주장 대조(fill-audit)·미정의 이름·맥락 셀의 가시 경고·실행 출력 반영 |
| 하드랩 | 문단 중간 줄바꿈 (한 문단 = 한 줄 계약, §10.5) |

exit code: PASS(0) / REVIEW(1) / FAIL(2).

**2단 — LLM 의미 검사** (1단 통과 후):
- [통합누락] ingested/*.md 각 자료가 docs/ 에 실제 반영됐는지 의미 대조
- [정합성] 영상 내용과 문서 서술의 표본 대조 (불일치 의심 구간 표시)
- REVIEW 항목을 `build/logs/review-chN.md` 에 누적 (Phase 4 일괄 처리)

---

## 9. 배치 실행 (headless)

`scripts/run_batch.sh <ch_from> <ch_to>`:

```bash
for ch in ch2 .. chN:
  for cmd in ingest fill-materials make-notes merge verify:
    state.json 에서 완료 단계 스킵
    claude -p "/lecture2md:$cmd $ch" --permission-mode auto --output-format json \
      > build/logs/$cmd-$ch.json
    결과 json is_error → 실패 (프로세스 exit 0 이어도)
    l2m.py stage-check $ch $cmd 로 산출물 확인 → 없으면 중단, 완료로 기록하지 않음
    verify FAIL(2) → 배치 중단 / REVIEW(1) → 기록 후 계속
```

- 모델 라우팅: course.yaml `models:` 에 따라 커맨드별 `--model` 지정
  (make-notes·merge 상위, ingest·verify 하위)
- ch1 파일럿에서 커맨드별 토큰 사용량을 실측 기록하고, **전체 강좌 예상
  비용을 산출한 뒤** 배치 착수 여부·모델 라우팅을 확정한다

---

## 10. 운영 규율

### 10.1 버전 관리 경계
- git 커밋: course.yaml · CLAUDE.md · docs/
- ignore: build/ 전체
- sources/: LFS 또는 외부 경로 (대용량 원자료를 저장소에 넣지 않음)
- .gitignore 템플릿을 플러그인에 동봉

### 10.2 플러그인 회귀 테스트
- 5~10분 fixture 강의(챕터 1개 + 빈칸 ipynb + pdf)를 tests/ 에 동봉
- **구조 검증은 자동**: 섹션 수, 앵커·provenance 존재, 분할 파일 수,
  링크 무결성 (verify_checks.py 재사용)
- **내용 검증은 수동**: LLM 출력은 비결정적이므로 golden output 과의
  내용 diff 는 사람이 검토 (자동 pass/fail 대상 아님)
- SKILL/커맨드 개정 시 fixture 재실행 → 구조 자동검사 + 내용 diff 검토

### 10.3 프레임 이미지 포함 정책
다이어그램·판서는 이미지 포함(assets/), 코드 화면은 전사 코드 블록으로
대체 (검색성·용량). 시연의 작업 과정·결과 화면(에이전트 진행·검증 출력·
결과 UI·전/후 비교)은 코드·출력을 전사하되 상태 변화마다 이미지도 함께 싣는다.
기준은 content_type 무관 — 정본 `skills/lecture2md/references/frames.md`.

### 10.4 저작권·시크릿
- docs 는 개인 학습용 내부 보관 한정 — index.md 헤더에 재배포 금지 명시
- 실습 환경: 강좌별 uv venv, `.env` 는 sources 밖 관리, verify 시크릿
  스캔(§8.6)으로 유출 차단

### 10.5 산출물 서식 — 하드 랩 금지
- **한 문단 = 한 줄, 한 리스트 항목 = 한 줄.** 문단을 80자·화면 폭 같은
  임의 기준으로 끊지 않는다. 폭은 렌더러가 정한다 — 하드 랩은 diff 를
  오염시키고(한 단어 고쳐도 문단 전체가 다시 흐른다), 한글은 글자 폭이
  일정하지 않아 랩 위치가 제각각이 되며, 재병합에서 줄이 어긋난다.
- 줄바꿈은 문단 경계(빈 줄)·리스트 항목 사이·표 행·코드 블록에서만.
- **지시 문서(SKILL.md·commands/·이 계획서)는 소스 파일이라 하드 랩되어
  있다 — 산출물의 서식 본보기가 아니다.** 초기 산출물이 좁은 폭으로 접혀
  나온 원인이 이 암묵적 모방이었으므로 각 커맨드 문안에 명시한다.
- verify_checks.py `하드랩` 검사가 문단 중간 줄바꿈을 FAIL 로 잡는다 (§8.6).

---

## 11. 실행 계획

### Phase 0 — 플러그인 구축 (0.5~1일, 최초 1회) ✅ 2026-07-09 완료
- [x] 플러그인 골격(.claude-plugin) + 커맨드 6종 + SKILL.md + references 4종
      (code/theory/mixed/ingest-formats)
- [x] scripts: preprocess.sh(fetch/transcribe/chapters/split/capture/ocr) +
      align_slides.py + verify_checks.py + run_batch.sh + alt/ 폴백
- [x] templates(course.yaml/CLAUDE.md/.gitignore) + tests/ fixture
- [x] 도구 설치: ffmpeg(brew), yt-dlp·mlx-whisper(uvx), pymupdf·rapidfuzz·
      nbformat·scenedetect(uv 인라인). crv 는 스텁(L2M_CRV_CMD) + alt 폴백

### Phase 1 — 강좌 온보딩 (강좌당 10~40분 + 전처리 대기)
- [ ] /lecture2md:init-course → sources/ 에 보유 자료 배치 → materials 확정
- [ ] `preprocess.sh all` 터미널 실행 (장시간 — 세션 밖) → 챕터 경계 확인

### Phase 2 — ch1 파일럿 (강좌당 반나절~1일)
```bash
> /lecture2md:ingest ch1
> /lecture2md:fill-materials ch1     # role: fill 자료 없으면 자동 스킵
> /lecture2md:make-notes ch1
> /lecture2md:merge ch1
> /lecture2md:verify ch1
```
- [ ] docs/ 분할 결과·통합 품질·슬라이드 정렬 정확도 확인
- [ ] 토큰 실측 → 전체 강좌 비용 추정 → 모델 라우팅 확정
- [ ] course.yaml(강좌 특화) / SKILL.md(범용 개선) 보정

### Phase 3 — 배치 처리 (ch2~chN)
- [ ] `run_batch.sh ch2 chN` — FAIL 중단, REVIEW 누적

### Phase 4 — 최종화
- [ ] 누적 REVIEW 항목 일괄 수동 확인
- [ ] index.md / markmap 마무리, 저작권 고지 확인

---

## 12. 리스크와 대응

| 리스크 | 대응 |
|---|---|
| 슬라이드↔타임라인 정렬 오류 | align_slides 단조성 제약 + 임계치 + unaligned 보고·사용자 확인 (§4.3) |
| 부속 자료-챕터 매핑 오류 | map 3방식(by_toc/by_filename/manual) + 미배정 자료 보고·확인 |
| 자료가 영상과 버전 불일치 | merge 우선순위(화면>자료>음성) + 불일치 주석 보고 |
| 챕터 자동 분할 실패 | 3단계 폴백 + LLM 분할은 사용자 확정 필수 (§7.2) |
| 영상 다운로드 실패 (연령제한·멤버십) | yt-dlp 쿠키 인증 안내, fetch 실패 원인 구분 보고 (§7.3) |
| 장시간 전처리의 세션 블로킹 | 전처리는 세션 밖 preprocess.sh, 멱등 재개 (§7) |
| 대형 챕터 컨텍스트 초과 | 30분 서브챕터 순차 처리, 헤더 목록만 이월 (§8.3) |
| 배치 비용 폭주 | ch1 파일럿 토큰 실측 → 전체 비용 추정 후 착수 (§9) |
| pdf 다이어그램 품질 저하 | 이미지 크롭 → assets 저장, 텍스트 강제 변환 금지 |
| 대형 챕터의 파일 비대화 | max_chars_per_file 초과 시 H2 경계 자동 분할 |
| 원자료 오염 | sources 읽기 전용 규율 + verify 해시 검사 |
| 통합 과정의 자료 누락 | verify [통합누락] 의미 대조 |
| ipynb 구조 파손 | nbformat 셀 단위 수정 (§8.4) |
| 요약으로의 퇴화·구간 누락 | notes_ratio 하한 + 커버리지 버킷 검사 |
| crv 신생 도구 불안정 | alt/ 폴백 (scenedetect + phash) 상시 유지 |
| 커맨드 이름 충돌 | 네임스페이스 호출 /lecture2md:* 기본 표기 (§3) |

---

## 13. 확정된 결정 사항 (요약)

| 항목 | 결정 |
|---|---|
| 플레이리스트/다중 영상 | 스키마는 `videos:` 목록으로 지금 확정 (앵커 `v=N` 포함), 구현은 단일 영상 우선 |
| 모델 라우팅 | make-notes·merge 상위 / ingest·verify 하위, ch1 실측 후 조정 |
| 앵커 | `<!-- v=N t=N -->` (정수 초) + 독자용 ▶ 타임스탬프 링크 병기 |
| 슬러그 | manifest 고정·재사용, 한글 허용 + NFC 정규화 |
| 검증 | 결정론 검사(스크립트, exit code) → LLM 의미 검사 2단 구조 |
| 회귀 테스트 | 구조 자동 검증 + 내용 수동 diff 로 기대치 분리 |
| 플러그인 위치 | 이 저장소가 플러그인 본체, `${CLAUDE_PLUGIN_ROOT}` 참조, 로컬 설치 |
