---
description: 강좌 워크스페이스 초기화 — 골격 생성, 영상 메타 조회, materials 초안 제안
argument-hint: "<YouTube URL> [워크스페이스 경로]"
---

# /lecture2md:init-course $ARGUMENTS

강좌 하나를 처리할 **워크스페이스를 인스턴스화**한다. 인자: 영상 URL (필수),
워크스페이스 경로 (생략 시 사용자에게 확인 — 플러그인 저장소 밖이어야 한다).

## 절차

1. **골격 생성** — 워크스페이스 디렉토리에:
   - `${CLAUDE_PLUGIN_ROOT}/templates/course.yaml` → `course.yaml` 복사
   - `${CLAUDE_PLUGIN_ROOT}/templates/CLAUDE.md` → `CLAUDE.md` 복사
   - `${CLAUDE_PLUGIN_ROOT}/templates/gitignore` → `.gitignore` 복사
   - `${CLAUDE_PLUGIN_ROOT}/templates/settings.json` → `.claude/settings.json` 복사
     — 파이프라인의 uv run/uvx 호출이 승인 게이트에 막히지 않게 하는
     허용 규칙이다. **어떤 규칙이 추가되는지 사용자에게 보여주고 동의를
     받은 뒤 복사하라** (권한 확장이므로 무단 적용 금지)
   - 디렉토리: `sources/{slides,notebooks,samples,notes,env}` `build/` `docs/assets/`

2. **영상 메타데이터 조회** — `yt-dlp -J --no-playlist <URL>` (미설치면 `uvx yt-dlp`)
   결과에서 다음을 추출해 course.yaml 초안에 기입:
   - `title` → course.yaml `title`
   - `duration` (초) — 사용자에게 시·분으로 보고
   - `chapters` 유무 — 있으면 **개수와 각 구간 길이**를 보고 (챕터 자동 결정
     1순위 §7.2). 콘텐츠 영상의 챕터 마크는 30초~몇 분짜리가 섞여 있는데,
     그대로 두면 문장 몇 줄짜리 문서가 생긴다 — 4번의 `chapter_min_sec` 제안 근거다.
   - 자막(`subtitles`, 자동자막 제외) 유무·언어 보고 — 있으면 전사 생략 가능
   - `videos:` 목록의 `url` 기입

3. **자료 배치 안내 후 스캔** — 사용자에게 보유 자료(pdf 슬라이드, ipynb,
   샘플 코드, 보조 md, 데이터)를 `sources/` 하위에 배치하라고 안내한다.
   **부속 자료가 없는 영상**(기술 해설·분석·발표·리뷰·인터뷰)이면 여기서 멈추고
   `materials: []` 로 두라 — 있지도 않은 자료를 찾아 헤매지 말 것. 이 경우
   `content_type: talk` 이 맞고, ingest·fill-materials 단계는 배치가 건너뛴다.
   배치 완료를 확인받은 뒤 `sources/` 를 스캔해 **materials 초안**을 제안:
   - 파일 확장자로 `kind` 추정 (pdf/notebook/code/md/dataset)
   - `role` 제안: 슬라이드·문서 → `reference`, 데이터 → `asset`.
     **ipynb·코드는 눈으로 판단하지 말고 검출기로 정한다**:
     ```bash
     uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" blanks sources/notebooks/*.ipynb
     ```
     `blanks > 0` 이면 `fill`, 0 이면 `reference`. 강사가 영상에서 채워 넣는
     노트북은 TODO 표식 없이 `def f():` 시그니처만·주석 한 줄만·빈 셀로 비어
     있어 훑어봐서는 완성본처럼 보인다. 검출 결과(파일별 빈칸 수·셀 번호)를
     사용자에게 보여 주고, 의도된 빈 셀이라 하면 그 항목에 `blanks: ignore`.
     (선언이 틀려도 파이프라인은 검출 결과를 우선하지만, 선언과 실측이 다르면
     매 커맨드마다 notice 가 뜬다 — 처음부터 맞게 적는 것이 낫다.)
   - `map` 제안: 파일명에 ch 번호가 있으면 `by_filename`, 슬라이드 pdf 는
     `by_toc`, 그 외 `manual` (+ `chapter_map` 골격)
   - 제안을 사용자에게 보여주고 확정 후 course.yaml `materials:` 에 기입

