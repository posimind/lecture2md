#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml", "pymupdf", "nbformat"]
# ///
"""fixture 강좌 워크스페이스 생성기 (§10.2 회귀 테스트용).

실제 영상 없이도 검증 계층(verify_checks.py, l2m.py)을 통과하는 완결된
워크스페이스를 합성한다: course.yaml + sources(pdf/ipynb) + build(manifest/
transcript/notes/ingested) + docs(분할 문서/색인).

기준(정상) 상태는 verify_checks.py ch1 → PASS(0) 이어야 한다.

--legacy-docs: docs 를 원시 HTML 이 들어간 옛 merge 형식(<a id>, 헤더 끝
<!-- v= t= -->, <!-- src: -->, 표 안 앵커 …)으로 만든다 — `l2m.py migrate-html`
회귀 테스트의 입력. 이행 후에는 기준 상태처럼 PASS 여야 한다.

사용: make_fixture.py --out <dir> [--legacy-docs]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "lib"))
from l2m import iter_files, sha256_file  # noqa: E402

VIDEO_ID = "FIXTURE0001"  # youtu.be 형식의 11자 가짜 ID
T_END = 1800  # 30분 챕터 → 10분 버킷 3개


def write(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def make_sources(ws: Path):
    import fitz
    import nbformat

    # 2페이지 슬라이드 pdf (목차 포함)
    doc = fitz.open()
    for i, (title, body) in enumerate([
        ("Overview", "Fixture lecture overview.\n- goal one\n- goal two"),
        ("Deep Dive", "Deep dive into the fixture pipeline.\n- alignment\n- anchors"),
    ]):
        page = doc.new_page()
        page.insert_text((72, 72), title, fontsize=24)
        page.insert_text((72, 120), body, fontsize=12)
    doc.set_toc([[1, "Overview", 1], [1, "Deep Dive", 2]])
    (ws / "sources" / "slides").mkdir(parents=True, exist_ok=True)
    doc.save(ws / "sources" / "slides" / "ch1.pdf")
    doc.close()

    # 빈칸 ipynb
    nb = nbformat.v4.new_notebook()
    nb.cells = [
        nbformat.v4.new_markdown_cell("# 실습 ch1"),
        nbformat.v4.new_code_cell("# TODO: 빈칸 — 강의를 보고 채우세요\n___"),
    ]
    (ws / "sources" / "notebooks").mkdir(parents=True, exist_ok=True)
    nbformat.write(nb, ws / "sources" / "notebooks" / "ch1.ipynb")


def make_course_yaml(ws: Path):
    write(ws / "course.yaml", f"""\
schema_version: 1
title: "Fixture 강의"
language: ko
videos:
  - url: "https://youtu.be/{VIDEO_ID}"
