# Changelog

course.yaml `schema_version` 을 올릴 때는 반드시 여기에 마이그레이션 절차를
기록한다 (§3).

## Unreleased

- **talk 의 notes_ratio 상한을 0.75 → 2.0 으로** (오너 결정): 화면 원문을 뺀 뒤에도 talk
  문서 4개가 모두 0.75 를 넘었다(mattpocock-skills ch1 1.58·ch2 1.85, pstack 1.295, atria
  1.40). 남은 초과분은 화면을 산문으로 옮긴 서술·인라인 인용 — 화면 정보 삭감 금지
  규칙대로 쓴 결과이고 기계로 가를 수 없다. 이 장르는 화면이 곧 자료라 노트가 전사보다
  긴 것이 정상이므로 상한은 같은 내용을 두 번 쓴 서술 중복만 잡도록 2.0 으로 둔다. 하한
  0.4 와 강의(code/theory/mixed) 0.5~0.7 은 그대로다.
  - 기본값(`l2m.py`)·템플릿·make-notes·SKILL.md·talk.md·README 의 상한 표기를 맞췄다.
    verify 문구는 설정값을 그대로 찍는다(`기준 0.4~2.0`).
  - **course.yaml 에 `verify.notes_ratio: [0.4, 0.75]` 를 직접 적은 워크스페이스는 그 값이
    우선한다** — atria 가 그렇다(템플릿이 이 줄을 주석으로 돌리기 전에 만든 워크스페이스).
    줄을 지워야 새 기본값이 적용된다. 기본값을 따르는 워크스페이스는 아무것도 하지 않아도 된다.
  - 실측(복사본, 이 PR 의 측정): mattpocock-skills ch1·ch2, pstack ch1 은 verify 1단 PASS
    (exit 0, REVIEW 없음). atria ch1 은 명시값 때문에 `분량` REVIEW 가 남고, 그 줄을 지우면
    PASS(exit 0).
  - 회귀 테스트: [28] 이 talk 기본값 `[0.4, 2.0]` 을, [41] 이 강의 기본값 `[0.5, 0.7]` 불변과
    course.yaml 명시값 우선을 고정한다.

- **talk 의 notes_ratio 에서 화면 원문을 뺀다** (mattpocock-skills 실사용): 화면 정보 삭감
  금지 규칙대로 GitHub SKILL.md 영문 인용·라벨 표·폴더 목록·터미널 화면을 노트에 옮기자
  talk 상한 0.75 를 구조적으로 넘었다(ch1 2.12·ch2 2.71, pstack 1.33). notes_ratio 는 전사
  대비 분량인데 이 글자들은 전사에서 오지 않았다.
  - **provenance 만으로는 구분되지 않는다**: `[//]: # (src: frame v=1 t=…)` 는 원문 인용
    목록·표 뒤에도, 음성·화면을 LLM 이 정리한 핵심 사실 표(talk.md 예시) 뒤에도, 🎙 화자
    해석·산문 문단 뒤에도 붙는다. 출처 형식에 "원문" 표지를 새로 두는 길은 기존 노트에
    소급되지 않고 표지만 달면 빠지는 구멍이 된다. 그래서 출처가 가리키는 **프레임의 OCR
    과 줄 단위로 대조**한다: 목록·표·인용 줄의 단어(글자 수 가중) 80% 이상이 그 프레임
    OCR 에 있으면 화면 원문. 실측 3개 문서에서 원문 인용 줄 0.91~1.00, 정리 표 행
    0.55~0.72, 🎙 블록 0.17~0.30 이라 경계가 넓다. 코드 블록은 talk 에서 통째로 뺀다
    (노트북·샘플 코드가 없는 장르라 터미널·파일 화면의 전사다).
  - **보수안(코드 블록 + 인용 블록)을 택하지 않은 이유**: talk 노트의 인용 블록은 대부분
    🎙 화자 해석·`> 표기:` 각주다 — 보수안이 빼는 글자 중 이 둘이 mattpocock ch1 2,047/2,199자,
    ch2 1,656/2,276자, pstack 1,360/1,744자, atria 3,583/3,755자다. 전사에서 온 음성 내용을
    분량에서 지우는 셈이고, 정작 화면 원문은 목록·표에 있어 남는다(ch2 2.71 → 2.24).
  - **강의(code/theory/mixed)는 측정을 바꾸지 않는다**: 범위 0.5~0.7 은 노트북 코드를 센
    채로 실측해 정한 값이다. 코드 블록만 빼도 langchain ch3 0.61 → 0.42 처럼 하한 밑으로
    내려간다. 강의 10챕터(langchain·langgraph)의 비율은 이 변경 전후 같다.
  - **보정 전/후** (`l2m.py notes-ratio`, 화면 원문 제외 글자수): mattpocock-skills ch1
    2.12 → 1.58 (3,364자), ch2 2.71 → 1.85 (4,200자), pstack ch1 1.33 → 1.30 (384자 —
    코드 블록뿐, 목록·표에 프레임 출처가 없다), atria ch1 1.40 → 1.40 (0자). 뺀 줄을 모두
    눈으로 확인했다 — SKILL.md·이슈·라벨 표·폴더 목록·터미널·화면 속 책 페이지이고, 핵심
    사실 표의 음성 근거 행·🎙 블록은 남았다.
  - 보정 후에도 talk 문서 4개가 모두 당시 상한(0.75)을 넘었다. 남은 초과분은 출처 없는
    산문이다 — mattpocock ch2 는 출처 표지 없는 산문 문단만 전사의 1.06배이고, 여기에
    화면을 산문으로 옮긴 서술·인라인 인용이 섞여 있다. 상한은 위 항목에서 2.0 으로
    올렸다. make-notes 가 분량을 맞추려 산문·화면 정보를 깎지 않는 규칙(한 번 재고 한 번
    재구성 후 멈춤)은 그대로다.
  - make-notes·talk.md: 화면 원문을 옮긴 블록 뒤에는 **그 화면의 프레임 출처**를 단다 —
    출처가 없거나 다른 프레임을 가리키면 원문도 분량으로 센다. `notes-ratio` 출력에
    `screen_chars`, verify `분량` INFO 에 "화면 원문 N자 제외" 가 붙는다.
  - 회귀 테스트 [41]: 같은 프레임 출처를 단 원문 인용·정리 표·🎙 해석, 코드 블록, OCR 이
    다른 프레임을 가리킨 인용이 섞인 talk 노트 — 원문 인용과 코드만 빠지고, 같은 노트를
    강의로 재면 측정이 그대로다.