4. **출력 정책 초기값 제안** — 영상 길이·챕터 수 기반:
   - **`split: chapter` (챕터당 1파일)가 기본이며 대부분 그대로 둔다.** 긴
     챕터도 `max_chars_per_file` 초과분만 자동 분할되므로 미리 쪼갤 이유가 없다.
   - `split: section` 은 사용자가 섹션 단위 파일을 명시적으로 원할 때만 제안한다.
   - **`chapter_min_sec` 제안** (2번에서 본 챕터 길이 기준): 챕터 마크가 문서
     하나로 서기에 너무 짧으면 이웃에 흡수시킨다. 기준은 "이 구간만으로 문서
     하나가 되는가" 다 — 30분 이상 영상이면 600(10분), 20~30분이면 300(5분),
     20분 미만이면 영상 전체를 한 문서로(= 가장 긴 구간보다 큰 값). 흡수된
     경계는 사라지지 않고 manifest `chapter_marks` 로 남아 문서 안 H2 골격이
     되므로, 주제 구분을 잃는 것이 아니다. 강의처럼 챕터가 이미 수십 분이면 0.
     합쳐진 챕터의 제목은 원래 마크 중 가장 긴 것(오프닝·인트로·마무리 제외)이라
     문서 전체를 대표하지 못할 수 있다 — 전처리 후 `build/chapters.json` 제목을 보고,
     바꿀 것이 있으면 사용자에게 `chapters:` 를 t_start 없이 `[{title: …}, …]` 로
     적어 제목만 고정하도록 안내한다 (제안 파일 수정은 chapters 단계가 다시 돌면 되돌아간다).
   - **문서 문체 `style.register`** 는 템플릿 기본값 `polite`(합니다체)로 둔다. 사용자가
     한다체 문서를 원한다고 할 때만 `plain` 으로 바꾼다 (따로 묻지 않는다).
   - `content_type` 을 사용자에게 질문:
     - `code` — 코드 작성·실행 데모 중심 (노트북·샘플 코드 있음)
     - `theory` — 슬라이드 기반 개념 강의 (pdf 있음)
     - `mixed` — 위 둘이 섞인 강의
     - `talk` — **부속 자료 없이 화자의 진행만으로 굴러가는 기술 콘텐츠**
       (해설·분석·발표·리뷰·인터뷰). 3번에서 `materials: []` 면 이것이다.

5. **검증 및 전처리 안내** — 다음을 실행해 결과를 보여준다:
   ```bash
   uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" -C <워크스페이스> validate
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/check_tools.sh"
   ```
   그리고 전처리는 **세션 안에서 동기 실행하지 말고** 터미널 실행을 안내:
   ```bash
   cd <워크스페이스> && bash "${CLAUDE_PLUGIN_ROOT}/scripts/preprocess.sh" all
   ```
   (다운로드·전사에 수십 분~수 시간 소요. 챕터 자동 결정이 실패하면 exit 3
   과 함께 `build/chapters.proposed.json` 검토 → `preprocess.sh chapters --confirm`
   안내가 출력됨)

## 규율

- sources/ 는 이후 파이프라인이 절대 수정하지 않는 읽기 전용 입력이다.
- 경로를 하드코딩하지 말 것 — 모든 경로는 course.yaml `paths:` 가 정본.
- 연령 제한·멤버십 영상은 fetch 실패 시 쿠키 인증 안내가 나온다는 점을
  사용자에게 미리 알려라 (§7.3).