content_type: mixed
materials:
  - kind: pdf
    path: sources/slides/*.pdf
    role: reference
    map: by_toc
  - kind: notebook
    path: sources/notebooks/ch*.ipynb
    role: fill
    map: by_filename
output:
  split: section
style:
  register: plain   # fixture 문서는 한다체 — polite(기본) 경로는 문체 테스트가 따로 본다
verify:
  notes_ratio: [0.5, 0.7]
  coverage_bucket_min: 5
""")


def make_build(ws: Path):
    build = ws / "build" / "ch1"

    # transcript: 0~1790초, 10초 간격
    lines = [
        f"[{t}] 이 구간에서는 파이프라인의 동작 원리와 검증 절차 항목 {t // 10}번을 상세히 설명한다."
        for t in range(0, T_END, 10)
    ]
    # fill 근거 감사(fill-audit)가 대조할 문구 — 실습 셀의 리터럴 'align' 이 전사에 있어야 한다
    lines[70] = "[700] 이제 run_pipeline 에 stage 를 align 으로 넘겨 정렬 단계를 실행한다."
    transcript = "\n".join(lines) + "\n"
    write(build / "transcript.txt", transcript)

    t_chars = len("\n".join(l.split("] ", 1)[1] for l in lines) + "\n")
    target = int(t_chars * 0.6)

    para = "강사는 파이프라인의 각 단계가 왜 필요한지, 실패 시 어떤 폴백이 동작하는지를 구체적 예시와 함께 설명한다. "
    def fill(n: int) -> str:
        return (para * (n // len(para) + 1))[:n]

    head = f"""\
# ch1 노트

## 개요 Overview
[▶ 0:30](https://youtu.be/{VIDEO_ID}?t=30)

[//]: # (src: slides/ch1.pdf p.1)

"""
    mid = f"""

## 심화 Deep Dive
[▶ 11:40](https://youtu.be/{VIDEO_ID}?t=700)

[//]: # (src: slides/ch1.pdf p.2)

"""
    tail = f"""

## 마무리 Wrap Up
[▶ 21:40](https://youtu.be/{VIDEO_ID}?t=1300)

"""
    fixed = len(head) + len(mid) + len(tail)
    body_each = max((target - fixed) // 3, 100)
    notes = head + fill(body_each) + mid + fill(body_each) + tail + fill(body_each) + "\n"
    write(build / "notes.md", notes)

    # fill-materials 산출: 영상 근거로 채운 실습 + 정규화 md (§8.4)
    # provenance 의 cell.N 은 nbformat cells 배열의 0-기반 인덱스 (l2m blanks 와 동일 기준)
    import nbformat
    filled = nbformat.v4.new_notebook()
    filled.cells = [
        nbformat.v4.new_markdown_cell("# 실습 ch1"),
        nbformat.v4.new_code_cell(
            "# <!-- v=1 t=700 --> 강사 구현 (11:40) [음성]\n"
            "from l2m_fixture import run_pipeline\n"
            "run_pipeline(stage='align')"),
    ]
    (build / "practice_filled.ipynb").parent.mkdir(parents=True, exist_ok=True)
    nbformat.write(filled, build / "practice_filled.ipynb")

    write(build / "ingested" / "notebook-ch1.md", """\
# notebook-ch1

## cell.0
[//]: # (src: notebooks/ch1.ipynb cell.0)

# 실습 ch1

## cell.1
[//]: # (src: notebooks/ch1.ipynb cell.1)

```python
from l2m_fixture import run_pipeline
run_pipeline(stage='align')
```
""")

    write(build / "ingested" / "slides-ch1.md", """\
# slides-ch1

## Overview
[//]: # (src: slides/ch1.pdf p.1)

- goal one
- goal two

## Deep Dive
[//]: # (src: slides/ch1.pdf p.2)

- alignment
- anchors
""")

    manifest = {
        "schema": 1,
        "video": {"index": 1, "id": VIDEO_ID, "t_start": 0, "t_end": T_END},
        "transcript": {"path": "transcript.txt", "ts_unit": "sec", "source": "captions"},
        "frames": [],
        "slide_timeline": [
            {"pdf": "sources/slides/ch1.pdf", "page": 1, "t_first": 30, "t_last": 650, "score": 0.9},
            {"pdf": "sources/slides/ch1.pdf", "page": 2, "t_first": 700, "t_last": 1750, "score": 0.9},
        ],
        "unaligned": {"frames": [], "pdf_pages": []},
        "sections": [
            {"slug": "overview", "title": "개요 Overview", "t": 30},
            {"slug": "deep-dive", "title": "심화 Deep Dive", "t": 700},
            {"slug": "wrap-up", "title": "마무리 Wrap Up", "t": 1300},
        ],
    }
    write(build / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    # chapters.json (l2m chapters 계약)
    write(ws / "build" / "chapters.json", json.dumps({
        "source": "manual", "confirmed": True,
        "chapters": [{"id": "ch1", "title": "Fixture", "t_start": 0, "t_end": T_END}],
    }, ensure_ascii=False, indent=2) + "\n")


def make_docs(ws: Path):
    docs = ws / "docs"
    f1, f2 = "ch1-01-overview.md", "ch1-02-deep-dive.md"

    # 섹션 링크는 헤더 자동 앵커(GFM) — l2m.py anchors 가 주는 id
    write(docs / "index.md", f"""\
# Fixture 강의 — 목차

> 본 문서는 개인 학습용 내부 보관 자료입니다. 재배포를 금지합니다.

## ch1
- [개요 Overview]({f1}#개요-overview) — [▶ 0:30](https://youtu.be/{VIDEO_ID}?t=30)
- [심화 Deep Dive]({f2}#심화-deep-dive) — [▶ 11:40](https://youtu.be/{VIDEO_ID}?t=700)
""")

    write(docs / f1, f"""\
[목차](index.md) | [다음 ▶]({f2})

# ch1 — 개요

## 개요 Overview
[▶ 0:30](https://youtu.be/{VIDEO_ID}?t=30)

[//]: # (src: slides/ch1.pdf p.1)

- goal one
- goal two

강의 도입부에서 전체 파이프라인의 목적과 구성 요소를 설명한다.
""")

    write(docs / f2, f"""\
[◀ 이전]({f1}) | [목차](index.md)

# ch1 — 심화

## 심화 Deep Dive
[▶ 11:40](https://youtu.be/{VIDEO_ID}?t=700)

[//]: # (src: slides/ch1.pdf p.2)

- alignment
- anchors

정렬과 앵커 계약의 세부를 다룬다.

강사가 채운 실습 셀은 정렬 단계를 직접 호출한다.

```python
run_pipeline(stage='align')
```

[//]: # (src: notebooks/ch1.ipynb cell.1)

## 마무리 Wrap Up
[▶ 21:40](https://youtu.be/{VIDEO_ID}?t=1300)

챕터 정리와 다음 챕터 예고.
""")


def make_legacy_docs(ws: Path):
    """옛 merge 형식 — 원시 HTML 이 들어간 docs (migrate-html 입력).

    기준 docs 와 같은 본문에 이행 규칙의 경계 사례를 더한다: 표 안 앵커·출처,
    목록·인용 끝 출처(괄호 포함), 문단에 붙은 단독 주석 줄, 다른 주석, 같은 제목의
    헤더 두 개(-1 접미사), ▶ 링크와 어긋난 헤더 앵커, 코드 속 HTML(건드리지 않음).
    """
    docs = ws / "docs"
    f1, f2 = "ch1-01-overview.md", "ch1-02-deep-dive.md"
    v = VIDEO_ID
    (docs / "assets" / "frames" / "ch1").mkdir(parents=True, exist_ok=True)
    (docs / "assets" / "frames" / "ch1" / "t350.jpg").write_bytes(b"\xff\xd8\xff\xd9")

    write(docs / "index.md", f"""\
# Fixture 강의 — 목차

> 본 문서는 개인 학습용 내부 보관 자료입니다. 재배포를 금지합니다.

## ch1
- [개요 Overview]({f1}#overview) — [▶ 0:30](https://youtu.be/{v}?t=30)
  - [예제]({f1}#예제) · [예제 (두 번째)]({f1}#예제-2)
- [심화 Deep Dive]({f2}#deep-dive) — [▶ 11:40](https://youtu.be/{v}?t=700)
- [마무리 Wrap Up]({f2}#wrap-up) — [▶ 21:40](https://youtu.be/{v}?t=1300)
""")

    write(docs / f1, f"""\
[목차](index.md) | [다음 ▶]({f2})

# ch1 — 개요

<a id="overview"></a>

## 개요 Overview <!-- v=1 t=30 -->
[▶ 0:30](https://youtu.be/{v}?t=30)

<!-- src: slides/ch1.pdf p.1 -->
- goal one
- goal two

강의 도입부에서 전체 파이프라인의 목적과 구성 요소를 설명한다. <!-- src: frame v=1 t=40 -->

| 단계 | 근거 |
|---|---|
| 정렬 | 음성 <!-- v=1 t=300 --> <!-- v=1 t=330 --> |
| 앵커 | 화면 [▶ 0:05:20](https://youtu.be/{v}?t=320) <!-- src: frame v=1 t=320 --> |

- 첫 항목은 정렬이다. <!-- src: frame v=1 t=340 -->
- 둘째 항목은 앵커다.

> **보충** 외부 문서로 확인했다. <!-- src: web https://example.com/a (2026-11-28 확인) -->

![파이프라인 다이어그램](assets/frames/ch1/t350.jpg)
<!-- src: frame v=1 t=350 -->

자료와 영상이 다른 지점이 있다. <!-- 불일치: 자료는 v2 (구버전) -->

인라인 코드 `<!-- 이건 코드다 -->` 와 펜스 코드는 건드리지 않는다.

```html
<a id="code"></a><!-- 코드 속 HTML -->
```

<a id="예제"></a>

### 예제 <!-- v=1 t=400 -->
[▶ 6:40](https://youtu.be/{v}?t=400)

첫 예제.

<a id="예제-2"></a>

### 예제 <!-- v=1 t=500 -->
[▶ 8:18](https://youtu.be/{v}?t=498)

같은 제목의 두 번째 예제 — ▶ 링크(498)와 기계 앵커(500)가 어긋나 앵커를 숨김 주석으로 보존한다.
""")

    write(docs / f2, f"""\
[◀ 이전]({f1}) | [목차](index.md)

# ch1 — 심화

<a id="deep-dive"></a>

## 심화 Deep Dive <!-- v=1 t=700 -->
[▶ 11:40](https://youtu.be/{v}?t=700)

<!-- src: slides/ch1.pdf p.2 -->
- alignment
- anchors

정렬과 앵커 계약의 세부를 다룬다. 개요는 [앞 문서]({f1}#overview) 참고.

강사가 채운 실습 셀은 정렬 단계를 직접 호출한다.

```python
run_pipeline(stage='align')
```
<!-- src: notebooks/ch1.ipynb cell.1 -->

<a id="wrap-up"></a>

## 마무리 Wrap Up <!-- v=1 t=1300 -->
[▶ 21:40](https://youtu.be/{v}?t=1300)

챕터 정리와 다음 챕터 예고.
""")


def make_snapshot(ws: Path):
    src = ws / "sources"
    snap = {f.relative_to(src).as_posix(): sha256_file(f) for f in iter_files(src)}
    write(ws / "build" / "sources.hashes.json",
          json.dumps(snap, ensure_ascii=False, indent=2) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--legacy-docs", action="store_true",
                    help="docs 를 원시 HTML 이 든 옛 형식으로 (migrate-html 입력)")
    args = ap.parse_args()
    ws = Path(args.out).resolve()
    ws.mkdir(parents=True, exist_ok=True)

    make_course_yaml(ws)
    make_sources(ws)
    make_build(ws)
    (make_legacy_docs if args.legacy_docs else make_docs)(ws)
    make_snapshot(ws)
    print(f"fixture 워크스페이스 생성: {ws}")


if __name__ == "__main__":
    main()