- **흡수된 챕터의 제목이 첫 마크("오프닝")로 남던 버그** (mattpocock-skills 실사용):
  22분 영상의 YouTube 챕터 13개를 `chapter_min_sec: 300` 으로 2개로 흡수하자 0~755초
  문서(마크 7개)의 제목이 첫 마크 "오프닝" 이 됐고 `doc_slug`·파일명·H1 이
  `ch1-01-오프닝.md` 가 될 상황이었다. `merge_short_chapters` 가 쌍별 병합마다 **누적
  조각**의 길이로 제목을 골라, 흡수를 거듭한 첫 조각이 늘 이겼다. 영상 제목으로 바꾸는
  규칙은 챕터가 1개일 때만 동작한다.
  - **제목 규칙**: 합쳐진 챕터의 제목은 흡수에 참여한 **원래 조각 각각의 길이**로 고른다
    — 가장 긴 조각의 제목. 오프닝·인트로·도입·마무리·엔딩·정리·Intro·Outro·Recap 같은
    일반 제목(번호·문장부호·이모지를 걷어낸 뒤 통째로 같을 때만)은 후보에서 빼고, 다
    빠지면 전체 중 가장 긴 것. 길이가 같으면 앞 조각. 흡수되지 않은 챕터는 그대로다.
    재현 사례의 ch1 은 "특징 1: 일 시작 전에 질문 폭격"(285~486초, 201초)이 된다 —
    "오프닝" 보다 낫지만 마크 이름 중에서 고르는 이상 문서 전체를 대표하지는 못한다.
    그래서 아래 고정 방법을 함께 둔다.
  - **제목만 영구 고정**: course.yaml `chapters:` 를 **t_start 없이** `[{title: …}, {title: ~}]`
    로 적으면 경계·마크는 자동 결과(YouTube 챕터·확정 제안·흡수) 그대로 두고 확정된 챕터
    순서대로 제목만 덮어쓴다(`~` = 자동 제목, `chapters.json` source 에 `+titles`). 수동
    경계 지정(`t_start` 포함, 최우선)은 마크를 잃고(H2 골격이 사라진다), 제안 파일을 고쳐
    `--confirm` 하는 우회는 `--force`·전사 변경으로 chapters 단계가 다시 돌면 되돌아간다 —
    course.yaml 은 매번 다시 적용된다. 경계가 바뀌어 개수가 안 맞으면 자동 결과 목록을
    보여 주고 멈춘다(엉뚱한 챕터에 제목을 붙이지 않게). `t_start` 를 일부만 쓰면
    `validate` 가 거부한다.
  - **파일명·H1 이 같은 제목에서 나오게**: manifest 에 `title`(챕터 제목)을 추가했다
    (schema 1 그대로, 키 추가). `doc_slug` 가 있는 챕터는 make-notes 가 H1 을 이 값
    그대로 쓰고, merge 는 notes 의 H1 이 다르면 맞춘다. verify 1단 `제목`(REVIEW): 파일명이
    `{ch}-01-{doc_slug}` 가 아니거나 H1 슬러그가 `doc_slug` 와 다르면 — 챕터 제목을 다시
    정하고 merge 를 다시 돌리지 않은 경우를 잡는다. `doc_slug` 가 없는 챕터(단일 마크 —
    강의)는 검사하지 않는다. 실측: mattpocock-skills ch1·ch2, pstack 은 통과. `doc_slug`
    도입 전에 merge 한 atria 는 manifest 를 다시 만들면 REVIEW 다(파일명은 첫 섹션 슬러그,
    H1 은 make-notes 가 지은 제목) — 제목을 고정하고 merge 를 다시 돌리면 맞춰진다.
  - 회귀 테스트 [40]: 재현 사례의 챕터 13개 그대로 흡수 → 제목, 일반 제목 판정·대체 순서,
    제목 고정(경계·마크 유지, manifest title·doc_slug 갱신), verify `제목`, 개수 불일치·
    t_start 혼용 거부.

- **문서 문체 기본값을 존댓말(합니다체)로** (오너 결정): 문체 규칙이 없어 make-notes·
  merge 가 한다체로 썼다. course.yaml `style.register: polite | plain` 을 추가했고 기본은
  `polite` 다 — **키가 없는 기존 워크스페이스도 다음 make-notes·merge 부터 합니다체로
  쓴다.** 한다체를 유지하려면 `style: {register: plain}`. schema_version 은 그대로다
  (선택 키 추가, 마이그레이션 불필요).
  - 규칙의 정본은 `skills/lecture2md/references/style.md` 하나다. 바꾸는 것은 문서가 하는
    말(본문·🎙 블록·`> ⚠️` 안내·문장 캡션)이고 따옴표 인용·원문 인용 블록·코드·헤더·
    표/목록의 명사형 조각·기계 표식은 그대로다. 어미만 바꾸고 확정·전언·추측 구분은
    유지한다(`출시한다/밝혔다/보인다` → `출시합니다/밝혔습니다/보입니다`). 해요체는 섞지 않는다.
  - make-notes·merge·add-frames·ingest(직접 쓰는 설명만)·verify 가 이 문서를 참조한다.
    merge 는 notes·ingested 에서 가져온 서술이 다른 문체면 병합하면서 맞춘다.
    init-course 는 템플릿 기본값(polite)을 두고 따로 묻지 않는다. SKILL.md 의 하드 랩
    예문도 합니다체로 바꿨다 — 산출물 예문은 모델이 따라 쓴다.
  - verify 1단 `문체`(REVIEW): 코드 블록·인용·헤더·표·인용 블록·발언자 줄 밖 문장 어미를
    세어 `style.register` 와 다른 어미가 3문장·5% 이상이면 REVIEW. 실측 17개 문서
    (손으로 합니다체로 바꾼 pstack 2개 + 한다체 강의·talk 15개, 분류 문장 2,541개)에서
    다른 문체 오분류 0건 — 처음 휴리스틱은 "아니다" 를 합니다체로 세는 오분류 3건이
    있어 `-니다` 는 앞 글자 ㅂ 받침(합·습·입)일 때만 합니다체로 본다. 2단 `[문체]` 는
    해요체 혼용, 인용 블록 안 서술(🎙·⚠️), 어미 변환 중 뭉개진 확정·추측 구분을 본다.
  - `notes_ratio` 범위는 그대로 둔다: 합니다체 어미는 문장당 1~2자 길지만 실측 문서 4개에서
    본문 글자수의 1~1.5% 다.
  - fixture 문서는 한다체라 fixture course.yaml 에 `register: plain` 을 선언했다.
    회귀 테스트 [2]: 기본값·잘못된 값 검증, polite 인데 한다체 문서 → REVIEW, 어미 분류
    단위 검사(인용·코드·표·인용 블록 제외, 아니다/아닙니다), 커맨드의 style.md 참조.

