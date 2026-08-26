# Changelog

course.yaml `schema_version` 을 올릴 때는 반드시 여기에 마이그레이션 절차를
기록한다 (§3).

## Unreleased

- **빈칸 실습 자료 완성본이 문서 본문이 되도록 경로 연결**: 지금까지는 채우기만
  하고 끝났다 — `fill-materials` 가 `make-notes` **뒤에** 있어 노트가 코드 블록을
  쓸 때 완성본이 존재하지 않았고, `role: fill` 자료는 ingest 대상도 아니어서
  정규화 md 가 없었으며, merge 는 완성본을 **링크로만** 걸었다. 결과적으로 문서의
  코드는 프레임 OCR 로 복원한 것이고 완성 자료는 쓰이지 않았다.
  - 파이프라인 순서: `ingest → fill-materials → make-notes → merge → verify`
    (`run_batch.sh`, README·CLAUDE.md·계획서 흐름도 전부 갱신)
  - `fill-materials` 가 채운 결과를 `ingested/notebook-<stem>.md` 로도 내보낸다 —
    하류는 reference/fill 경로를 구분하지 않고 정본으로 소비
  - `references/code.md` 코드 복원 근거 우선순위: ingested 정본(완성본 포함) ①,
    프레임 OCR ②. make-notes 2번 단계도 "정본 자료 복원(슬라이드·실습 코드)"로 확장
  - `merge` 는 완성 실습을 **코드 블록으로 본문 통합** + 파일 링크 병기
  - verify: `실습완성` 검사 신설 — role=fill 인데 practice_filled 없음 / 정규화
    md 없음 / docs 본문 미통합(링크만)을 각각 FAIL. 회귀 테스트 3건 추가

- **출력 기본값을 챕터당 1파일로**: `output.split` 기본값 `section` → `chapter`
  (`l2m.py`, `templates/course.yaml`). 섹션마다 파일을 쪼개면 한 챕터를 읽는 데
  링크를 계속 오가야 하고 검색·앵커 참조가 흩어진다. 파일을 나누는 유일한
  기준은 크기(`max_chars_per_file`, 기본 60,000자)이며, `split: section` 은
  사용자가 명시할 때만 쓴다. init-course 의 권고 문안도 뒤집음.
  verify: `split=chapter` 인데 크기 이유 없이 다중 파일이면 FAIL (과분할 검출)
- **하드 랩 금지 계약 신설**: 산출물 markdown 은 **한 문단 = 한 줄,
  한 리스트 항목 = 한 줄**. 문단을 80자·화면 폭 같은 임의 기준으로 끊지 않는다
  — 폭은 렌더러가 정하며, 하드 랩은 diff 를 오염시키고 한글은 랩 위치가
  제각각이 된다. SKILL.md §마크다운 서식 + make-notes·merge·CLAUDE.md 템플릿에
  명시. **지시 문서 자신의 하드 랩이 산출물 본보기가 아님을 못박음** — 이것이
  기존 문서가 좁은 폭으로 접혀 나온 원인이었다.
  verify: `하드랩` 검사 신설 (문단 중간 줄바꿈 = FAIL). 구조 테스트 2건 추가
  (기존 워크스페이스는 `split: chapter` 로 바꾸면 재병합이 필요하다)

## 0.1.5 — 2026-07-13

- **원격 설치 지원**: `.claude-plugin/marketplace.json` 신설 —
  `claude plugin marketplace add posimind/lecture2md` 후
  `claude plugin install lecture2md@lecture2md`. plugin.json 버전을
  CHANGELOG 와 정합화(0.1.0→0.1.5). README 설치 절차 교정 —
  `~/.claude/skills/` 심볼릭 링크는 `@skills-dir` 플러그인 자동 로드
  메커니즘으로 유효함을 확인·명시
- **frames[].kind 결정론 분류**: 기록만 되고 소비처가 없던 kind 를
  build_manifest 가 실제로 채운다 — `slide`(pdf 정렬됨) / `code`(OCR 코드
  토큰 휴리스틱, `l2m.classify_frame_kind`) / `unknown`(열람 후보).
  make-notes·add-frames 의 프레임 1차 선별이 OCR 전수 열람에서 kind 필터로
  바뀜 — 열람 토큰 절감 + 재현성 (결정론 우선 원칙). 구조 테스트 추가
