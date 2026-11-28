# /ingest — kind 별 정규화 규칙

산출물: `build/chN/ingested/<kind>-<원본stem>.md`. 공통 원칙:
sources/ 불변, 모든 블록에 출처 숨김 주석 `[//]: # (src: ...)`, NFC 정규화.
숨김 주석은 빈 줄로 분리된 독립 줄 (헤더 바로 아래 줄은 예외적으로 붙여도 된다),
괄호가 들어가면 큰따옴표 `[//]: # "src: … (…)"` — SKILL.md §숨김 주석 규칙.
원시 HTML(`<!-- -->`)은 쓰지 않는다: merge 가 블록을 그대로 옮기면 docs 에 남는다.

## pdf (강의 슬라이드)

1. pymupdf 계열 도구(또는 Read 도구의 pdf 지원)로 페이지별 텍스트 추출.
2. 이 챕터 분량만 추출:
   - `map: by_toc` → manifest `slide_timeline` 에 등장하는 페이지 집합
   - `map: by_filename|manual` → 파일 전체
3. 페이지당 구조 복원: 제목 → `##`, 불릿 계층 유지, 표는 md 표로.
   페이지 헤더/푸터(쪽번호·로고 반복 문구)는 제거.
4. **다이어그램·그림 위주 페이지**: 텍스트 강제 변환 금지. 해당 페이지를
   이미지로 렌더링해 `{{paths.assets}}/slides/<stem>-p<NN>.png` 저장 후
   `![...](assets/...)` 링크. 캡션에 페이지 번호.
5. 페이지 블록마다: `[//]: # (src: slides/ch1.pdf p.12)`

## code (cpp / hpp / rs / py / js ...)

구성 순서 (영상↔코드 매칭을 위해 심볼명을 헤더로 노출):

```markdown
# code-samples-ipc
[//]: # (src: samples/ipc/client.cpp)

## 파일 개요
<이 파일의 역할, 빌드/실행 방법(env_manifest 참고)>
## 심볼: SomeIpClient::Connect
<핵심 심볼 단위 설명 — 시그니처, 역할, 주의점>
## 원문 코드
```cpp
<주석 포함 원문 전체 — 수정 금지>
```
```

## md (강사 제공 보조 문서)

내용 변환 없이 통과. 최상단에 provenance 숨김 주석만 추가:
`[//]: # (src: notes/setup-guide.md)`. 챕터 매핑만 확인. 원문에 원시 HTML 이 있으면
그대로 두지 말고 보고하라 (docs 로 흘러가면 verify `원시HTML` FAIL).

## notebook

셀 순서대로: markdown 셀은 그대로, code 셀은 언어 코드 블록으로, 실행
출력(텍스트)은 `> 출력:` 인용 블록으로. 이미지 출력은 assets 에 저장 후 링크.
셀마다 `[//]: # (src: notebooks/ch1.ipynb cell.7)`.

- `role: reference`(완성본) → `/ingest` 가 sources/ 원본을 그대로 변환.
- `role: fill`(빈칸) → **`/fill-materials` 가** 영상 근거로 채운
  `build/chN/practice_filled.ipynb` 를 같은 규칙으로 변환한다. provenance 는
  원본(sources/) 기준으로 쓴다 — 문서가 가리키는 것은 원본 셀이고, 영상 근거
  타임스탬프는 셀 안 주석에 이미 남아 있다. 근거 표식 주석(`[화면]`·`[음성]`·
  `[자료]`·`NOTE: 영상 미등장`·`⚠ 문구 추정`·`⚠ 영상과 다름`)은 코드 블록에
  **그대로 보존**한다 — merge 가 읽어 독자용 경고로 바꾼다. 셀 태그 `no-video`
  (근거 없어 비워 둔 꼬리 빈 셀)는 내보내지 않고, 셀 태그 `skip-execute` 는
  `> ⚠️` 배너로 사유를 남긴다.

어느 쪽이든 산출 파일명은 `notebook-<원본stem>.md` 로 같다 — 하류(make-notes·
merge·verify)는 완성 경로를 구분하지 않고 **정본**으로 소비한다.

## dataset / asset (role: asset)

변환하지 않는다. `{{paths.assets}}/` 에 사본(또는 대용량이면 링크만)을 두고,
merge 시 관련 섹션에서 상대 링크로 참조한다.

## 미배정 자료

챕터 매핑이 확정되지 않은 자료는 **처리하지 말고** 파일 목록·추정 근거와
함께 보고 → 사용자 확인 후 course.yaml `chapter_map` 에 반영한다.