- **시연의 작업 과정·결과 화면을 이미지로 싣는다** (pstack 실사용에서 오너 지적):
  도구 시연이 본론인 24분 영상에서 make-notes 가 열람 후보(`unknown`) 58장 중 4장만
  실었다. 규칙("코드·터미널은 텍스트로, 다이어그램·정리 슬라이드만 이미지로")은
  지켰지만, 플레이북 단계가 할 일 목록에 복사돼 지워지는 화면·재현 → 재확인 PASS
  화면·완성된 앱 화면이 텍스트로만 남아 과정이 보이지 않았다(손으로 6장을 보탰다).
  - **기준을 한 곳에**: `skills/lecture2md/references/frames.md` 를 선별 기준의 정본으로
    두고 make-notes 4번·add-frames 가 이 문서를 읽는다. 전에는 make-notes·add-frames·
    SKILL.md·code/theory/talk.md 가 기준을 저마다 다시 적어 이미 어긋나 있었다
    (불릿 슬라이드 제외는 add-frames 에만 있었다). 회귀 테스트 [29]가 정의 위치를 검사한다.
  - **채택 기준 B — 시연의 작업 과정·결과 화면**: 에이전트 진행 상황, 검증·테스트
    출력(분기점만), 결과 UI(작업 결과로 띄운 PR 목록·대시보드 포함), 전/후 비교.
    코드·출력은 계속 텍스트로 전사하고 이미지는 **함께** 싣는다. 같은 상태가 이어지면
    의미 있는 상태 변화마다 1장. 기존 기준은 A(산문으로 전달이 손실되는 시각 구조)로
    남기고, 손그림·애니메이션이라도 라벨 붙은 구성 요소의 관계를 그렸으면 다이어그램으로
    본다(그림체가 아니라 구조로).
  - **후보 좁히기가 시연 화면을 열기 전에 버리고 있었다**: OCR 로 "짧은 라벨·구조어·
    표 형태" 만 보고 추리면 글자가 많은 시연 화면이 빠진다 — 시연 신호(프롬프트·도구
    호출·할 일 체크·PASS/FAIL·localhost·diff·PR 목록)를 함께 본다. 시연 구간의
    `kind: code` 프레임도 B 후보다: 에이전트 화면은 `Update(app.js)` 같은 도구 호출
    줄과 diff 때문에 code 로 분류된다(실측: pstack t795, matt-pocock t840).
  - **content_type 무관**: 기준은 프레임이 무엇을 보여 주는가로 정한다. 유형별로
    달라야 할 근거(예산·frame_triage 기본값)는 찾지 못했다. B 의 검증 출력을 "분기점만"
    으로 묶어 노트북 강의에서 셀 출력마다 이미지가 붙지 않게 했다.
  - **frame_triage 점검(코드 수정 없음)**: 6개 워크스페이스 14챕터에서 현재 코드로
    footage 가 되는 프레임 135장(pstack 20·atria 84·matt-pocock 6·강의 5 — 강의
    manifest 는 트리아지 전에 만들어져 재생성 시)을 모두 눈으로 확인했다. 말하는 사람·
    b롤·주행 영상·장 제목 슬라이드뿐이고 시연 화면은 없었다. 회귀 테스트 [29]에
    pstack 시연 화면을 본뜬 OCR(상시 표시로 걸러지는 터미널 크롬, 화자가 소리 내어
    읽는 에이전트 메시지 포함)로 이 성질을 고정했다.
  - **verify**: 2단에 `[시각자료]` — 시연을 서술하는 섹션 중 이미지가 없는 섹션과
    후보 프레임 t 를 적는다(프레임은 열지 않는다). 결정론 밀도 검사는 넣지 않았다:
    14챕터 실측에서 pstack(10분당 1.6장)이 강의 챕터 대부분(10분당 0.1~0.6장)보다
    밀도가 높고, 이미지/후보 비율 0.1 미만은 14챕터 중 12개를 잡는다. 시연 위주인지는
    기계로 가를 수 없다.
  - **pstack 복사본 시험** (선별 단계만, opus, $1.76): 11장 채택. 손으로 보탠 6장 중
    시연 화면 4장(t650·t748·t1190·t1216) 일치, 같은 시연의 다른 상태 4장(t676 3단계
    PASS·t741 수정 diff·t795 리팩터링 PASS·t985 FAIL 재현) 추가, 원래 4장 중
    t525·t788·t1291 유지. t754(발표 영상의 PR 목록)는 열지 않았고 t1381(자동화 손그림)은
    애니메이션 도중 프레임이라 버렸으며, t314(불릿 슬라이드)는 기준대로 뺐다.