- **토큰·비용 실측 자동화 (§9)**: `cost_report.py` 신설 — run_batch 가
  `--output-format json` 으로 커맨드별 usage·비용을 `build/logs/costs.jsonl`
  에 기록하고, `cost_report.py report` 가 챕터×커맨드 비용 표 + 미실측 챕터
  외삽 추정(챕터 길이 비례)을 출력. 응답 텍스트는 종전대로
  `<cmd>-<ch>.log` 에 유지. 대화형 파일럿은 `/cost` 로 확인 (README 안내)

## 0.1.4 — 2026-07-12

- `/lecture2md:add-frames chN` 신설 — 완성된 docs 에 프레임 이미지를 **재생성
  없이 증분 삽입** (앵커 t ↔ frames[].t 동일 타임라인 활용). notes.md 미러링
  단계 포함 (merge 재실행 시 이미지 유실 방지)
- run_batch.sh: claude 호출 실패(일시적 API 오류) 시 1회 재시도 후 실패 지점을
  명시하고 중단 — 조용한 배치 중단으로 챕터가 미처리되는 문제 방지 (실전 발견:
  ch5 make-notes 가 Connection closed 로 무보고 중단)

## 0.1.3 — 2026-07-11

- **프레임 이미지 활용 절차 신설** (실전 발견: 슬라이드 pdf 가 없는 강좌에서
  캡처 프레임 192장이 통째로 무시됨 — 설계 §10.3 은 있었으나 실행 절차 부재):
  - make-notes 4번 단계: OCR 1차 선별 → 후보만 Read 확인 →
    `assets/frames/chN/t<초>.jpg` 복사 + 링크 + `<!-- src: frame v=N t=N -->`.
    `output.frame_images` (none|diagrams|all) 정책 반영
  - verify 에 프레임활용 검사 추가 (프레임 존재 + 문서 이미지 0개 → REVIEW)
  - SKILL/references: 시각 구조를 버리는 것도 요약 퇴화로 명문화

## 0.1.2 — 2026-07-11

- **whisper 반복 루프 대응** (실전 발견: 침묵·음악 구간에서 같은 문구가 수
  시간 반복 → 그 위에서 make-notes 가 근거 없는 노트를 생성):
  - transcribe: `--condition-on-previous-text False` 로 루프 전파 차단
  - `transcript_qa.py` 신설 — 밀도/고유율/최빈줄 점유율 기반 결정론 품질
    게이트 (10분 윈도우). transcribe 단계와 make-notes 진입에서 게이트,
    verify 에 전사품질 검사(FAIL) 추가. 임계치는 `verify.transcript_*`
  - make-notes/SKILL: 근거 없는 생성 금지 규칙 명문화 (notes_ratio 보다 우선)
  - `l2m.py state clear` 추가 (오염 챕터 재처리용)

## 0.1.1 — 2026-07-10

- run_batch.sh: ch1 파일럿 판정 근거를 state 기록 대신 `verify-ch1.json`
  산출물로 변경 (세션 실행 파일럿 인정), `--yes` 플래그 추가
- headless 승인 게이트 대응: `--allowedTools "Bash(uv run *)" "Bash(uvx *)"`
  전달 + `templates/settings.json` (init-course 가 사용자 동의 후 복사)

## 0.1.0 — 2026-07-09

- 최초 구축 (Phase 0). course.yaml **schema_version: 1**, manifest **schema: 1**.
- 커맨드 6종: init-course / ingest / make-notes / fill-materials / merge / verify
- 전처리 파이프라인: fetch → transcribe → chapters → split → capture → ocr
  → align → manifest (state.json 멱등)
- 캡처: crv 통합 지점(capture_crv.sh, `L2M_CRV_CMD` 템플릿) + alt 폴백
  (scenedetect + phash) 상시 유지
- 검증: verify_checks.py 결정론 검사 6종 (PASS/REVIEW/FAIL exit code)