- **산출 문서가 하나면 index.md 를 만들지 않는다** (오너 결정, pstack): 24분 콘텐츠
  영상은 문서가 한 개라 index.md 는 링크 하나짜리 페이지였고, 독자는 그것을 한 번
  더 거쳐야 했다.
  - `output.index` 기본값이 `true` → **`auto`**: 챕터 문서가 2개 이상일 때만(챕터가
    2개 이상이거나 한 챕터가 크기로 분할될 때) 만든다. `true`/`false` 를 명시하면 그
    값. 판정은 `l2m.py index-policy` (`index_policy()` — merge 와 verify 가 공유).
    **기존 단일 문서 워크스페이스는 설정을 바꾸지 않아도 auto 가 되어** verify 가
    남은 index.md·머리말 고지 누락을 REVIEW 로 알린다. 지금 형태를 유지하려면
    `output.index: true`.
  - index 를 만들지 않으면 네비게이션 줄에서 `[목차]` 를 빼고(단일 문서는 줄 자체를
    생략), index 에 있던 재배포 금지 고지와 원본 영상 링크를 각 문서 머리말(첫 H2
    앞)에 둔다.
  - verify `분할무결성`: index 가 꺼져 있으면(auto 로 꺼진 경우 포함) "상단 index
    링크 없음" REVIEW 를 건너뛴다 — 전에는 `index: false` 여도 떴다. 대신 각 문서
    머리말의 고지·원본 영상 링크와 남아 있는 index.md 를 REVIEW 로 본다. index 를
    만드는 경우는 SKILL.md 가 "기계 검증" 이라 적어 두고 실제로는 보지 않던 index.md
    의 고지를 REVIEW 로 확인한다.
  - pstack 손 변환 상태(index.md 삭제, `index: false`, 고지·링크를 머리말로) 사본이
    새 verify 를 통과한다(기존 분량 REVIEW 만) — `index: auto` 로 바꿔도 같다.
  - 회귀 테스트 [39].

- **docs 에서 원시 HTML 제거 — HTML 을 끈 뷰어에서 기계용 조각이 보이던 문제**
  (오너 제보, pstack 실사용): merge 가 만든 문서 한 개에 HTML 조각이 100개 있었다
  (`<a id>` 26 · 헤더 끝 `<!-- v=1 t=N -->` 26 · `<!-- src: … -->` 42 · 표 안
  `<!-- v=1 t=N -->` 6). markdown-it `html: False` 같은 뷰어에서는 이것이
  `&lt;a id=…&gt;` · `1.1 오프닝 &lt;!-- v=1 t=0 --&gt;` 로 헤더 안에서까지 보였다.
  - **섹션 시간 = 헤더 바로 아래 ▶ 링크.** 헤더 끝 기계 앵커 주석을 없앴다. v(강좌
    영상 번호)는 링크의 영상 ID 를 course.yaml `videos` 에 대조해 얻는다. ▶ 링크로
    표현할 수 없을 때만 헤더 아래 `[//]: # (v=1 t=N)`. verify `앵커형식`·
    `sections-sync`·`l2m.py anchors` 가 같은 함수(`section_mark`)로 읽는다 —
    이전 형식(헤더 끝 주석)도 계속 읽으므로 기존 notes.md 는 그대로 쓸 수 있다.
  - **`<a id>` 대신 헤더 자동 앵커.** 문서 안·문서 간 링크는 렌더러가 헤더 텍스트로
    만드는 GFM 앵커(github-slugger 규칙: 소문자화, 글자·숫자·`_`·`-`·공백 외 삭제,
    공백당 `-` 하나, 한글 유지, 중복은 `-1`)에 건다. 슬러거는 `l2m.py` 에 하나
    (`gfm_slug`·`md_headings`)이고 merge 는 `l2m.py anchors <문서>` 로, verify 는
    import 로 같은 함수를 쓴다. 참조 구현 github-slugger 2.0.0 과 전 코드 포인트를
    대조해 Unicode 13 이후 배정 문자 외에는 일치함을 확인했다. manifest
    `sections[].slug`·`doc_slug` 고정 슬러그는 **파일명 계약으로만** 남는다.
  - **출처·메모 = 블록 뒤 숨김 주석 `[//]: # (src: …)`.** 링크 참조 정의라 HTML
    허용·비허용 두 모드 모두 렌더링되지 않는다. 빈 줄로 분리된 0열 독립 줄이어야
    숨겨진다(문단·목록·인용·표에 붙으면 이어쓰기가 되어 노출). 본문에 괄호가 있으면
    `(…)` title 이 깨지므로 큰따옴표 title `[//]: # "src: … (2026-11-28 확인)"` 로
    쓴다 — 손 변환에서는 괄호를 지워 맞췄는데, 그러면 근거 내용이 바뀐다. 표 안의
    시간 근거는 보이는 ▶ 링크로 쓴다.
  - **verify 신규 검사 (FAIL)**: `원시HTML` — docs·index 의 `<a id>`·`<!-- -->`·
    태그 (펜스·인라인 코드 속과 자동 링크 `<https://…>` 는 제외, 허용 태그는
    course.yaml `verify.allow_html_tags`, 기본 없음). `숨김주석` — 렌더링에 노출되는
    `[//]: # (…)`. `분할무결성` — 대상 문서의 헤더 자동 앵커에 없는 `#앵커` 링크
    (헤더를 고치면 id 가 바뀌어 index 링크가 조용히 끊기는 것을 막는다).
  - **이행: `l2m.py migrate-html [--dry-run] [--diff]`** — merge 재실행 없이 docs/*.md
    를 옮긴다. `<a id>`+헤더 → 삭제하고 링크의 `#옛id` 를 그 헤더의 자동 앵커로,
    헤더 끝 앵커 → 삭제(▶ 링크와 다르거나 없으면 `[//]: # (v= t=)` 로 보존), 표·문장
    안 앵커 → 보이는 ▶ 링크, 주석 → 그 블록(목록은 목록 전체) 뒤 숨김 주석. 실행 전
    `build/review/<날짜>/migrate-html-<시각>/` 에 백업하고, 주석·▶ 링크·링크 대상을
    뺀 보이는 글자가 전후로 다르면 쓰지 않고 중단한다. 멱등(두 번째 실행은 no-op,
    새 백업 없음). 의도를 알 수 없는 HTML(`<details>` 등)은 남기고 exit 1 로 보고한다.
    pstack 사본(손 변환 전 원본)으로 돌려 94 → 0, verify FAIL → (기존 분량 REVIEW 만),
    markdown-it 렌더의 보이는 글자 동일, 손 변환본과 괄호 4곳 외 동일함을 확인했다.
    이미 손 변환된 pstack docs 사본에는 no-op 이다.
  - make-notes·merge·ingest·fill-materials·add-frames 지시와 SKILL.md(§원시 HTML 금지·
    §숨김 주석 규칙·§앵커 스펙·§슬러그·§provenance), 템플릿을 새 형식으로 고쳤다.
  - 회귀 테스트 [33]~[38] (+[4] 숨김 앵커 문법): 슬러거·중복 접미사, 원시 HTML
    검출과 오탐 방지·허용 목록, 숨김 주석 이스케이프 왕복·노출 검출, 앵커 링크 검사,
    migrate-html(dry-run·백업·멱등·markdown-it 렌더 비교), sections-sync 신·구 형식.
    fixture 는 새 형식이 기준이고 `make_fixture.py --legacy-docs` 가 옛 형식을 만든다.

- **합쳐진 챕터의 문서 파일명이 첫 마크 이름이 되던 문제 수정** (같은 실사용에서
  발견): 9분 영상의 마크 6개를 `chapter_min_sec` 으로 한 챕터로 합쳤더니, merge 의
  "`{slug}` = 첫 섹션 슬러그(= 챕터 대표 슬러그)" 규칙 때문에 영상 전체 문서가
  `ch1-01-너무-뻔해-보였던-기법이-화제가-되다.md` 처럼 첫 마크 이름을 달았다. 강의
  챕터는 첫 섹션이 곧 챕터 주제라 성립하던 가정이다.
  - manifest 에 `doc_slug` 추가: 마크가 2개 이상 합쳐진 챕터만 챕터 제목(전체가
    한 챕터면 영상 제목) 슬러그, 그 외 null. 섹션 슬러그와 달리 chapters.json 에서
    결정론으로 나오므로 보존하지 않고 manifest 를 만들 때마다 다시 계산한다.
  - merge 는 `doc_slug` 가 있으면 쓰고, 없거나 null 이면 기존대로 첫 섹션 슬러그 —
    **기존 강의 워크스페이스의 docs 파일명은 바뀌지 않는다.** 이미 만든 talk 문서는
    `build_manifest.py chN` 으로 manifest 를 다시 만든 뒤 파일명·index 링크를 고친다.
  - 회귀 테스트 [32].

- **영어 영상에서 ocr 단계가 죽던 버그 수정** (첫 `language: en` 실사용에서 발견):
  `ocr_frames.py` 가 `language` 가 `ko` 가 아니면 값을 그대로 Apple Vision 에
  넘겨 `["en", "en-US"]` → ocrmac `ValueError: Invalid language preference` 로
  전처리가 ocr 에서 중단됐다. `language` 는 whisper `--language` 용 ISO 639-1
  코드이고 Vision 은 BCP-47 로케일만 받는다. `ocr_languages()` 가 짧은 코드를
  로케일로 바꾸고(en→en-US, ja→ja-JP …), 중복을 없애고, 모르는 코드는 경고 후
  en-US 로만 인식한다. 회귀 테스트 [31].
  - 같은 실사용에서 관찰(미수정): `talk` 의 `sample_every_sec` 기본 0 은 화면
    공유 위주 영상(파일 트리·터미널 출력 투어)에서 장면 전환이 거의 없어 9분
    영상의 유효 프레임이 2장뿐이었다. 워크스페이스에서 10초로 올리자 30장이 되고
    고유명사(Sandcastle, ~/repos/ai/skills 등) 근거가 확보됐다. 기본값 재검토 후보.

- **분량 상한을 맞추려 본문을 깎는 루프를 끊었다** (talk 실측 검증에서 발견):
  설치된 플러그인으로 20분 콘텐츠 영상을 헤드리스 배치로 돌리자 문서 품질은
  좋았지만(verify PASS, 챕터 마크 5개 → H2 5개, footage 프레임 열람 0, 화면 자막을
  정본으로 한 고유명사 교정 전부 OCR 근거 확인) `make-notes` 한 번에 $8·127턴이
  들었다. 원인은 `notes_ratio` 였다 — 측정이 1.014 → 0.863 → … → 0.751 → 0.7502 →
  0.7491 → 0.7498 로 이어지며 상한 0.75 를 맞추려 문장을 1~9자씩 깎는 Edit 가
  30여 회 반복됐다.
  - **측정이 마크업을 세고 있었다**: 기계 앵커·▶ 링크·출처 주석·이미지 줄은
    스킬이 요구하는 근거 표기인데 노트의 21%(1,777자)를 차지해, 본문 비율은 0.60
    인데 0.75 로 찍혔다. 근거를 성실히 달수록 상한에 먼저 닿는 구조였다.
    `l2m.py notes-ratio chN` 이 마크업을 뺀 본문으로 재고, verify 도 같은 함수를 쓴다.
  - **목표치로 읽히는 지시를 고쳤다**: make-notes 는 이제 초안 완성 후 한 번 재고,
    크게 벗어났을 때만 한 번 재구성한 뒤 멈춰 실측값을 보고한다. 상한 초과는
    verify 에서도 REVIEW 일 뿐이며, 글자 단위 반복 편집과 근거·출처를 줄여 분량을
    맞추는 것을 명시적으로 금지했다. 모델이 비율 공식을 알아내려 `verify_checks.py`
    소스를 읽던 것도 CLI 가 대신한다.
  - 회귀 테스트 [30]: 본문은 그대로 두고 마크업만 늘린 노트가 전체 기준으로는
    상한을 넘지만 `notes-ratio`·verify 모두 범위 안으로 판정. 하한 미달 검출([9])은 유지.
  - 알려진 한계(미수정): `run_batch` 는 사용량 한도(429)로 중단된 시도의 비용을
    기록하지 않는다 — 비용 리포트가 "(챕터, 커맨드)별 최신 성공 기록" 을 쓰는
    외삽용 설계라, 실제 지출보다 적게 나온다(실측: 한도에 걸린 첫 make-notes 44턴 누락).

- **부속 자료 없는 기술 콘텐츠 영상 지원** (`content_type: talk`): 이 도구는
  노트북·슬라이드가 딸린 장시간 강의를 전제로 만들어졌다. 해설·분석·발표·리뷰
  같은 콘텐츠 영상(20분, 자료 없음)을 넣어 보니 골격·분할·비용 세 군데가 어긋났다.
  - **골격이 없다**: `theory` 는 `slide_timeline` 을, `code` 는 정본 노트북을
    골격으로 쓰는데 둘 다 없다. `references/talk.md` 를 추가했다 — 골격은
    manifest `chapter_marks`(영상의 챕터 마크) → 전사의 주제 전환 → 자료 화면
    OCR 순으로 얻고, **발표된 사실 / 화자의 해석 / 작성자의 추론**을 문장 단위로
    구분해 쓴다(이 장르에서 셋이 섞이는 것이 문서의 가치를 없앤다). 발표성
    영상이면 핵심 사실 표를 둔다. `domain_glossary` 가 용어 표기의 정본이 됐다
    (선언만 있고 쓰이지 않던 설정).
  - **챕터 단위가 다르다**: 강의 챕터는 수십 분이지만 YouTube 챕터 마크는
    30초~몇 분이다. 실측 영상은 27초·44초짜리 챕터가 각각 문서 한 개가 됐다.
    `chapter_min_sec` 미만 챕터는 이웃에 흡수하고(제목은 더 긴 쪽), 흡수된 경계는
    `chapters.json`·manifest 의 `chapter_marks` 로 남아 문서 안 H2 골격이 된다.
    영상 전체가 한 챕터가 되면 제목은 영상 제목을 쓴다. 실측: 5개 → 1개 문서 + 마크 5개.
  - **프레임의 절반이 말하는 사람이다**: pdf 가 없어 모든 프레임이 `unknown`
    (= LLM 열람 후보)으로 떨어졌다. 챕터 내내 찍히는 줄(채널 워터마크·고정 UI)과
    화면에 박힌 자막(그 시점 전사와 같은 말)을 걷어낸 뒤 남는 고유 텍스트가 없으면
    `kind: footage` 로 내린다 — make-notes 는 이 프레임을 열지 않는다.
    실측 152장 중 84장이 footage 로 빠지고, 남은 것은 발표 자료 화면이었다.
    로고는 프레임마다 다르게 인식돼(`chaplay`/`차플레이`/`자플레이`…) 빈도만으로는
    안 걸러지므로 "잔해는 짧다" 는 성질(12자 미만)을 함께 쓴다. 라벨 적은
    다이어그램까지 걸러지면 `capture.frame_triage: off`. OCR 을 아예 돌리지 못한
    경우는 `unknown` 으로 남긴다 — 도구 미설치 한 번에 시각 자료가 조용히 사라지지 않게.
    - **코드 강의 회귀를 잡았다**: 첫 구현은 "여러 프레임에 반복되는 줄 = 상시 표시"
      로만 판정했는데, 코드 강의는 강사가 타이핑하는 동안 앞선 코드 줄이 계속
      화면에 남는다. 그래서 정상적인 타이핑 화면조차 코드가 워터마크로 오인돼
      `footage` 로 버려졌다(실측 시나리오에서 5프레임 중 3프레임). 세 겹으로 막았다 —
      ① 코드 토큰이 있는 줄과 24자 초과 줄은 상시 표시 후보에서 제외(크롬·워터마크는
      짧은 라벨이다), ② `frame_kind` 불변식: 원본 OCR 이 코드 화면이면 트리아지
      결과와 무관하게 `code`, ③ 회귀 테스트 [29]가 타이핑 누적·화면 고정 두 전형을 고정.
  - `notes_ratio` 기본값이 content_type 을 탄다 (talk 0.4~0.75, 그 외 0.5~0.7):
    대본 있는 콘텐츠 영상은 전사가 이미 조밀해 강의와 같은 하한을 요구하면
    전사 재작성이 된다.
  - `run_batch` 가 대상 자료가 없는 `ingest`·`fill-materials` 단계에 세션을 띄우지
    않는다 (`materials: []` 인 강좌에서 챕터마다 빈 세션이 두 번씩 돌던 낭비).
    state 에 기록하지는 않아 나중에 자료를 넣으면 실행된다.
  - `capture.frame_triage: off` 는 YAML 1.1 이 boolean False 로 읽는다 — 스키마가
    boolean 도 받는다. 회귀 테스트 [28] 이 이 표기를 그대로 쓴다.
  - 설정 블록(`verify:` 등) 아래를 전부 주석 처리하면 yaml 이 None 을 주는데
    `setdefault` 가 그 None 을 돌려줘 AttributeError 로 터지던 것을 막았다.
    템플릿의 `notes_ratio` 를 주석으로 돌려 content_type 기본값이 살아난다.
  - 단일 챕터 제목을 영상 제목으로 바꾸는 규칙은 **마크가 실제로 합쳐졌을 때만**
    적용한다 — 사용자가 직접 챕터 하나로 선언한 경우 그 제목이 의도다.
  - `run_batch` 의 스킵 판정이 의존하는 "챕터별 자료 목록" 이 챕터 미배정 `by_toc`
    슬라이드를 포함하는지 회귀 테스트로 고정했다 — 빠지면 자료가 있는 강좌에서
    ingest 가 통째로 스킵된다.

- **나레이션 없는 구간 선언** (`transcript.ignore_ranges`): 본편이 끝난 뒤 해설
  없는 원본 영상이 길게 붙은 강의(실측: 33분 중 뒤 13분 28초가 무해설 주행 영상)
  에서 whisper 가 그 구간에 `"다음 영상에서 만나요."` 를 30초 간격으로 26번
  반복 생성했고, 품질 게이트가 이를 잡아 전처리가 멈췄다. 문제는 게이트가 제시한
  두 탈출구가 모두 틀렸다는 것 — 오디오가 그대로라 재전사해도 결과가 같고,
  임계치(밀도 24자/분·고유율 0.05·최빈줄 점유율 1.00)를 받아들이게 낮추면
  게이트가 사실상 꺼진다. 세 번째 답은 "그 구간엔 내용이 없다" 는 선언이다.
  - `course.yaml transcript.ignore_ranges: [[시작초, 끝초], ...]` (끝 null =
    영상 끝). `transcript_qa`(분자=전사 줄, 분모=구간 길이 동시 보정, 통째로
    무시 구간인 윈도우는 판정 대상에서 제외) · `chapters`(통째로 들어가는 챕터는
    제외, 걸친 챕터는 경계 절단) · `split_transcript`(해당 전사 줄 삭제) ·
    `verify_checks`(전사품질 밀도, 커버리지 버킷 기대치)가 모두 공유한다.
  - **게이트가 후보를 계산해 준다**: 불량 판정 시 같은 문구가 3줄 이상 연속되는
    구간을 모아 붙여 넣을 수 있는 yaml 로 출력한다. 경계는 YouTube 챕터 경계로
    스냅하되 직전 정상 전사 줄은 절대 넘지 않는다 — 넘으면 멀쩡한 나레이션이
    "없는 내용" 으로 지워진다(실측 사례에서 결론부 44초를 삼킬 뻔했다).
  - **선언 후 재전사하지 않는다**: `stage_transcribe` 가 영상보다 새 whisper
    출력이 있으면 재사용하고 게이트만 다시 돈다. 진짜 재전사는 `--force`.
  - 회귀 테스트 [27]: 선언 전 exit 2 + 후보 출력 → 선언 후 게이트/verify PASS →
    챕터 절단·제외 → split 이 무시 구간 전사를 버림.

- **완성본 되돌려 쓰기** (`fill.write_back: in_place`): 채운 노트북이 build/·
  docs/assets 에만 남고 sources/ 의 원본은 빈칸 그대로라 "샘플 코드도 완성해
  달라" 는 요구를 충족하지 못했다. `l2m.py write-back chN` 이 완성본을 원본
  자리에 쓰고 원본을 `fill.backup`(기본 `build/sources_original/`)에 보존한 뒤
  해시 스냅샷을 갱신한다 — sources/ 를 쓰는 유일한 경로. 잔여 빈칸이 있으면
  쓰지 않고, `--restore` 로 복원한다. run_batch 가 fill-materials 산출물 검사
  뒤 자동 호출(`none` 이면 no-op). 유효 role 은 대칭이 됐다 — `role: fill`
  선언이라도 빈칸 0 이면 reference(notice + validate `demoted_to_reference`),
  그래서 되돌려 쓴 노트북은 다음 실행에서 ingest 가 완성본으로 다룬다.
  회귀 테스트: write-back → verify PASS → fill 목록에서 빠짐 → restore 왕복.

- **채운 실습의 "영상 근거" 가 실제 근거인지 기계로 감사**: 5챕터 실측 평가에서
  fill-materials 는 빈칸을 구조적으로는 잘 채웠지만(구문 오류 0·잔여 빈칸 0)
  근거 라벨이 과장돼 있었다 — "영상 근거 19/19" 로 보고된 챕터의 새 문자열
  12% 가 전사·OCR 어디에도 없었고(print 배너·프롬프트 문구·`thread_id` 값),
  OCR 슬라이드에 문구가 있는데도 다르게 쓴 셀이 있었으며, "blank_cells 전부
  채우라" 는 규칙 때문에 영상에 없는 꼬리 빈 셀(ch4 cell 36)에 코드를 지어
  넣어 HTML 주석 경고만 단 채 docs 에 강사 실습으로 실렸다. 검출기도 실제
  채운 셀의 26%(28/107)를 못 잡아 어떤 셀을 더 채울지가 LLM 재량이었다.
  - **근거 표식 계약** (`commands/fill-materials.md`, SKILL.md): 채운 셀은
    `[화면]`(OCR 프레임 확인) / `[음성]` / `[자료]`(정답 셀·슬라이드) /
    `NOTE: 영상 미등장` 중 하나를 달고, 전사·OCR·자료에 없는 문자열에는
    `⚠ 문구 추정`, 의도적 변경에는 `⚠ 영상과 다름:`, 파손 복구에는
    `⚠ 원본 파손 복구:` 를 단다. 근거 우선순위는 화면 > 자료 > 음성 > 맥락.
  - `l2m.py fill-audit chN`: 채운 셀마다 새 문자열·식별자를 전사·OCR·원본
    노트북(출력 포함)과 정규화 대조, 표식 판독(미표기 셀·표식 없는 추정 문구·
    `[화면]` 인데 OCR 에 없는 문구), 구문 오류·미정의 이름·잔여 빈칸·의심 셀을
    한 번에 보고. verify `실습완성` 이 같은 감사를 돌려 REVIEW(구문 오류는 FAIL).
  - **꼬리 빈 셀은 비워 둘 수 있다**: markdown 헤더 직전의 빈 셀(`trailing`)은
    근거가 없으면 셀 태그 `no-video` 로 비워 둔다 — 검출기가 제외하고 merge 는
    싣지 않는다. 근거 없는 생성 금지가 "전부 채우라" 보다 우선.
  - **가시 경고**: merge 는 맥락·추정·영상과 다름 셀 뒤에 독자에게 보이는
    `> ⚠️` 인용 블록을 둔다. verify 가 `cell.N` provenance 주위에 가시 경고가
    없으면 REVIEW (HTML 주석 `<!-- 불일치 -->` 는 렌더링되지 않는다). 저장된
    실행 출력이 docs 에 하나도 없으면 REVIEW.
  - **검출기 확장** (`l2m.detect_blanks`): `syntax-error`(else 안에 주석만 등),
    `comment-slot`(단계 주석 아래가 코드 없이 비어 있는 자리 — 5개 노트북
    427셀 보정에서 TP 11/FP 0), `empty-call` 을 `{\n}`·`[\n]` 까지 확장.
    확정 빈칸 79→90셀. 빈칸은 아니지만 채워야 실행되는 **의심 셀**(`suspects`:
    `undefined-name`·`unused-local`)을 별도 보고 — `resolve_materials` 의
    `suspect_cells`. 미정의 이름은 빈 셀 직후의 표시 셀 오탐을 근접 필터로 제거.
  - `l2m.py fill-context chN [--cells] [--after]`: 빈칸·의심 셀마다 검색어
    (식별자·주석·직전 헤더)로 전사에서 일치 밀집 구간(4분 창)과 그 창의 OCR
    프레임을 잘라 준다 — 셀마다 140~160KB 전사를 통째로 뒤지던 비용(챕터당
    $4~6, 캐시 읽기 4~6.6M 토큰) 절감.
  - **캡처 주기 샘플링**: `capture.sample_every_sec`(code/mixed 기본 30초).
    scenedetect 폴백은 타이핑 화면에서 장면 전환이 없어 83분 챕터에 16프레임,
    최대 19~29분 공백이었다. 샘플 프레임은 phash 로는 구분되지 않으므로 OCR
    단계에서 텍스트 유사도(`capture.ocr_dedup_ratio`, 기본 0.97)로 `dup_of` 를
    표시하고 build_manifest 가 제외한다(`l2m.ocr_dedup`).
  - `classify_frame_kind`: Colab 화면은 메뉴·목차 줄이 코드 줄보다 많아 5챕터
    142프레임이 전부 `unknown` 이었다 — 절대 코드 줄 수(8) 기준 추가, 토큰 확장.
    실측 0 → 56 프레임 `code`.
  - `run_batch.sh`: 세션 한도(429, "resets 2pm …")는 실패가 아니라 대기다 —
    `l2m.py limit-wait` 로 리셋 시각을 읽어 잠든 뒤 재시도(최대 3회,
    `L2M_BATCH_NO_WAIT=1` 로 끔). ch5 make-notes 가 한도에 걸려 30초 재시도
    2회 후 배치가 끝나 docs 가 비었던 사고.
  - fill-materials 완료 보고에 근거 등급별 수·추정 문구 수·인접 보정 수 추가.
    verify 2단은 `[화면]` 셀을 OCR 프레임과 문자 단위로 표본 대조.
  - 회귀 테스트: 검출기 확장(주석 슬롯·구문 오류·빈 dict·꼬리 빈 셀·no-video·
    의심 셀), fill-audit(미표식 문구·표식 없는 셀), 가시 경고 REVIEW, OCR
    중복 제거→manifest 제외, limit-wait 파싱, Colab 화면 kind=code.

- **빈칸 실습 판정을 선언(role)에서 기계 검출로**: 강사가 영상에서 채워 넣는
  "타이핑 따라하기" 노트북은 TODO 표식 없이 `def f():` 시그니처만·주석 한 줄만·
  빈 셀·`foo(\n\n)` 모양으로 비어 있어, init-course 가 "전부 완성본"으로
  `role: reference` 를 선언했다. 그 결과 fill-materials 는 `materials --role fill`
  이 `[]` 라 스킵하고, ingest 는 스텁을 그대로 정규화하고, verify `실습완성` 은
  role=fill 만 보므로 통과해 — 빈칸이 채워지지 않은 자료가 그대로 문서가 됐다.
  - `l2m.py`: `detect_blanks()` — empty · comment-only · marker · def-only ·
    docstring-only · pass-only · empty-call 검출. `resolve_materials()` 가
    notebook/code 자료마다 `blanks`·`blank_cells` 를 붙이고, reference 선언이라도
    빈칸이 있으면 **유효 role 을 fill** 로 돌려준다(`declared_role` 보존).
    `--role` 필터·validate(`promoted_to_fill`)·stderr `[l2m] notice` 모두 유효
    role 기준. 항목별 `blanks: ignore` 로 의도된 빈 셀은 제외.
  - 새 CLI: `l2m.py blanks <path...>` (빈칸 있으면 exit 1),
    `l2m.py stage-check <chN> <cmd>` (커맨드 산출물 존재 검사)
  - verify `실습완성`: 유효 fill 자료 기준으로 검사하고, `practice_filled.*` 를
    같은 검출기로 다시 돌려 **잔여 빈칸이 있으면 FAIL**. 파일명 비교는 NFC.
  - `run_batch.sh`: 결과 json `is_error` 면 실패 처리(프로세스 exit 0 이어도 —
    권한 거부로 중단된 ingest 가 완료로 기록됐었다), `stage-check` 통과 시에만
    `state mark`. 커맨드가 "선행 단계 누락 — 중단" 보고만 남기고 끝나면 배치가
    이를 완료로 기록해 재실행 때 영원히 스킵되던 문제.
  - init-course 는 role 제안에 `l2m.py blanks` 를 쓰고, fill-materials 는 채운 뒤
    잔여 빈칸 0 을 확인하며, ingest 는 목록 밖 자료를 임의 변환하지 않는다.
    make-notes 는 중단 시 headless 에서 질문하지 않고 보고만 한다.
  - 회귀 테스트 4건 추가: 검출기 종류별 판정/오탐, reference 선언+빈칸 → fill
    승격·verify FAIL·`blanks: ignore` 옵트아웃, 잔여 빈칸 FAIL, stage-check.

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
