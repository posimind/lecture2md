#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml"]
# ///
"""lecture2md 공용 라이브러리 + CLI.

워크스페이스의 course.yaml / build/state.json / build/chapters.json 에 대한
유일한 접근 계층. 커맨드와 스크립트는 YAML/JSON 을 직접 파싱하지 않고
이 CLI 의 JSON 출력을 소비한다 (계약 기반 연동).

사용:
  l2m.py validate                        # course.yaml 스키마 검증 + 요약
  l2m.py config                          # 해석된 전체 설정 JSON
  l2m.py get <dotted.key>                # 단일 설정값 (예: paths.build, videos.0.url)
  l2m.py paths                           # 해석된 절대 경로 JSON
  l2m.py materials [--ch chN] [--role R] # 자료 글롭 해석 + 챕터 매핑 (+빈칸 검출 → 유효 role)
  l2m.py blanks <path...>                # ipynb/코드 파일의 빈칸(스텁) 셀 결정론 검출 (+의심 셀)
  l2m.py fill-audit <chN>                # 채운 실습의 근거 감사 (표식·리터럴 대조·실행 가능성)
  l2m.py fill-context <chN> [--cells ..] # 빈칸 셀별 전사 창 + OCR 프레임 슬라이스
  l2m.py limit-wait --result-json <p>    # 429 리셋 문구 → 대기 초 (run_batch 용)
  l2m.py write-back <chN> [--restore]    # 완성본을 sources/ 원본 자리에 되돌려 씀 / 복원
  l2m.py stage-check <chN> <command>     # 커맨드 산출물 존재 검사 (배치 완료 판정)
  l2m.py chapters                        # 확정된 챕터 경계 JSON
  l2m.py model <command>                 # 커맨드별 모델 라우팅 해석
  l2m.py fingerprint <path...>           # 증분 처리용 지문
  l2m.py state check <scope> <stage> --in FP   # 완료+지문일치 → exit 0
  l2m.py state mark  <scope> <stage> --in FP   # 단계 완료 기록
  l2m.py snapshot-sources [--check]      # sources/ 해시 스냅샷 생성/대조
  l2m.py sections-sync <chN> [--notes P] # notes.md 헤더 → manifest sections 동기화
  l2m.py notes-ratio <chN>                # 노트 분량 (마크업 제외 본문 / 전사) — 측정 정본
  l2m.py anchors <md...>                 # 헤더 목록 + GFM 자동 앵커 id + 섹션 시간 (index·링크 작성용)
  l2m.py index-policy                    # docs/index.md 를 만들지 (output.index: auto = 챕터 문서 2개 이상)
  l2m.py migrate-html [--dry-run] [--diff]  # docs/ 의 원시 HTML 을 새 형식으로 (멱등, 백업)
  l2m.py slugify [--gfm] <text>          # 파일명·manifest 고정 슬러그 / --gfm: 헤더 앵커
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
# 레거시 기계 앵커 주석 — 이제 docs/ 에는 쓰지 않는다(§렌더링 안전 마크다운). 노트북 셀의
# fill-materials 근거 표식(`# <!-- v=1 t=… --> 강사 구현 [화면]`)은 코드 주석이라 그대로다.
ANCHOR_RE = re.compile(r"<!--\s*v=(\d+)\s+t=(\d+)\s*-->")
DEFAULT_MODEL_ALIASES = {"high": "opus", "low": "sonnet"}
SLUG_TOLERANCE_SEC = 5


class CourseError(Exception):
    pass


def die(msg: str, code: int = 1):
    print(f"[l2m] ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── 워크스페이스 / course.yaml ──────────────────────────────────────────

def find_workspace(start: str | None = None) -> Path:
    p = Path(start or os.environ.get("L2M_WORKSPACE") or Path.cwd()).resolve()
    for d in [p, *p.parents]:
        if (d / "course.yaml").is_file():
            return d
    raise CourseError(
        "course.yaml 을 찾을 수 없습니다 — 강좌 워크스페이스 안에서 실행하거나 "
        "L2M_WORKSPACE 를 지정하세요"
    )


def _section(data: dict, key: str) -> dict:
    """매핑 블록을 꺼낸다. `verify:` 아래를 전부 주석 처리하면 yaml 이 None 을 주는데,
    setdefault 는 그 None 을 그대로 돌려줘 AttributeError 로 터진다."""
    val = data.get(key)
    if not isinstance(val, dict):
        val = {}
    data[key] = val
    return val


REGISTERS = ("polite", "plain")  # course.yaml style.register — 합니다체 | 한다체


def load_course(ws: Path) -> dict:
    import yaml

    try:
        data = yaml.safe_load((ws / "course.yaml").read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise CourseError(f"course.yaml 파싱 실패: {e}")
    if not isinstance(data, dict):
        raise CourseError("course.yaml 이 매핑이 아닙니다")

    sv = data.get("schema_version")
    if sv != SCHEMA_VERSION:
        raise CourseError(
            f"schema_version={sv!r} 은 지원되지 않습니다 (지원: {SCHEMA_VERSION}). "
            "플러그인 CHANGELOG 의 마이그레이션 절차를 확인하세요"
        )

    videos = data.get("videos") or []
    if not isinstance(videos, list) or not videos:
        raise CourseError("videos: 최소 1개 영상 URL 이 필요합니다")
    for i, v in enumerate(videos, 1):
        if not isinstance(v, dict) or not v.get("url"):
            raise CourseError(f"videos[{i}]: url 항목이 없습니다")

    paths = data.get("paths") or {}
    resolved = {}
    for key, default in [
        ("sources", "sources/"),
        ("build", "build/"),
        ("docs", "docs/"),
        ("assets", "docs/assets/"),
    ]:
        raw = str(paths.get(key, default))
        p = Path(raw)
        resolved[key] = str(p if p.is_absolute() else (ws / p).resolve())
    data["paths"] = resolved

    data.setdefault("language", "ko")
    data.setdefault("content_type", "mixed")
    # talk: 부속 자료 없이 화자의 진행만으로 굴러가는 기술 콘텐츠 영상
    # (해설·분석·발표·인터뷰). 슬라이드 pdf 도 실습 노트북도 없어서 theory 의
    # slide_timeline 골격도, code 의 정본 코드도 쓸 수 없다.
    if data["content_type"] not in ("code", "theory", "mixed", "talk"):
        raise CourseError(f"content_type={data['content_type']!r} (code|theory|mixed|talk)")

    tr = _section(data, "transcript")
    tr.setdefault("source", "auto")
    tr.setdefault("whisper_model", "mlx-community/whisper-large-v3-turbo")
    # 나레이션이 없는 구간 (영상 뒤에 붙인 원본 풀버전, 음악, 긴 휴식).
    # whisper 는 이런 구간에서 같은 문구를 반복하는 환각 루프에 빠지고, 그 전사가
    # 하류로 흘러가면 근거 없는 노트가 만들어진다. 재전사해도 오디오가 그대로라
    # 결과도 그대로다 — 없는 내용이라고 선언하는 것이 유일하게 옳은 처리다.
    # 여기 선언한 구간은 품질 게이트·챕터·분할·verify 가 모두 없는 것으로 취급한다.
    try:
        tr["ignore_ranges"] = parse_time_ranges(tr.get("ignore_ranges") or [])
    except ValueError as e:
        raise CourseError(f"transcript.ignore_ranges: {e}")

    cap = _section(data, "capture")
    cap.setdefault("tool", "crv")
    cap.setdefault("min_gap_sec", 2)
    cap.setdefault("dedup", "phash")
    # 주기 샘플링(초): 타이핑 화면은 장면 전환이 없어 scenedetect 만으로는 코드 화면
    # 근거가 수십 분씩 비는다 — code/mixed 는 기본 30초, theory 는 끔(0).
    # 샘플 프레임의 중복은 phash 가 아니라 OCR 텍스트 유사도로 거른다 (ocr 단계).
    cap.setdefault("sample_every_sec", 30 if data["content_type"] in ("code", "mixed") else 0)  # theory·talk 는 장면 전환만
    cap.setdefault("ocr_dedup_ratio", 0.97)
    # frame_triage: auto — 상시 표시 텍스트(워터마크·UI)와 화면 자막을 걷어낸 뒤
    # 화면 고유 텍스트가 없는 프레임을 kind: footage 로 내려 열람 대상에서 뺀다.
    # off — 판정하지 않는다 (라벨이 거의 없는 다이어그램이 걸러질 때).
    # YAML 1.1 은 따옴표 없는 off/no 를 boolean False 로, on/yes 를 True 로 읽는다 —
    # 사용자가 `frame_triage: off` 라고 쓰는 것이 자연스러우므로 boolean 도 받는다.
    triage = cap.setdefault("frame_triage", "auto")
    if isinstance(triage, bool):
        triage = "auto" if triage else "off"
    cap["frame_triage"] = str(triage).lower()
    if cap["frame_triage"] not in ("auto", "off"):
        raise CourseError(f"capture.frame_triage={triage!r} (auto|off)")

    out = _section(data, "output")
    out.setdefault("split", "chapter")
    out.setdefault("max_chars_per_file", 60000)
    out.setdefault("filename", "{ch}-{nn}-{slug}.md")
    # index: auto(기본) — 챕터 문서가 2개 이상일 때만 docs/index.md 를 만든다. 문서가
    # 하나뿐인 강좌(짧은 콘텐츠 영상)에 목차 파일을 따로 두면 링크 하나짜리 페이지를
    # 한 번 더 거쳐야 한다. true/false 를 명시하면 그 값. 판정은 index_policy().
    idx = out.setdefault("index", "auto")
    if isinstance(idx, str) and idx.strip().lower() in ("auto", "true", "false"):
        idx = {"auto": "auto", "true": True, "false": False}[idx.strip().lower()]
    if idx != "auto" and not isinstance(idx, bool):
        raise CourseError(f"output.index={out['index']!r} (auto|true|false)")
    out["index"] = idx
    out.setdefault("toc_depth", 2)
    out.setdefault("frame_images", "diagrams")
    if out["split"] not in ("chapter", "section"):
        raise CourseError(f"output.split={out['split']!r} (chapter|section)")

    # 문서 본문 문체: polite(합니다체, 기본) | plain(한다체). 규칙의 정본은
    # skills/lecture2md/references/style.md — 본문을 쓰는 커맨드와 verify 가 읽는다.
    st = _section(data, "style")
    st.setdefault("register", "polite")
    st["register"] = str(st["register"]).strip().lower()
    if st["register"] not in REGISTERS:
        raise CourseError(f"style.register={st['register']!r} (polite|plain)")

    ver = _section(data, "verify")
    # notes_ratio 는 "요약으로 퇴화하지 않았는가" 의 하한이다. 강의 전사는 반복·
    # 군말이 많아 0.5~0.7 이 적정이지만, 대본이 있는 콘텐츠 영상(talk)은 전사
    # 자체가 이미 조밀해 같은 하한을 요구하면 전사 재작성밖에 답이 없다.
    # talk 상한 2.0: 화면을 산문으로 옮긴 서술·인라인 인용은 전사 밖 글자인데 기계로
    # 가를 수 없다. 화면 원문 블록을 뺀 뒤에도 실측 talk 문서 4개가 1.30~1.85 였다
    # (화면 정보 삭감 금지 규칙대로 쓴 문서). 상한은 "같은 말을 두 번 쓴" 수준만 잡는다.
    ver.setdefault("notes_ratio", [0.4, 2.0] if data["content_type"] == "talk"
                   else [0.5, 0.7])
    ver.setdefault("coverage_bucket_min", 5)
    # docs 에 허용할 원시 HTML 태그 (기본 없음). HTML 을 끈 뷰어에서는 허용한 태그도
    # 글자로 보인다 — 그 뷰어를 쓰지 않는 강좌만 `[details, summary]` 처럼 연다.
    tags = ver.get("allow_html_tags") or []
    if not isinstance(tags, list) or any(not isinstance(x, str) for x in tags):
        raise CourseError("verify.allow_html_tags: 태그 이름 목록이어야 합니다")
    ver["allow_html_tags"] = sorted({x.strip().lower() for x in tags if x.strip()})
    # 전사 품질 임계치 (whisper 반복 루프·침묵 환각 검출)
    ver.setdefault("transcript_min_chars_per_min", 60)
    ver.setdefault("transcript_min_uniqueness", 0.5)
    ver.setdefault("transcript_max_top_share", 0.2)

    al = _section(data, "align")
    al.setdefault("threshold", 0.55)

    mats = data.setdefault("materials", [])
    for i, m in enumerate(mats):
        if not isinstance(m, dict):
            raise CourseError(f"materials[{i}] 형식 오류")
        for req in ("kind", "path", "role"):
            if req not in m:
                raise CourseError(f"materials[{i}]: {req} 누락")
        if m["role"] not in ("reference", "fill", "asset"):
            raise CourseError(
                f"materials[{i}].role={m['role']!r} (reference|fill|asset)"
            )
        m.setdefault("map", "by_filename")
        if m["map"] not in ("by_toc", "by_filename", "manual"):
            raise CourseError(
                f"materials[{i}].map={m['map']!r} (by_toc|by_filename|manual)"
            )
        # blanks: detect(기본) — notebook/code 자료의 빈칸 셀을 기계 검출해
        #         role: reference 라도 빈칸이 있으면 fill 로 처리(선언보다 실측 우선)
        #         ignore — 의도된 빈 셀: 검출 생략, 선언 role 그대로
        m.setdefault("blanks", "detect")
        if m["blanks"] not in ("detect", "ignore"):
            raise CourseError(f"materials[{i}].blanks={m['blanks']!r} (detect|ignore)")

    # fill: 채운 완성본을 sources/ 원본 자리에 되돌려 쓸지.
    #   write_back: none(기본 — sources 불변) | in_place(원본을 backup 에 보존하고 완성본으로 교체,
    #               해시 스냅샷 갱신). 되돌리기: l2m.py write-back chN --restore
    fl = _section(data, "fill")
    fl.setdefault("write_back", "none")
    if fl["write_back"] not in ("none", "in_place"):
        raise CourseError(f"fill.write_back={fl['write_back']!r} (none|in_place)")
    bk = Path(str(fl.get("backup", "build/sources_original/")))
    fl["backup"] = str(bk if bk.is_absolute() else (ws / bk).resolve())

    data.setdefault("models", {})
    data.setdefault("chapters", "auto")
    chapter_settings(data["chapters"])   # 형식 검증 (해석은 chapters.py)
    # 이보다 짧은 챕터는 이웃에 흡수한다 (0 = 끔). YouTube 챕터 마크는 30초~몇 분
    # 단위라 그대로 두면 문장 몇 줄짜리 문서가 생긴다 — 강의 챕터(수십 분)와
    # 콘텐츠 영상의 챕터 마크는 같은 단위가 아니다. 흡수된 마크는 사라지지 않고
    # chapters.json 의 marks 로 남아 문서의 H2 골격이 된다.
    try:
        data["chapter_min_sec"] = int(data.get("chapter_min_sec") or 0)
    except (TypeError, ValueError):
        raise CourseError("chapter_min_sec: 정수(초)여야 합니다")
    if data["chapter_min_sec"] < 0:
        raise CourseError("chapter_min_sec: 0 이상이어야 합니다")

    gl = data.setdefault("domain_glossary", [])
    if not isinstance(gl, list) or any(not isinstance(x, str) for x in gl):
        raise CourseError("domain_glossary: 문자열 목록이어야 합니다")
    return data


# ── 글롭 (brace expansion 지원: *.{cpp,hpp}) ────────────────────────────

def expand_braces(pattern: str) -> list[str]:
    m = re.search(r"\{([^{}]*)\}", pattern)
    if not m:
        return [pattern]
    out = []
    for alt in m.group(1).split(","):
        out.extend(expand_braces(pattern[: m.start()] + alt + pattern[m.end():]))
    return out


def resolve_glob(ws: Path, pattern: str) -> list[Path]:
    files: set[Path] = set()
    for pat in expand_braces(pattern):
        p = Path(pat)
        if p.is_absolute():
            anchor = Path(p.anchor)
            files.update(f for f in anchor.glob(str(p.relative_to(anchor))) if f.is_file())
        else:
            files.update(f for f in ws.glob(pat) if f.is_file())
    return sorted(files)


# ── 자료 → 챕터 매핑 ────────────────────────────────────────────────────

CH_RE = re.compile(r"(?:^|[^a-z0-9])ch(?:apter)?[-_ ]?0*(\d+)", re.IGNORECASE)


def chapter_from_filename(path: Path) -> str | None:
    m = CH_RE.search(path.stem)
    return f"ch{int(m.group(1))}" if m else None


# ── 빈칸(스텁) 검출 — 선언(role)이 아니라 실측으로 fill 대상을 정한다 ─
#
# 강사가 영상에서 채워 넣는 "타이핑 따라하기" 노트북은 TODO 표식 없이
# `def f():` 시그니처만, 주석 한 줄만, 빈 셀, `foo(\n\n)` 같은 모양으로 비어
# 있다. 사람이 "완성본"이라 선언하면 fill-materials 가 통째로 스킵되고 스텁이
# 문서까지 그대로 흘러간다 — 그래서 판정은 기계가 하고, 선언은 힌트로만 쓴다.

BLANK_MARKER_RE = re.compile(
    r"TODO|FIXME|XXX|빈칸|여기에|작성하세요|작성하시오|채우세요|채워\s*보세요|채워\s*넣|"
    r"구현하세요|구현하시오|완성하세요|완성하시오|코드를 작성|fill in|your code here|"
    r"NotImplementedError|_{3,}|\?{3,}",
    re.IGNORECASE,
)
DEF_LINE_RE = re.compile(r"^(\s*)(?:async\s+)?(def|class)\s+\w[^\n]*:\s*(?:#.*)?$")
# `foo(\n\n)` · `return {\n\n}` · `[\n]` — 괄호만 열고 안이 빈 호출/리터럴
EMPTY_CALL_RE = re.compile(r"[\(\[{]\s*\n\s*[\)\]}]")
TRIPLE_QUOTES = ('"""', "'''")
# 빈칸 셀을 "영상 미등장" 으로 남길 때 붙이는 셀 태그 (metadata.tags) — 꼬리 빈 셀에만 허용
NO_VIDEO_TAG = "no-video"
# fill-materials 가 채운 셀에 남기는 근거 표식 (fill-audit · verify 가 기계 판독)
EVIDENCE_RE = re.compile(r"<!--\s*v=(\d+)\s+t=(\d+)\s*-->[^\n]*\[(화면|음성|자료)\]")
NOTE_NO_VIDEO_RE = re.compile(r"#\s*NOTE:\s*영상\s*미등장")
LITERAL_GUESS_RE = re.compile(r"⚠\s*문구\s*추정")
DEVIATION_RE = re.compile(r"⚠\s*영상과\s*다름")


def _indent(line: str) -> int:
    return len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip())


def _mask_magics(source: str) -> str:
    """`!pip` · `%matplotlib` 같은 IPython 매직을 주석으로 바꿔 ast 가 읽게 한다."""
    return "\n".join(("#" + ln if ln.lstrip().startswith(("!", "%")) else ln)
                     for ln in source.splitlines())


def _stub_defs(lines: list[str]) -> list[tuple[int, str]]:
    """본문이 없거나(구문 오류) docstring/pass/... 뿐인 def/class 를 찾는다.

    class 는 본문 자체가 없는 경우만 스텁으로 본다 (`class E(Exception): pass`
    는 완성 코드일 수 있다). def 는 pass/.../docstring-only 도 스텁이다.
    """
    out = []
    for i, line in enumerate(lines):
        m = DEF_LINE_RE.match(line)
        if not m:
            continue
        base = _indent(line)
        body = []
        for ln in lines[i + 1:]:
            if not ln.strip():
                continue
            if _indent(ln) <= base:
                break
            body.append(ln.strip())
        stmts = [b for b in body if not b.startswith("#")]
        had_doc = False
        if stmts and stmts[0][:3] in TRIPLE_QUOTES:
            had_doc = True
            q = stmts[0][:3]
            if len(stmts[0]) >= 6 and stmts[0].count(q) >= 2:
                stmts = stmts[1:]
            else:
                k = 1
                while k < len(stmts) and q not in stmts[k]:
                    k += 1
                stmts = stmts[k + 1:]
        if not stmts:
            out.append((i, "docstring-only" if had_doc else "def-only"))
        elif m.group(2) == "def" and all(st in ("pass", "...") for st in stmts):
            out.append((i, "pass-only"))
    return out


def _comment_slots(lines: list[str]) -> list[int]:
    """"타이핑 슬롯": 주석 한 줄이 **코드 없이** 끝나는 자리 (0-기반 줄 번호).

    강사 노트북은 `# 2. [Dynamic Interrupt]` 같은 단계 주석 아래를 비워 두고
    영상에서 채운다. 다음 비공백 줄이 주석/들여쓰기 해제/EOF 인 주석을 슬롯으로
    본다 — 들여쓰기 블록 안이면 빈 줄 0개여도(블록 끝 주석), 최상위면 빈 줄
    2개 이상일 때만 (섹션 주석 한 줄 뒤 바로 코드가 오는 정상 패턴은 제외).
    실측(5개 노트북 427셀): TP 11 / FP 0.
    """
    out = []
    n = len(lines)
    for i, ln in enumerate(lines):
        st = ln.strip()
        if not st.startswith("#"):
            continue
        ind = _indent(ln)
        j = i + 1
        blanks = 0
        while j < n and not lines[j].strip():
            blanks += 1
            j += 1
        if j >= n:
            nxt, nind = None, -1
        else:
            nxt, nind = lines[j].strip(), _indent(lines[j])
        is_comment = nxt is not None and nxt.startswith("#")
        ends_block = nxt is None or nind < ind
        if ind > 0:
            # 블록 안: 빈 줄을 두고 다음 주석/블록 끝이 오거나, 빈 줄 없이 블록이 끝남
            # (주석 두 줄이 붙어 있는 것은 여러 줄 주석이지 슬롯이 아니다)
            if (blanks >= 1 and (is_comment or ends_block)) or (blanks == 0 and ends_block):
                out.append(i)
        elif blanks >= 2 and (is_comment or nxt is None):
            out.append(i)
    return out


def classify_blank(source: str, python: bool = True) -> str | None:
    """코드 단위(셀/파일) 하나의 빈칸 종류. 완성 코드면 None.

    empty · comment-only · marker · def-only · docstring-only · pass-only ·
    syntax-error · comment-slot · empty-call
    """
    lines = source.splitlines()
    nonblank = [ln for ln in lines if ln.strip()]
    if not nonblank:
        return "empty"
    if all(ln.lstrip().startswith("#") for ln in nonblank):
        return "comment-only"
    for ln in nonblank:
        st = ln.strip()
        # 표식은 주석 줄이나 `___` 단독 줄에서만 — 프롬프트 문자열 속
        # "작성하세요" 같은 오탐을 막는다
        if st.startswith("#") and BLANK_MARKER_RE.search(st):
            return "marker"
        if re.fullmatch(r"_{3,}|\?{3,}", st):
            return "marker"
    if python:
        stubs = _stub_defs(lines)
        if stubs:
            return stubs[0][1]
        try:
            compile(_mask_magics(source), "<cell>", "exec")
        except SyntaxError:
            return "syntax-error"
        except (ValueError, TypeError):
            pass
        if _comment_slots(lines):
            return "comment-slot"
    if EMPTY_CALL_RE.search(source):
        return "empty-call"
    return None


# ── 의심 셀 (advisory): 빈칸은 아니지만 채워야 실행되는 셀 ─────────────

_NAME_DEF_RE = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+(\w+)|^\s*(\w+)\s*(?::[^=\n]*)?=[^=]", re.M)
_IMPORT_RE = re.compile(r"^\s*(?:from\s+\S+\s+)?import\s+(.+)$", re.M)


def _names_in_code(source: str) -> tuple[set[str], set[str], list[dict]]:
    """(정의 이름, 참조 이름, 함수별 {name, assigned, loaded, has_return}).

    구문 오류 셀은 정규식으로 def/class/import/대입 이름만 긁는다.
    """
    import ast

    defined: set[str] = set()
    loaded: set[str] = set()
    funcs: list[dict] = []
    try:
        tree = ast.parse(_mask_magics(source))
    except (SyntaxError, ValueError):
        for m in _NAME_DEF_RE.finditer(source):
            defined.add(m.group(1) or m.group(2))
        for m in _IMPORT_RE.finditer(source):
            for part in m.group(1).split(","):
                part = part.strip().split(" as ")
                defined.add((part[-1] if len(part) > 1 else part[0]).split(".")[0].strip("() "))
        return defined, loaded, funcs

    def args_of(node):
        a = node.args
        names = [x.arg for x in a.args + a.kwonlyargs + a.posonlyargs]
        if a.vararg:
            names.append(a.vararg.arg)
        if a.kwarg:
            names.append(a.kwarg.arg)
        return names

    class V(ast.NodeVisitor):
        def __init__(self):
            self.stack: list[dict] = []

        def visit_Name(self, node):
            if isinstance(node.ctx, ast.Load):
                loaded.add(node.id)
                for f in self.stack:
                    f["loaded"].add(node.id)
            else:
                defined.add(node.id)
                if self.stack:
                    self.stack[-1]["assigned"].add(node.id)

        def visit_FunctionDef(self, node):
            defined.add(node.name)
            f = {"name": node.name, "assigned": set(), "loaded": set(), "has_return": False,
                 "line": node.lineno}
            for x in args_of(node):
                defined.add(x)
                f["assigned"].add(x)
            self.stack.append(f)
            self.generic_visit(node)
            self.stack.pop()
            funcs.append(f)

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Return(self, node):
            if self.stack:
                self.stack[-1]["has_return"] = True
            self.generic_visit(node)

        def visit_Lambda(self, node):
            for x in args_of(node):
                defined.add(x)
            self.generic_visit(node)

        def visit_ClassDef(self, node):
            defined.add(node.name)
            self.generic_visit(node)

        def visit_Import(self, node):
            for a in node.names:
                defined.add((a.asname or a.name).split(".")[0])

        def visit_ImportFrom(self, node):
            for a in node.names:
                defined.add(a.asname or a.name)

        def visit_ExceptHandler(self, node):
            if node.name:
                defined.add(node.name)
            self.generic_visit(node)

    V().visit(tree)
    loaded_in_func = set().union(*(f["loaded"] for f in funcs)) if funcs else set()
    funcs.append({"name": None, "assigned": set(), "loaded": loaded_in_func, "has_return": True,
                  "line": 0, "_scope": True})
    return defined, loaded, funcs


def _builtin_names() -> set[str]:
    import builtins

    return set(dir(builtins)) | {"display", "get_ipython", "__name__", "__file__"}


def detect_suspects(cells: list[str], blank_idx: set[int]) -> list[dict]:
    """빈칸으로 잡히지 않았지만 채워야 실행되는 셀 (advisory — 판단은 fill 이).

    - undefined-name: 참조하지만 노트북 어디에서도 정의되지 않고, 어느 빈칸 셀의
      주석에도 등장하지 않는 이름 (빈칸 셀이 정의할 이름은 제외)
    - unused-local: return 이 없는 함수 안에서 대입만 하고 한 번도 읽지 않는
      지역 이름 (`prompt = ...` 로 끝나고 LLM 호출이 빠진 노드 함수)
    """
    builtins_ = _builtin_names()
    per = [_names_in_code(c) for c in cells]
    defined_anywhere: set[str] = set().union(*(d for d, _, _ in per)) if per else set()
    blank_text = "\n".join(cells[i] for i in blank_idx if i < len(cells))
    out = []
    for i, (defined, loaded, funcs) in enumerate(per):
        if i in blank_idx:
            continue
        in_func = next((f["loaded"] for f in funcs if f.get("_scope")), set())
        # 직전 3개 코드 셀 안에 빈칸이 있으면, 모듈 수준 참조는 그 빈칸이 정의할
        # 이름일 가능성이 높다 (`history = ...` 를 채울 빈 셀 다음의 `history` 표시 셀)
        near_blank = any(j in blank_idx for j in range(max(0, i - 3), i))
        undefined = sorted(
            n for n in loaded
            if n not in builtins_ and n not in defined_anywhere
            and not re.search(rf"\b{re.escape(n)}\b", blank_text)
            and (n in in_func or not near_blank)
        )
        if undefined:
            out.append({"cell": i, "kind": "undefined-name", "names": undefined})
        for f in funcs:
            if f.get("_scope"):
                continue
            unused = sorted(n for n in f["assigned"] - f["loaded"] if not n.startswith("_"))
            if not f["has_return"] and unused:
                out.append({"cell": i, "kind": "unused-local", "func": f["name"], "names": unused})
    return out


def undefined_names(cells: list[str]) -> list[dict]:
    """채운 노트북의 실행 가능성 게이트: 노트북 어디에서도 정의되지 않은 참조 이름.

    순서는 따지지 않는다(강사가 셀을 오가며 실행하므로) — "어디에도 없음" 만 잡는다.
    """
    builtins_ = _builtin_names()
    per = [_names_in_code(c) for c in cells]
    defined_anywhere: set[str] = set().union(*(d for d, _, _ in per)) if per else set()
    out = []
    for i, (_, loaded, _) in enumerate(per):
        names = sorted(n for n in loaded if n not in builtins_ and n not in defined_anywhere)
        if names:
            out.append({"cell": i, "names": names})
    return out


def notebook_code_cells(path: Path) -> list[tuple[int, str, dict]]:
    """(셀 인덱스, 소스, 셀 dict) — code 셀만."""
    nb = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for i, c in enumerate(nb.get("cells") or []):
        if c.get("cell_type") != "code":
            continue
        src = c.get("source") or ""
        if isinstance(src, list):
            src = "".join(src)
        out.append((i, src, c))
    return out


def syntax_errors(cells: list[tuple[int, str]]) -> list[dict]:
    out = []
    for i, src in cells:
        try:
            compile(_mask_magics(src), f"<cell {i}>", "exec")
        except SyntaxError as e:
            out.append({"cell": i, "error": f"{e.msg} (line {e.lineno})"})
        except (ValueError, TypeError):
            pass
    return out


def detect_blanks(path: Path, kind: str | None = None) -> dict:
    """notebook(ipynb) / code 파일의 빈칸 단위를 센다.

    반환: {file, kind, units, blanks, items: [{cell, kind, head, trailing?, slots?}],
           suspects: [{cell, kind, names, func?}], no_video: [cell...]}
    cell 은 nbformat cells 배열의 0-기반 인덱스 (코드 파일은 0 하나).

    - `trailing`: markdown 헤더(또는 노트북 끝) 직전의 빈 셀. 강사가 채우는 자리가
      아니라 스크래치 셀일 수 있어 fill 은 근거가 없으면 `no-video` 태그를
      달아 비워 둘 수 있다 — 태그가 붙은 꼬리 빈 셀은 blanks 에서 제외(no_video).
    - `suspects`: 빈칸은 아니지만 미정의 이름·미사용 지역변수로 보아 채워야
      실행되는 셀 후보. blanks 에 세지 않는다 — fill 이 확인하고 판단.
    """
    path = Path(path)
    kind = kind or ("notebook" if path.suffix.lower() == ".ipynb" else "code")
    items = []
    suspects: list[dict] = []
    no_video: list[int] = []
    if kind == "notebook":
        nb = json.loads(path.read_text(encoding="utf-8"))
        cells = nb.get("cells") or []
        lang = ((nb.get("metadata") or {}).get("kernelspec") or {}).get("language", "python")
        python = str(lang).lower().startswith("py")
        units = 0
        code_src: list[str] = []
        code_idx: list[int] = []
        for i, c in enumerate(cells):
            if c.get("cell_type") != "code":
                continue
            units += 1
            src = c.get("source") or ""
            if isinstance(src, list):
                src = "".join(src)
            code_src.append(src)
            code_idx.append(i)
            k = classify_blank(src, python)
            if not k:
                continue
            nxt = cells[i + 1].get("cell_type") if i + 1 < len(cells) else None
            trailing = k == "empty" and nxt in (None, "markdown")
            tags = ((c.get("metadata") or {}).get("tags") or [])
            if trailing and NO_VIDEO_TAG in tags:
                no_video.append(i)
                continue
            head = next((ln.strip() for ln in src.splitlines() if ln.strip()), "")
            item = {"cell": i, "kind": k, "head": head[:80]}
            if trailing:
                item["trailing"] = True
            if k == "comment-slot":
                lines = src.splitlines()
                item["slots"] = [lines[j].strip()[:60] for j in _comment_slots(lines)][:4]
            items.append(item)
        if python:
            blank_pos = {code_idx.index(it["cell"]) for it in items}
            for s in detect_suspects(code_src, blank_pos):
                s["cell"] = code_idx[s["cell"]]
                suspects.append(s)
    else:
        text = path.read_text(encoding="utf-8", errors="replace")
        units = 1
        python = path.suffix.lower() in (".py", ".pyw", "")
        k = classify_blank(text, python=python)
        if k:
            head = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
            items.append({"cell": 0, "kind": k, "head": head[:80]})
        elif python:
            suspects = detect_suspects([text], set())
    return {"file": str(path), "kind": kind, "units": units,
            "blanks": len(items), "items": items,
            "suspects": suspects, "no_video": no_video}


def resolve_materials(ws: Path, course: dict, ch: str | None, role: str | None) -> list[dict]:
    """자료 글롭 해석 + 챕터 매핑 + **유효 role** 판정.

    entry.role 은 유효 role — 선언이 reference 라도 notebook/code 에서 빈칸이
    검출되면 fill 이다 (blanks: ignore 로 끄지 않는 한). 선언값은 declared_role.
    --role 필터도 유효 role 기준이라 ingest 는 빈칸 자료를 건드리지 않고
    fill-materials 가 가져간다.
    """
    out = []
    for m in course["materials"]:
        for f in resolve_glob(ws, m["path"]):
            chapter: str | None
            if m["map"] == "by_filename":
                chapter = chapter_from_filename(f)
            elif m["map"] == "manual":
                chapter = None
                rel = f.relative_to(ws).as_posix() if f.is_relative_to(ws) else f.as_posix()
                for ch_key, globs in (m.get("chapter_map") or {}).items():
                    for g in globs:
                        pats = expand_braces(g if "/" in g else f"**/{g}")
                        if any(f.match(p) or Path(rel).match(p) for p in pats):
                            chapter = ch_key
                            break
                    if chapter:
                        break
            else:  # by_toc — 페이지↔타임라인 정렬(slide_timeline)로 하류에서 확정
                chapter = None

            declared = m["role"]
            effective = declared
            blanks: int | None = None
            blank_cells: list[int] = []
            suspect_cells: list[int] = []
            if (m["kind"] in ("notebook", "code") and declared in ("reference", "fill")
                    and m.get("blanks", "detect") != "ignore"):
                try:
                    rep = detect_blanks(f, m["kind"])
                    blanks = rep["blanks"]
                    blank_cells = [it["cell"] for it in rep["items"]]
                    suspect_cells = sorted({s["cell"] for s in rep["suspects"]})
                except (OSError, ValueError, UnicodeDecodeError):
                    blanks = None  # 읽기/파싱 불가 → 선언 role 유지
                if blanks is not None:
                    # 대칭 규칙: 빈칸이 있으면 fill, 없으면 reference — 선언은 힌트.
                    # (write-back 으로 완성된 노트북은 다음 실행에서 reference 가 된다)
                    effective = "fill" if blanks else "reference"
            if role and effective != role:
                continue
            entry = {
                "kind": m["kind"],
                "role": effective,
                "declared_role": declared,
                "blanks": blanks,
                "blank_cells": blank_cells,
                "suspect_cells": suspect_cells,
                "map": m["map"],
                "file": str(f),
                "chapter": chapter,
            }
            if ch is None or chapter == ch or (chapter is None and m["map"] == "by_toc"):
                out.append(entry)
    return out


def promoted_materials(entries: list[dict]) -> list[dict]:
    """선언은 reference 인데 빈칸 검출로 fill 이 된 자료."""
    return [e for e in entries if e["role"] == "fill" and e["declared_role"] == "reference"]


def demoted_materials(entries: list[dict]) -> list[dict]:
    """선언은 fill 인데 빈칸이 없어 reference 가 된 자료 (완성본·write-back 된 노트북)."""
    return [e for e in entries if e["role"] == "reference" and e["declared_role"] == "fill"]


def notice_promotions(entries: list[dict]):
    for e in promoted_materials(entries):
        print(f"[l2m] notice: {e['file']}: role: reference 로 선언됐지만 빈칸 셀 "
              f"{e['blanks']}개 검출 (cells {e['blank_cells'][:8]}"
              f"{'…' if len(e['blank_cells']) > 8 else ''}) → fill 로 처리. "
              f"의도된 빈 셀이면 course.yaml 해당 materials 항목에 `blanks: ignore`",
              file=sys.stderr)
    for e in demoted_materials(entries):
        print(f"[l2m] notice: {e['file']}: role: fill 로 선언됐지만 빈칸 셀 0 → reference 로 "
              f"처리 (완성본 또는 write-back 됨). 다시 채우려면 write-back --restore",
              file=sys.stderr)


# ── docs 파일 / 커맨드 산출물 검사 (verify_checks · run_batch 공용) ────

def doc_files(course: dict, ch: str) -> list[Path]:
    docs = Path(course["paths"]["docs"])
    pattern = course["output"]["filename"]
    glob = (pattern.replace("{ch}", ch).replace("{nn}", "[0-9]*")
                   .replace("{slug}", "*").replace("{{", "{").replace("}}", "}"))
    return sorted(docs.glob(glob))


def chapter_ids(course: dict) -> list[str] | None:
    """확정된 챕터 id 목록 (build/chapters.json) — 없으면 None."""
    cp = Path(course["paths"]["build"]) / "chapters.json"
    try:
        return [c["id"] for c in json.loads(cp.read_text(encoding="utf-8"))["chapters"]]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def index_policy(course: dict) -> dict:
    """docs/index.md 를 만들지 — merge 와 verify 가 공유하는 판정.

    output.index 가 true/false 면 그 값. auto 면 챕터 문서가 2개 이상일 때만:
    챕터가 2개 이상이거나(아직 merge 안 된 챕터도 문서가 될 것이므로), 이미 만들어진
    챕터 문서가 2개 이상(한 챕터가 크기로 분할)일 때.
    """
    mode = course["output"].get("index", "auto")
    ids = chapter_ids(course)
    if ids:
        docs = sorted({f for ch in ids for f in doc_files(course, ch)})
    else:
        docs = doc_files(course, "ch*")
    res = {"mode": "explicit" if isinstance(mode, bool) else "auto",
           "chapters": len(ids) if ids is not None else None,
           "docs": [f.name for f in docs]}
    if isinstance(mode, bool):
        res["index"] = mode
    else:
        res["index"] = len(ids or []) >= 2 or len(docs) >= 2
    return res


def stage_check(ws: Path, course: dict, ch: str, cmd: str) -> dict:
    """커맨드가 남겨야 할 산출물이 있는지 — 프로세스 exit 0 만으로는 완료를 알 수 없다.

    커맨드가 "중단 — 선행 단계 누락" 같은 보고만 하고 정상 종료해도 배치가
    완료로 기록하면 재실행 때 영원히 스킵된다. 배치는 이 검사를 통과해야 mark 한다.
    """
    build = Path(course["paths"]["build"]) / ch
    missing: list[str] = []
    mats = resolve_materials(ws, course, ch, None)
    in_ch = [m for m in mats if m["chapter"] == ch or (m["chapter"] is None and m["map"] == "by_toc")]
    if cmd == "ingest":
        refs = [m for m in in_ch if m["role"] == "reference"]
        if refs and not list((build / "ingested").glob("*.md")):
            missing.append(f"ingested/*.md (reference 자료 {len(refs)}개)")
    elif cmd == "fill-materials":
        fills = [m for m in in_ch if m["role"] == "fill" and m["chapter"] == ch]
        if fills:
            filled = sorted(build.glob("practice_filled*"))
            if not filled:
                missing.append(f"practice_filled.* (fill 자료 {len(fills)}개)")
            # 파일명은 NFC 로 비교 — macOS 원본(NFD)과 ingest 산출(NFC)이 다르다
            ingested_names = {unicodedata.normalize("NFC", f.name)
                              for f in (build / "ingested").glob("*.md")}
            for m in fills:
                stem = unicodedata.normalize("NFC", Path(m["file"]).stem)
                if not any(f"{k}-{stem}.md" in ingested_names for k in ("notebook", "code")):
                    missing.append(f"ingested/notebook-{stem}.md")
            for f in filled:
                if f.suffix.lower() in (".ipynb", ".py"):
                    try:
                        rep = detect_blanks(f)
                    except (OSError, ValueError):
                        continue
                    if rep["blanks"]:
                        missing.append(f"{f.name}: 잔여 빈칸 {rep['blanks']}개 "
                                       f"(cells {[i['cell'] for i in rep['items']][:8]})")
    elif cmd == "make-notes":
        if not (build / "notes.md").exists():
            missing.append("notes.md")
        mp = build / "manifest.json"
        try:
            if not json.loads(mp.read_text(encoding="utf-8")).get("sections"):
                missing.append("manifest.sections (sections-sync 미실행)")
        except (OSError, ValueError):
            missing.append("manifest.json")
    elif cmd == "merge":
        if not doc_files(course, ch):
            missing.append(f"docs/{ch}-*.md")
    elif cmd == "verify":
        if not (Path(course["paths"]["build"]) / "logs" / f"verify-{ch}.json").exists():
            missing.append(f"logs/verify-{ch}.json")
    else:
        raise CourseError(f"stage-check: 알 수 없는 커맨드 {cmd!r}")
    return {"ch": ch, "cmd": cmd, "ok": not missing, "missing": missing}


# ── 지문 / 해시 (증분 처리, 원본 불변 검사) ─────────────────────────────

def iter_files(path: Path):
    if path.is_file():
        yield path
    elif path.is_dir():
        for f in sorted(path.rglob("*")):
            if f.is_file() and not f.name.startswith("."):
                yield f


def fingerprint(paths: list[Path]) -> str:
    """대용량 미디어도 빠르게: 내용 대신 (경로, 크기, mtime) 지문."""
    h = hashlib.sha256()
    for p in paths:
        for f in iter_files(p):
            st = f.stat()
            h.update(f"{f}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    return f"fp:sha256:{h.hexdigest()[:24]}"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ── 무시 구간 (나레이션 없는 영상 구간) ────────────────────────────────
#
# transcript.ignore_ranges: [[시작초, 끝초], ...] — 끝초 null 이면 영상 끝까지.
# transcript_qa / chapters / split_transcript / verify_checks 가 공유한다.

RANGE_OPEN = 10 ** 9  # 끝초 생략 = 영상 끝까지


def merge_ranges(spans: list) -> list[list[int]]:
    """겹치거나 맞닿은 구간을 병합해 정렬된 목록으로."""
    out: list[list[int]] = []
    for a, b in sorted((int(x), int(y)) for x, y in spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def parse_time_ranges(raw) -> list[list[int]]:
    """[[시작초, 끝초], ...] 검증 + 정규화. 끝초 null/생략 = 영상 끝까지."""
    if not isinstance(raw, list):
        raise ValueError("[[시작초, 끝초], ...] 목록이어야 합니다")
    spans = []
    for i, item in enumerate(raw):
        if isinstance(item, dict):
            item = [item.get("start"), item.get("end")]
        if isinstance(item, (int, float)) or not isinstance(item, (list, tuple)):
            raise ValueError(f"[{i}] [시작초, 끝초] 형식이어야 합니다 (받은 값: {item!r})")
        if len(item) == 1:
            item = [item[0], None]
        if len(item) != 2:
            raise ValueError(f"[{i}] 항목은 원소 2개([시작초, 끝초])여야 합니다")
        try:
            a = int(item[0])
            b = RANGE_OPEN if item[1] is None else int(item[1])
        except (TypeError, ValueError):
            raise ValueError(f"[{i}] 초는 정수여야 합니다 (받은 값: {item!r})")
        if a < 0 or b <= a:
            raise ValueError(f"[{i}] 0 <= 시작 < 끝 이어야 합니다 (받은 값: [{a}, {item[1]}])")
        spans.append([a, b])
    return merge_ranges(spans)


def ignore_ranges(course: dict) -> list[list[int]]:
    return (course.get("transcript") or {}).get("ignore_ranges") or []


def in_ranges(t: int, ranges: list) -> bool:
    return any(a <= t < b for a, b in ranges)


def ranges_overlap(t0: int, t1: int, ranges: list) -> int:
    """[t0, t1) 중 무시 구간에 덮인 초."""
    return sum(max(0, min(t1, b) - max(t0, a)) for a, b in ranges)


def effective_span(t0: int, t1: int, ranges: list) -> int:
    """[t0, t1) 에서 무시 구간을 뺀 실제 내용 길이(초)."""
    return max(0, (t1 - t0) - ranges_overlap(t0, t1, ranges))


def clip_span(t0: int, t1: int, ranges: list) -> tuple[int, int] | None:
    """구간의 앞뒤에 걸친 무시 구간을 잘라낸다. 전부 무시면 None."""
    for a, b in ranges:
        if a <= t0 < b:
            t0 = min(b, t1)
        if a < t1 <= b:
            t1 = max(a, t0)
    return (t0, t1) if t1 > t0 else None


def drop_ignored(entries: list[tuple[int, str]], ranges: list) -> list[tuple[int, str]]:
    return [(t, x) for t, x in entries if not in_ranges(t, ranges)] if ranges else entries


# ── 챕터 마크 병합 (chapters.py) ────────────────────────────────────────
#
# 강의 챕터는 수십 분 단위지만 콘텐츠 영상의 YouTube 챕터 마크는 30초~몇 분
# 단위다. 그대로 문서로 쪼개면 문장 몇 줄짜리 파일이 생기고 prev/next 를 오가는
# 독서가 된다. chapter_min_sec 미만은 이웃에 흡수하되, 흡수된 마크는 버리지 않고
# marks 로 남겨 문서 안의 H2 골격으로 쓴다.


def chapter_settings(chapters) -> tuple[list[dict] | None, list[str | None] | None]:
    """course.yaml `chapters:` → (수동 경계, 제목 고정).

    auto (기본)              → (None, None)
    [{title, t_start}, …]    → 경계·제목 모두 수동 — 최우선 (자동 출처를 보지 않는다)
    [{title}, …]  (t_start 없음) → 경계는 자동(YouTube 챕터·확정 제안·흡수 결과),
                               제목만 확정된 챕터 순서대로 덮어쓴다. title 을 비우면(~)
                               그 챕터는 자동 제목. chapters 단계가 다시 돌아도 유지된다.
    """
    if chapters is None or chapters == [] or (
            isinstance(chapters, str) and chapters.strip().lower() == "auto"):
        return None, None
    form = ("chapters: auto, [{title, t_start}, …](수동 경계) 또는 "
            "[{title}, …](경계는 자동, 제목만 고정) 이어야 합니다")
    if not isinstance(chapters, list) or not all(isinstance(c, dict) for c in chapters):
        raise CourseError(form)
    has_t = [c.get("t_start") is not None for c in chapters]
    if all(has_t):
        bounds = []
        for i, c in enumerate(chapters):
            title = str(c.get("title") or "").strip()
            if not title:
                raise CourseError(f"chapters[{i}]: title 누락 — {form}")
            try:
                t = int(c["t_start"])
            except (TypeError, ValueError):
                raise CourseError(f"chapters[{i}].t_start: 정수(초)여야 합니다 (받은 값: {c['t_start']!r})")
            bounds.append({"title": title, "t_start": t})
        return bounds, None
    if any(has_t):
        raise CourseError("chapters: t_start 를 모든 항목에 주거나(수동 경계) 모두 빼야(제목만 "
                          "고정) 합니다 — 섞으면 어느 쪽인지 정할 수 없습니다")
    titles = []
    for i, c in enumerate(chapters):
        extra = sorted(set(c) - {"title", "t_start"})
        if extra:
            raise CourseError(f"chapters[{i}]: 제목만 고정하는 목록은 title 만 받습니다 "
                              f"(받은 키: {extra}) — {form}")
        t = c.get("title")
        titles.append(str(t).strip() if t is not None and str(t).strip() else None)
    return None, titles


def chapter_marks(ch: dict) -> list[dict]:
    """챕터의 마크 목록 — 없으면 챕터 자신이 유일한 마크."""
    marks = ch.get("marks") or [{"title": ch["title"], "t": ch["t_start"]}]
    return [m for m in marks if ch["t_start"] <= m["t"] < ch["t_end"]] or \
        [{"title": ch["title"], "t": ch["t_start"]}]


# 문서 제목이 될 수 없는 마크 제목 — 영상의 어느 자리인지만 말하고 무엇을 다루는지는
# 말하지 않는다. 번호·문장부호·공백·대소문자를 걷어낸 뒤 통째로 같을 때만 해당한다
# ("인트로: 왜 X 인가" 는 내용이 있으므로 후보로 남는다).
GENERIC_MARK_TITLES = frozenset({
    "오프닝", "인트로", "도입", "시작", "들어가며", "들어가기", "인사", "소개",
    "아웃트로", "마무리", "엔딩", "클로징", "맺음말", "맺음", "끝", "정리", "요약",
    "opening", "intro", "introduction", "outro", "ending", "end", "closing",
    "wrapup", "recap", "summary",
})


def is_generic_title(title: str) -> bool:
    t = unicodedata.normalize("NFC", str(title)).lower()
    t = re.sub(r"^\s*(?:\d+(?::\d+)*[.):]?|part\s*\d+|#\d+)\s*", "", t)  # "1.", "0:00", "Part 1"
    return re.sub(r"[\W_]+", "", t) in GENERIC_MARK_TITLES


def pick_chapter_title(pieces: list[dict]) -> str:
    """흡수로 합쳐진 챕터의 제목 — 원래 조각 하나하나의 길이로 고른다.

    pieces = [{title, span}] (병합 전 조각, 시간순). 일반 제목(GENERIC_MARK_TITLES)을
    뺀 조각 중 가장 긴 것, 다 빠지면 전체 중 가장 긴 것. 길이가 같으면 앞 조각.
    누적 길이로 비교하면 흡수를 거듭한 첫 조각이 늘 이겨서 첫 마크("오프닝")가
    12분짜리 문서의 제목이 된다(실측 사고).
    """
    pool = [p for p in pieces if not is_generic_title(p["title"])] or pieces
    return max(pool, key=lambda p: p["span"])["title"]


def merge_short_chapters(chapters: list[dict], min_sec: int) -> list[dict]:
    """min_sec 미만 챕터를 이웃(앞 우선)에 흡수한다.

    합쳐진 챕터의 제목은 pick_chapter_title — 흡수에 참여한 원래 조각 중 가장 긴
    것의 제목(일반 제목 제외). 흡수되지 않은 챕터는 제목을 그대로 둔다.
    """
    out = [dict(c, marks=chapter_marks(c),
                _pieces=[{"title": c["title"], "span": c["t_end"] - c["t_start"]}])
           for c in chapters]
    while min_sec > 0 and len(out) > 1:
        short = next((i for i, c in enumerate(out)
                      if c["t_end"] - c["t_start"] < min_sec), None)
        if short is None:
            break
        j = short - 1 if short > 0 else short + 1
        lo, hi = min(short, j), max(short, j)
        a, b = out[lo], out[hi]
        pieces = a["_pieces"] + b["_pieces"]
        out[lo] = {
            "title": pick_chapter_title(pieces),
            "t_start": a["t_start"],
            "t_end": b["t_end"],
            "marks": sorted(a["marks"] + b["marks"], key=lambda m: m["t"]),
            "_pieces": pieces,
        }
        del out[hi]
    for c in out:
        del c["_pieces"]
    return out


# ── 노트 분량 (verify_checks.py · l2m.py notes-ratio 공용) ───────────────
#
# notes_ratio 는 "본문이 요약으로 퇴화하지 않았는가" 의 신호다. 스킬이 요구하는
# 마크업(기계 앵커·▶ 링크·출처 주석·이미지 줄·표 구분선)까지 글자로 세면, 근거를
# 성실히 단 노트일수록 상한에 먼저 닿는다. 실측 20분 영상: 마크업이 노트의 21%라
# 본문 비율은 0.60 인데 전체 비율은 0.75 로 찍혔고, make-notes 가 이를 맞추려
# 본문을 1~9자씩 깎는 Edit 를 30여 번 반복해 비용 대부분을 썼다.

_MARKUP_PATTERNS = [
    (re.compile(r"^\[//\]: # .*$", re.M), ""),                     # 숨김 주석 (출처·앵커)
    (re.compile(r"<!--.*?-->", re.S), ""),                        # 레거시 앵커·출처 주석
    (re.compile(r"^<a id=\"[^\"]*\"></a>\s*$", re.M), ""),          # 레거시 merge 앵커
    (re.compile(r"^\[▶[^\]]*\]\([^)]*\)\s*$", re.M), ""),          # ▶ 링크 줄
    (re.compile(r"\[▶[^\]]*\]\([^)]*\)"), ""),                      # 문장 속 ▶ 링크
    (re.compile(r"!\[([^\]]*)\]\([^)]*\)"), r"\1"),                 # 이미지 → 캡션만
    (re.compile(r"^\|[\s:|-]+\|\s*$", re.M), ""),                    # 표 구분선
]


def notes_prose(text: str) -> str:
    """노트에서 마크업을 걷어낸 본문 (이미지 캡션·표 내용은 남긴다)."""
    for pat, rep in _MARKUP_PATTERNS:
        text = pat.sub(rep, text)
    return text


# talk 의 화면 원문 — 전사에서 오지 않은 글자는 "전사 대비 분량" 에 넣지 않는다.
#
# 부속 자료 없는 콘텐츠 영상은 화면이 곧 자료다. 화면 정보는 깎지 않는 것이 규칙이라
# SKILL.md 영문 인용·라벨 표·폴더 목록·터미널 화면이 그대로 노트에 실리고, 그만큼
# 당시 상한(0.75)을 구조적으로 넘었다(실측 mattpocock-skills 2.12·2.71). 무엇이 화면 원문인지는
# 블록 종류만으로 정할 수 없다 — `[//]: # (src: frame …)` 는 원문 인용 뒤에도, 음성과
# 화면을 LLM 이 정리한 핵심 사실 표(talk.md) 뒤에도, 🎙 화자 해석 뒤에도 붙는다. 그래서
# 출처가 가리키는 프레임의 OCR 과 줄 단위로 대조한다: 원문 인용 줄은 OCR 단어와
# 0.91~1.00 겹치고, 정리 표 행은 0.55~0.72, 🎙 블록은 0.17~0.30 이었다(실측 3개 문서).
# 강의(code/theory/mixed)의 범위 0.5~0.7 은 노트북 코드를 센 채로 실측해 정한 값이라
# 측정을 바꾸지 않는다 — 코드 블록만 빼도 강의 노트 대부분이 하한 밑으로 내려간다.

SCREEN_MATCH_MIN = 0.8       # 줄의 단어(글자 수 가중) 중 프레임 OCR 에 있는 비율
SCREEN_FRAME_TOL_SEC = 2     # 출처 t 와 manifest 프레임 t 의 허용 오차
_SRC_FRAME_RE = re.compile(r"src:\s*frame\s+v=\d+\s+t=(\d+)")
_FENCE_OPEN_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
_WORD_RE = re.compile(r"[^\W_]+")


def _words(text: str) -> list[str]:
    return _WORD_RE.findall(unicodedata.normalize("NFC", text).lower())


def _is_note_line(line: str) -> bool:
    s = line.lstrip()
    return s.startswith("[//]: #") or s.startswith("<!--")


def _md_blocks(lines: list[str]) -> list[tuple[str, list[int]]]:
    """빈 줄로 나뉜 블록 [(종류, 줄 번호)]. 종류: fence·note·list·table·quote·text."""
    blocks, i, n = [], 0, len(lines)
    while i < n:
        m = _FENCE_OPEN_RE.match(lines[i])
        if m:
            j = i + 1
            while j < n and not lines[j].lstrip().startswith(m.group(1)):
                j += 1
            blocks.append(("fence", list(range(i, min(j, n - 1) + 1))))
            i = j + 1
            continue
        if not lines[i].strip():
            i += 1
            continue
        j = i
        while j < n and lines[j].strip() and not _FENCE_OPEN_RE.match(lines[j]):
            j += 1
        body = [k for k in range(i, j) if not _is_note_line(lines[k])]
        notes = [k for k in range(i, j) if _is_note_line(lines[k])]
        if body:
            first = lines[body[0]].lstrip()
            kind = ("table" if first.startswith("|") else "quote" if first.startswith(">")
                    else "list" if _LIST_ITEM_RE.match(lines[body[0]]) else "text")
            blocks.append((kind, body))
        if notes:   # 블록에 빈 줄 없이 붙은 출처 줄도 그 블록의 출처로 읽는다
            blocks.append(("note", notes))
        i = j
    return blocks


def screen_verbatim_lines(lines: list[str], ocr_words) -> set[int]:
    """talk 노트에서 화면 원문인 줄 번호.

    - 코드 펜스 전체 (talk 에는 노트북·샘플 코드가 없다 — 터미널·파일 화면의 전사)
    - 목록·표·인용 블록의 줄 중, 블록 뒤 `[//]: # (src: frame v=N t=N)` 가 가리키는 프레임
      OCR 단어와 SCREEN_MATCH_MIN 이상 겹치는 줄. 빈 줄로 나뉜 같은 종류 블록이 이어지면
      (느슨한 목록) 마지막 블록 뒤의 출처를 함께 쓴다.
    ocr_words(ts) → 그 프레임들의 OCR 단어 집합 (없으면 빈 집합 — 대조하지 않는다).
    """
    blocks = _md_blocks(lines)
    out: set[int] = set()
    i = 0
    while i < len(blocks):
        kind, idx = blocks[i]
        if kind == "fence":
            out.update(idx)
        if kind not in ("list", "table", "quote"):
            i += 1
            continue
        group = list(idx)
        j = i + 1
        while j < len(blocks) and blocks[j][0] == kind:
            group += blocks[j][1]
            j += 1
        ts = []
        while j < len(blocks) and blocks[j][0] == "note":
            ts += [int(t) for k in blocks[j][1] for t in _SRC_FRAME_RE.findall(lines[k])]
            j += 1
        vocab = ocr_words(ts) if ts else set()
        if vocab:
            for k in group:
                words = _words(notes_prose(lines[k]))
                total = sum(len(w) for w in words)
                if total and sum(len(w) for w in words if w in vocab) / total >= SCREEN_MATCH_MIN:
                    out.add(k)
        i = j
    return out


def frame_ocr_lookup(build_ch: Path, frames: list[dict]):
    """출처 t 목록 → manifest 프레임 OCR 단어 집합 (가장 가까운 프레임, ±허용 오차)."""
    cache: dict[int, set[str]] = {}

    def words_at(t: int) -> set[str]:
        if t not in cache:
            near = min(frames, key=lambda f: abs(f["t"] - t), default=None)
            p = build_ch / near["ocr"] if near and near.get("ocr") and \
                abs(near["t"] - t) <= SCREEN_FRAME_TOL_SEC else None
            cache[t] = set(_words(p.read_text(encoding="utf-8"))) if p and p.exists() else set()
        return cache[t]

    return lambda ts: set().union(*(words_at(t) for t in ts)) if ts else set()


def notes_ratio(course: dict, ch: str) -> dict | None:
    build = Path(course["paths"]["build"]) / ch
    tp, np_ = build / "transcript.txt", build / "notes.md"
    if not (tp.exists() and np_.exists()):
        return None
    transcript = re.sub(r"^\[\d+\] ", "", tp.read_text(encoding="utf-8"), flags=re.M)
    notes = np_.read_text(encoding="utf-8")
    prose = notes_prose(notes)
    markup = len(notes) - len(prose)
    screen = 0
    if course.get("content_type") == "talk":
        frames = []
        mp = build / "manifest.json"
        if mp.exists():
            try:
                frames = json.loads(mp.read_text(encoding="utf-8")).get("frames") or []
            except ValueError:
                pass
        lines = notes.split("\n")
        drop = screen_verbatim_lines(lines, frame_ocr_lookup(build, frames))
        kept = notes_prose("\n".join(x for k, x in enumerate(lines) if k not in drop))
        screen, prose = len(prose) - len(kept), kept
    lo, hi = course["verify"]["notes_ratio"]
    ratio = len(prose) / max(len(transcript), 1)
    return {
        "ratio": round(ratio, 3),
        "band": [lo, hi],
        "verdict": "low" if ratio < lo else "high" if ratio > hi else "ok",
        "prose_chars": len(prose),
        "notes_chars": len(notes),
        "markup_chars": markup,
        "screen_chars": screen,
        "transcript_chars": len(transcript),
    }


# ── 전사 파싱 / 품질 지표 (transcript_qa.py · verify_checks.py 공용) ────

TRANSCRIPT_LINE_RE = re.compile(r"\[(\d+)\] (.*)")


def parse_transcript(path: Path) -> list[tuple[int, str]]:
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        m = TRANSCRIPT_LINE_RE.match(line)
        if m:
            out.append((int(m.group(1)), m.group(2)))
    return out


def transcript_metrics(entries: list[tuple[int, str]], duration_min: float) -> dict:
    """전사 품질 지표: 밀도(자/분)·고유율·최빈줄 점유율.

    whisper 반복 루프는 고유율 급락 + 최빈줄 점유율 급등으로,
    침묵/누락 구간은 밀도 급락으로 나타난다.
    """
    from collections import Counter

    texts = [x for _, x in entries if x.strip()]
    if not texts:
        return {"lines": 0, "chars": 0, "density": 0.0,
                "uniqueness": 0.0, "top_share": 1.0, "top_text": ""}
    chars = sum(len(t) for t in texts)
    top_text, top_n = Counter(texts).most_common(1)[0]
    return {
        "lines": len(texts),
        "chars": chars,
        "density": chars / max(duration_min, 0.1),
        "uniqueness": len(set(texts)) / len(texts),
        "top_share": top_n / len(texts),
        "top_text": top_text,
    }


def transcript_violations(m: dict, verify_cfg: dict) -> list[str]:
    v = []
    if m["density"] < verify_cfg["transcript_min_chars_per_min"]:
        v.append(f"밀도 {m['density']:.0f}자/분 < {verify_cfg['transcript_min_chars_per_min']}")
    if m["uniqueness"] < verify_cfg["transcript_min_uniqueness"]:
        v.append(f"고유율 {m['uniqueness']:.2f} < {verify_cfg['transcript_min_uniqueness']}")
    if m["top_share"] > verify_cfg["transcript_max_top_share"]:
        v.append(f"최빈줄 '{m['top_text'][:20]}' 점유율 {m['top_share']:.2f} > "
                 f"{verify_cfg['transcript_max_top_share']}")
    return v


# ── fill-materials 근거 감사 / 근거 슬라이스 (§8.4 — 채운 코드가 정말 영상에서 왔는가) ─

_STR_LIT_RE = re.compile(
    r'(?:[fFrRbBuU]{0,2})(?:"{3}(.*?)"{3}|\'{3}(.*?)\'{3}|"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\')',
    re.S)
_IDENT_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{3,}\b")
_KO_WORD_RE = re.compile(r"[가-힣]{2,}|[A-Za-z_][A-Za-z0-9_]{2,}")


def norm_text(s: str) -> str:
    """대조용 정규화: NFC + 공백·구두점 제거 + 소문자. OCR/전사의 띄어쓰기 차이를 흡수."""
    s = unicodedata.normalize("NFC", s)
    return re.sub(r"[\s\W_]+", "", s).lower()


def text_supported(literal: str, corpus: str, chunk: int = 8, ratio: float = 0.7) -> bool:
    """리터럴이 corpus 에 (거의) 그대로 있는가. 긴 문자열은 8자 조각의 70% 이상."""
    n = norm_text(literal)
    if len(n) < 4:
        return True
    if len(n) <= 12 or n in corpus:
        return n in corpus
    chunks = [n[i:i + chunk] for i in range(0, len(n) - chunk + 1, chunk)] or [n]
    return sum(1 for c in chunks if c in corpus) / len(chunks) >= ratio


def _strip_comments(src: str) -> list[str]:
    return [ln for ln in src.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]


def _literals_and_idents(lines: list[str]) -> tuple[list[str], set[str]]:
    code = "\n".join(lines)
    lits = []
    for m in _STR_LIT_RE.finditer(code):
        s = next(g for g in m.groups() if g is not None).strip()
        if len(norm_text(s)) >= 4:
            lits.append(s)
    idents = {m.group(0) for m in _IDENT_RE.finditer(_STR_LIT_RE.sub(" ", code))}
    return lits, idents


def notebook_outputs_text(path: Path) -> str:
    nb = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for c in nb.get("cells") or []:
        for o in c.get("outputs") or []:
            t = o.get("text") or (o.get("data") or {}).get("text/plain") or ""
            out.append("".join(t) if isinstance(t, list) else str(t))
    return "\n".join(out)


def filled_path_for(build_ch: Path, material_file: Path, n_fill: int) -> Path | None:
    """fill 자료 → practice_filled 경로 (자료가 하나면 practice_filled.<ext>)."""
    ext = material_file.suffix
    cands = [build_ch / f"practice_filled-{material_file.stem}{ext}"]
    if n_fill == 1:
        cands += sorted(build_ch.glob(f"practice_filled{ext}")) + sorted(build_ch.glob("practice_filled.*"))
    nfc = lambda p: unicodedata.normalize("NFC", p.name)  # noqa: E731
    for c in cands:
        for f in build_ch.glob("practice_filled*"):
            if nfc(f) == unicodedata.normalize("NFC", c.name):
                return f
    return None


def chapter_corpora(build_ch: Path) -> tuple[str, str]:
    """(전사 corpus, OCR corpus) — 정규화된 문자열."""
    tr = build_ch / "transcript.txt"
    transcript = norm_text(re.sub(r"^\[\d+\] ", "", tr.read_text(encoding="utf-8"), flags=re.M)) if tr.exists() else ""
    ocr = norm_text("\n".join(
        p.read_text(encoding="utf-8", errors="replace") for p in sorted((build_ch / "frames_ocr").glob("*.txt"))
    )) if (build_ch / "frames_ocr").exists() else ""
    return transcript, ocr


def fill_audit_notebook(original: Path, filled: Path, transcript: str, ocr: str) -> dict:
    """채운 셀마다 새 리터럴·식별자의 근거를 대조하고 근거 표식을 판독한다."""
    O = {i: (s, c) for i, s, c in notebook_code_cells(original)}
    F = {i: (s, c) for i, s, c in notebook_code_cells(filled)}
    nb_corpus = norm_text("\n".join(s for s, _ in O.values()) + "\n" + notebook_outputs_text(original))
    video = transcript + "\n" + ocr
    cells = []
    for i, (fs, fc) in F.items():
        os_ = O.get(i, ("", {}))[0]
        if os_ == fs:
            continue
        orig_lines = set(_strip_comments(os_))
        added = [ln for ln in _strip_comments(fs) if ln not in orig_lines]
        lits, idents = _literals_and_idents(added)
        _, idents_o = _literals_and_idents(_strip_comments(os_))
        idents -= idents_o
        tags = sorted({m.group(3) for m in EVIDENCE_RE.finditer(fs)})
        ts = [int(m.group(2)) for m in EVIDENCE_RE.finditer(fs)] or \
             [int(m.group(2)) for m in ANCHOR_RE.finditer(fs)]
        if NOTE_NO_VIDEO_RE.search(fs):
            evidence = "맥락"
        elif "화면" in tags:
            evidence = "화면"
        elif "음성" in tags:
            evidence = "음성"
        elif "자료" in tags:
            evidence = "자료"
        else:
            evidence = "미표기"
        flines = fs.splitlines()
        unsupported, unmarked, screen_bad = [], [], []
        for lit in lits:
            if text_supported(lit, video) or text_supported(lit, nb_corpus):
                if evidence == "화면" and not text_supported(lit, ocr) and not text_supported(lit, nb_corpus):
                    screen_bad.append(lit)
                continue
            unsupported.append(lit)
            # 그 리터럴이 있는 줄 또는 바로 위 줄에 ⚠ 문구 추정 표식이 있는가
            marked = False
            for k, ln in enumerate(flines):
                if lit[:20] in ln:
                    if LITERAL_GUESS_RE.search(ln) or (k > 0 and LITERAL_GUESS_RE.search(flines[k - 1])):
                        marked = True
                    break
            if not marked and evidence != "맥락":
                unmarked.append(lit)
        ident_unsup = sorted(n for n in idents if not text_supported(n, video) and not text_supported(n, nb_corpus))
        tags_meta = ((fc.get("metadata") or {}).get("tags") or [])
        cells.append({
            "cell": i, "evidence": evidence, "t": ts[:3],
            "literals": len(lits), "unsupported_literals": unsupported,
            "unmarked_literals": unmarked, "screen_claim_unsupported": screen_bad,
            "unsupported_identifiers": ident_unsup,
            "deviation": bool(DEVIATION_RE.search(fs)),
            "tags": tags_meta,
        })
    by_ev: dict[str, int] = {}
    for c in cells:
        by_ev[c["evidence"]] = by_ev.get(c["evidence"], 0) + 1
    rep = detect_blanks(filled)
    summary = {
        "changed_cells": len(cells),
        "by_evidence": by_ev,
        "unsupported_literals": sum(len(c["unsupported_literals"]) for c in cells),
        "unmarked_literals": sum(len(c["unmarked_literals"]) for c in cells),
        "screen_claims_unsupported": sum(len(c["screen_claim_unsupported"]) for c in cells),
        "deviations": sum(1 for c in cells if c["deviation"]),
        "context_cells": [c["cell"] for c in cells if c["evidence"] == "맥락"],
        "unlabeled_cells": [c["cell"] for c in cells if c["evidence"] == "미표기"],
        "no_video_cells": rep["no_video"],
        "residual_blanks": rep["blanks"],
        "residual_suspects": [(s["cell"], s["kind"]) for s in rep["suspects"]],
        "syntax_errors": syntax_errors([(i, s) for i, s, _ in notebook_code_cells(filled)]),
        "undefined_names": undefined_names([s for _, s, _ in notebook_code_cells(filled)]),
    }
    return {"original": str(original), "filled": str(filled), "cells": cells, "summary": summary}


def fill_audit(ws: Path, course: dict, ch: str) -> list[dict]:
    build_ch = Path(course["paths"]["build"]) / ch
    fills = [m for m in resolve_materials(ws, course, ch, "fill") if m["chapter"] == ch]
    transcript, ocr = chapter_corpora(build_ch)
    out = []
    for m in fills:
        if m["kind"] != "notebook":
            continue
        orig = Path(m["file"])
        filled = filled_path_for(build_ch, orig, len(fills))
        if not filled:
            out.append({"original": str(orig), "filled": None, "cells": [], "summary": {"error": "practice_filled 없음"}})
            continue
        out.append(fill_audit_notebook(orig, filled, transcript, ocr))
    return out


def audit_ok(reports: list[dict]) -> bool:
    for r in reports:
        s = r.get("summary") or {}
        if s.get("error") or s.get("unmarked_literals") or s.get("unlabeled_cells") \
                or s.get("screen_claims_unsupported") or s.get("syntax_errors") or s.get("residual_blanks"):
            return False
    return True


def _keywords_for_cell(cells: list[dict], idx: int) -> list[str]:
    """빈칸 셀의 검색어: 셀 자체의 식별자·주석 단어 + 직전 markdown 헤더 단어."""
    src = cells[idx].get("source") or ""
    src = "".join(src) if isinstance(src, list) else src
    words = set()
    for m in _KO_WORD_RE.finditer(src):
        w = m.group(0)
        if w.lower() not in {"import", "from", "self", "return", "print", "def", "class", "state", "none", "true", "false"}:
            words.add(w)
    for j in range(idx - 1, -1, -1):
        if cells[j].get("cell_type") == "markdown":
            md = cells[j].get("source") or ""
            md = "".join(md) if isinstance(md, list) else md
            head = next((ln for ln in md.splitlines() if ln.strip().startswith("#")), md[:80])
            words.update(m.group(0) for m in _KO_WORD_RE.finditer(head))
            break
    return sorted(words, key=len, reverse=True)[:24]


def fill_context(course: dict, ch: str, notebook: Path, cells_wanted: list[int] | None,
                 after: int | None = None, window: int = 240) -> list[dict]:
    """빈칸(+의심) 셀마다 전사 창과 OCR 프레임을 잘라 준다 — fill 이 전사 전체를 뒤지지 않게."""
    build_ch = Path(course["paths"]["build"]) / ch
    nb = json.loads(Path(notebook).read_text(encoding="utf-8"))
    cells = nb.get("cells") or []
    rep = detect_blanks(Path(notebook))
    targets = cells_wanted or sorted({it["cell"] for it in rep["items"]} | {s["cell"] for s in rep["suspects"]})
    entries = parse_transcript(build_ch / "transcript.txt") if (build_ch / "transcript.txt").exists() else []
    manifest_p = build_ch / "manifest.json"
    frames = json.loads(manifest_p.read_text(encoding="utf-8")).get("frames", []) if manifest_p.exists() else []
    ocr_texts = {}
    for f in frames:
        if f.get("ocr"):
            p = build_ch / f["ocr"]
            if p.exists():
                ocr_texts[f["file"]] = p.read_text(encoding="utf-8", errors="replace")
    out = []
    for idx in targets:
        if idx >= len(cells):
            continue
        kws = _keywords_for_cell(cells, idx)
        nk = [norm_text(k) for k in kws]
        scored = []
        for t, text in entries:
            if after is not None and t < after:
                continue
            nt = norm_text(text)
            hits = sum(1 for k in nk if k and k in nt)
            if hits:
                scored.append((t, hits))
        best_t, best_score = None, 0
        for t, _ in scored:
            s = sum(h for tt, h in scored if t <= tt < t + window)
            if s > best_score:
                best_t, best_score = t, s
        lines, ocr_hits = [], []
        if best_t is not None:
            lo, hi = best_t - 60, best_t + window + 60
            lines = [f"[{t}] {x}" for t, x in entries if lo <= t <= hi]
            for f in frames:
                if lo <= f["t"] <= hi and f["file"] in ocr_texts:
                    nt = norm_text(ocr_texts[f["file"]])
                    h = sum(1 for k in nk if k and k in nt)
                    ocr_hits.append({"file": f["file"], "t": f["t"], "kind": f.get("kind"), "keyword_hits": h})
        kind = next((it["kind"] for it in rep["items"] if it["cell"] == idx),
                    next((s["kind"] for s in rep["suspects"] if s["cell"] == idx), "?"))
        out.append({"cell": idx, "kind": kind, "keywords": kws, "t_window": [best_t, (best_t or 0) + window] if best_t is not None else None,
                    "score": best_score, "transcript": lines, "frames": ocr_hits})
    return out


def render_fill_context(ctx: list[dict], video_id: str = "") -> str:
    out = []
    for c in ctx:
        hdr = f"## cell {c['cell']} ({c['kind']})"
        if c["t_window"]:
            t0 = c["t_window"][0]
            hdr += f" — t≈{t0} ({t0 // 3600}:{t0 % 3600 // 60:02d}:{t0 % 60:02d})"
            if video_id:
                hdr += f" https://youtu.be/{video_id}?t={t0}"
        out.append(hdr)
        out.append(f"keywords: {', '.join(c['keywords'][:12])}")
        if not c["t_window"]:
            out.append("_전사에서 검색어 일치 구간 없음 — 영상 미등장 후보. 앞뒤 셀의 t 로 좁혀 다시 볼 것._")
        for f in c["frames"]:
            out.append(f"- frame {f['file']} t={f['t']} kind={f['kind']} hits={f['keyword_hits']}")
        if c["transcript"]:
            out.append("```")
            out.extend(c["transcript"])
            out.append("```")
        out.append("")
    return "\n".join(out)


# ── 완성본 되돌려 쓰기 (fill.write_back: in_place) ───────────────────────

def write_back(ws: Path, course: dict, ch: str, restore: bool = False, force: bool = False) -> dict:
    """chN 의 fill 자료 원본을 채운 완성본으로 교체(또는 백업에서 복원)한다.

    - 원본은 최초 1회 `fill.backup/<sources 상대경로>` 에 보존한다 (이미 있으면 덮지 않음).
    - `build/sources.hashes.json` 의 해당 항목을 갱신해 verify `원본불변` 이 통과하게 한다 —
      이 스냅샷 갱신은 write-back 만 한다(다른 어떤 경로도 sources/ 를 쓰지 않는다).
    - 되돌려 쓴 뒤 그 자료는 빈칸이 없으므로 다음 실행에서 reference 로 처리된다.
      처음부터 다시 채우려면 `--restore` 로 원본을 먼저 복원할 것.
    """
    import shutil

    mode = (course.get("fill") or {}).get("write_back", "none")
    if mode == "none" and not force and not restore:
        return {"ch": ch, "mode": mode, "skipped": True, "files": []}
    src_root = Path(course["paths"]["sources"])
    backup_root = Path(course["fill"]["backup"])
    build_ch = Path(course["paths"]["build"]) / ch
    snap_path = Path(course["paths"]["build"]) / "sources.hashes.json"
    snap = json.loads(snap_path.read_text(encoding="utf-8")) if snap_path.exists() else None

    mats = [m for m in resolve_materials(ws, course, ch, None)
            if m["chapter"] == ch and m["kind"] in ("notebook", "code")]
    n_fill = sum(1 for m in mats if m["role"] == "fill")
    files = []
    for m in mats:
        orig = Path(m["file"])
        try:
            rel = orig.relative_to(src_root)
        except ValueError:
            files.append({"file": str(orig), "action": "skip", "why": "sources/ 밖의 자료"})
            continue
        bak = backup_root / rel
        if restore:
            if not bak.exists():
                files.append({"file": str(orig), "action": "skip", "why": "백업 없음 (되돌려 쓴 적 없음)"})
                continue
            shutil.copy2(bak, orig)
            action = "restored"
        else:
            filled = filled_path_for(build_ch, orig, max(n_fill, 1))
            if not filled:
                if m["role"] == "fill":
                    files.append({"file": str(orig), "action": "skip", "why": "practice_filled 없음 — fill-materials 미실행"})
                continue
            if detect_blanks(filled)["blanks"]:
                files.append({"file": str(orig), "action": "skip", "why": "완성본에 잔여 빈칸 — 되돌려 쓰지 않음"})
                continue
            if not bak.exists():
                bak.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(orig, bak)
            shutil.copy2(filled, orig)
            action = "written"
        if snap is not None:
            snap[rel.as_posix()] = sha256_file(orig)
        files.append({"file": str(orig), "action": action, "backup": str(bak)})
    if snap is not None and any(f["action"] in ("written", "restored") for f in files):
        snap_path.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"ch": ch, "mode": mode, "skipped": False, "files": files}


# ── 세션 한도(429) 대기 계산 — run_batch 가 리셋 시각까지 잠들 수 있게 ────

_RESET_RE = re.compile(r"resets?\s*(?:at\s*)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(([^)]+)\))?", re.I)


def limit_wait_seconds(text: str, now: datetime | None = None, buffer: int = 120) -> int | None:
    """'resets 2pm (Asia/Seoul)' 같은 문구에서 다음 리셋까지 초. 못 읽으면 None."""
    m = _RESET_RE.search(text or "")
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    ampm = (m.group(3) or "").lower()
    if ampm == "pm" and hour < 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    tz = None
    if m.group(4):
        try:
            from zoneinfo import ZoneInfo
            tz = ZoneInfo(m.group(4).strip())
        except Exception:  # noqa: BLE001 — 알 수 없는 tz 는 로컬로
            tz = None
    now = now or datetime.now(tz).astimezone(tz) if tz else (now or datetime.now().astimezone())
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        from datetime import timedelta
        target += timedelta(days=1)
    return int((target - now).total_seconds()) + buffer


# ── OCR 기반 프레임 중복 제거 (주기 샘플링 캡처의 후처리) ────────────────

def ocr_dedup(frames: list[dict], texts: dict[str, str], threshold: float = 0.97) -> list[dict]:
    """시간순으로 직전 **채택** 프레임과 OCR 텍스트 유사도가 threshold 이상이면 dup_of.

    타이핑 화면은 phash 로는 거의 같은 그림이라 주기 샘플링 프레임을 걸러내지
    못한다 — 글자가 바뀌었는지는 OCR 텍스트로 봐야 한다. 둘 다 OCR 이 비면 중복.
    """
    import difflib

    out = []
    last_file, last_norm = None, None
    for f in sorted(frames, key=lambda x: x["t"]):
        f = dict(f)
        f.pop("dup_of", None)
        n = norm_text(texts.get(f["file"], ""))[:3000]
        if last_file is not None:
            if not n and not last_norm:
                same = True
            elif not n or not last_norm:
                same = False
            else:
                same = difflib.SequenceMatcher(None, n, last_norm, autojunk=False).ratio() >= threshold
            if same:
                f["dup_of"] = last_file
                out.append(f)
                continue
        last_file, last_norm = f["file"], n
        out.append(f)
    return out


# ── 프레임 kind 1차 분류 (build_manifest 가 기록, 커맨드가 선별에 사용) ─

CODE_TOKEN_RE = re.compile(
    r"[{};]|::|->|=>|==|!=|</|/>|\(\)|\[\]"
    r"|\b(?:def|class|import|from|return|const|let|var|void|int|float|bool"
    r"|include|public|private|static|template|namespace|struct|enum|impl|fn"
    r"|for|while|try|except|catch|lambda|elif|None|True|False)\b"
    r"|\b\w+\.\w+\(|\b\w+\([^)]*\)|^\s*\w+\s*=\s*\S|^\s*#\s*\S"
)
CODE_MIN_HITS = 8  # UI 크롬(메뉴·목차)이 많은 Colab 화면도 코드 줄이 이만큼이면 code


UBIQUITOUS_RATIO = 0.5   # 챕터 프레임의 이 비율 이상에 나오는 OCR 줄 = 상시 표시
UBIQUITOUS_MIN_FRAMES = 5  # 표본이 이보다 적으면 상시 표시 판정을 하지 않는다
SUBTITLE_MIN_CHARS = 6     # 이보다 짧은 줄은 전사 대조 대상에서 제외 (우연 일치 방지)
# 화면 고유 텍스트가 이보다 짧으면 문서에 실을 시각 정보가 아니다. 로고가 프레임마다
# 다르게 인식되는 탓에 빈도 계산만으로는 워터마크 잔해가 남는데(실측: 로고 한 개가
# chaplay/차플레이/자플레이/chapay… 로 흩어짐), 잔해는 짧다는 성질로 걸러진다.
MIN_DISTINCTIVE_CHARS = 12
# 크롬·워터마크는 짧은 라벨이다("투데이", "File Edit View Run"). 이보다 길게 반복되는
# 줄은 화면의 내용일 가능성이 높으므로 상시 표시로 보지 않는다.
MAX_CHROME_CHARS = 24


def ubiquitous_lines(ocr_texts: list[str | None]) -> set[str]:
    """챕터 내내 같은 자리에 찍히는 줄(채널 워터마크·로고·고정 UI)의 정규화 형태.

    이런 줄은 프레임이 무엇을 보여 주는지에 대해 아무 정보도 주지 않는데,
    OCR 텍스트가 비어 있지 않다는 이유로 프레임을 "열람 후보" 로 남겨 둔다.
    """
    from collections import Counter

    texts = [t for t in ocr_texts if t and t.strip()]
    if len(texts) < UBIQUITOUS_MIN_FRAMES:
        return set()
    seen = Counter()
    for t in texts:
        keys = set()
        for ln in t.splitlines():
            n = norm_text(ln)
            # 코드 줄과 긴 본문은 반복돼도 "상시 표시" 가 아니라 화면의 내용이다.
            # 강사가 타이핑하며 쌓이는 코드는 앞줄일수록 여러 프레임에 걸쳐 나타나는데,
            # 이것을 워터마크로 오인하면 코드 화면이 통째로 footage 로 버려진다.
            if not n or len(n) > MAX_CHROME_CHARS or CODE_TOKEN_RE.search(ln):
                continue
            keys.add(n)
        seen.update(keys)
    cut = len(texts) * UBIQUITOUS_RATIO
    return {ln for ln, n in seen.items() if n >= cut}


def distinctive_ocr(ocr_text: str | None, common: set[str], transcript_window: str) -> str:
    """프레임 고유의 화면 텍스트만 남긴다 — 상시 표시 줄과 화면에 박힌 자막을 뺀다.

    화면에 박힌 자막(hard sub)은 그 시점 전사와 같은 말이라 프레임을 열어도
    전사에 없는 정보가 나오지 않는다. 남는 것이 없으면 그 프레임은 영상 장면일 뿐이다.
    """
    if not ocr_text:
        return ""
    keep = []
    for ln in ocr_text.splitlines():
        n = norm_text(ln)
        if not n or n in common:
            continue
        if len(n) >= SUBTITLE_MIN_CHARS and transcript_window \
                and text_supported(ln, transcript_window, chunk=6, ratio=0.8):
            continue  # 화면 자막 = 전사 중복
        keep.append(ln.strip())
    return "\n".join(keep)


def classify_frame_kind(ocr_text: str | None, pdf_page: int | None,
                        ocr_available: bool = True, allow_footage: bool = True) -> str:
    """프레임 결정론 1차 분류: slide / code / unknown.

    - slide: 슬라이드 pdf 페이지에 정렬됨 (align 결과 — 확정 신호)
    - code:  OCR 라인 다수가 코드 토큰을 포함 (보수적 휴리스틱)
    - footage: 화면 고유 텍스트가 없음 — 말하는 사람·b롤 등 영상 장면
    - unknown: 판단 유보 — 판서·데모·다이어그램 등, LLM 열람 후보

    확정 판단이 아니라 make-notes/add-frames 의 프레임 열람 비용을 줄이는
    힌트다. 애매하면 unknown 으로 남긴다. ocr_text 는 상시 표시 줄·화면 자막을
    걷어낸 뒤의 고유 텍스트여야 한다 (distinctive_ocr).

    ocr_available=False 는 "OCR 을 돌리지 못했다" 는 뜻이다 — 텍스트가 없는 것과
    구분해야 한다. OCR 부재를 footage 로 단정하면 도구 미설치 한 번에 시각 자료가
    통째로 조용히 사라진다. allow_footage=False (capture.frame_triage: off) 면
    footage 판정을 하지 않는다 — 라벨이 거의 없는 다이어그램까지 걸러질 때의 탈출구.
    """
    if pdf_page:
        return "slide"
    if not ocr_available:
        return "unknown"
    if allow_footage and len(norm_text(ocr_text or "")) < MIN_DISTINCTIVE_CHARS:
        return "footage"
    if not ocr_text:
        return "unknown"
    lines = [ln for ln in ocr_text.splitlines() if ln.strip()]
    if len(lines) < 4:
        return "unknown"
    hits = sum(1 for ln in lines if CODE_TOKEN_RE.search(ln))
    # 비율 또는 절대 수 — 노트북 화면은 메뉴·목차 줄이 코드 줄보다 많다
    return "code" if hits / len(lines) >= 0.4 or hits >= CODE_MIN_HITS else "unknown"


def frame_kind(raw_ocr: str | None, own_ocr: str | None, pdf_page: int | None,
               ocr_available: bool = True, allow_footage: bool = True) -> str:
    """트리아지 결과(own)로 분류하되, 코드 화면은 절대 footage 로 버리지 않는다.

    같은 코드 화면이 챕터의 절반 넘게 떠 있으면 그 코드 줄이 "상시 표시" 로 걸릴 수
    있다. ubiquitous_lines 가 코드 줄을 제외해 1차로 막지만, 그래도 빠져나가는
    경우를 위한 불변식이다 — 코드 강의에서 코드 화면이 조용히 사라지는 것은
    이 트리아지가 줄이려는 비용보다 훨씬 비싸다.
    """
    kind = classify_frame_kind(own_ocr, pdf_page, ocr_available, allow_footage)
    if kind == "footage" and classify_frame_kind(
            raw_ocr, pdf_page, ocr_available, allow_footage=False) == "code":
        return "code"
    return kind


# ── build/state.json ────────────────────────────────────────────────────

def state_path(course: dict) -> Path:
    return Path(course["paths"]["build"]) / "state.json"


def state_load(course: dict) -> dict:
    p = state_path(course)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def state_save(course: dict, state: dict):
    p = state_path(course)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ── 슬러그 (§4.4: 한글 허용 + NFC 강제, manifest 고정·재사용) ───────────

def slugify(text: str) -> str:
    t = unicodedata.normalize("NFC", text)
    t = re.sub(r"<!--.*?-->", "", t)
    t = re.sub(r"^[\d.]+\s+", "", t.strip())  # "2.3 제목" 의 번호 접두 제거
    t = t.lower()
    t = re.sub(r"[^0-9a-z가-힣]+", "-", t).strip("-")
    t = re.sub(r"-{2,}", "-", t)
    return t or "section"


# ── 렌더링 안전 마크다운: 숨김 주석 · 헤더 앵커 · 원시 HTML ──────────────
#
# docs/ 는 HTML 을 허용하지 않는 뷰어(markdown-it `html: False` 등)에서도 읽힌다.
# 그런 뷰어에서 `<a id="…"></a>` · `<!-- v=1 t=0 -->` 는 `&lt;a id=…&gt;` 처럼
# 글자 그대로 보인다(헤더 안에서도). 그래서 docs/ 에는 원시 HTML 을 두지 않는다:
#   - 섹션 시간 = 헤더 바로 아래 ▶ 링크 `[▶ 0:06:07](https://youtu.be/ID?t=367)`.
#     v(강좌 영상 번호)는 링크의 영상 ID 를 course.yaml videos 에 대조해 얻는다.
#     ▶ 링크만으로 부족할 때만 헤더 아래 줄에 `[//]: # (v=1 t=367)`.
#   - 문서 안·문서 간 링크 = 렌더러가 헤더 텍스트로 만드는 자동 앵커(GFM,
#     github-slugger 규칙). `<a id>` 를 넣지 않는다.
#   - 출처·메모 = 빈 줄로 분리된 독립 줄 `[//]: # (src: …)`. 링크 참조 정의라
#     HTML 허용·비허용 두 모드 모두 렌더링되지 않는다.

# ▶ 독자용 타임스탬프 링크 (youtu.be / youtube.com/watch)
PLAY_LINK_RE = re.compile(
    r"\[▶[^\]]*\]\((?:https?://)?(?:youtu\.be/(?P<id1>[\w-]+)\?t=(?P<t1>\d+)"
    r"|(?:www\.)?youtube\.com/watch\?v=(?P<id2>[\w-]+)&t=(?P<t2>\d+)s?)\)"
)
PLAY_ANY_RE = re.compile(r"\[▶[^\]]*\]\(([^)\s]*)\)")
_YT_ID_RE = re.compile(
    r"(?:youtu\.be/|youtube\.com/(?:watch\?(?:[^#\s]*&)?v=|live/|shorts/|embed/))([\w-]{6,})")

# 숨김 주석 = 링크 참조 정의 `[//]: # (본문)`. CommonMark 의 title 규칙을 그대로
# 따른다: (…) 안에는 이스케이프하지 않은 괄호가 올 수 없고, "…" 안에는 `"` 가,
# '…' 안에는 `'` 가 올 수 없다. 규칙을 어기면 정의가 아니라 문단이 되어 렌더링에
# 그대로 노출된다 — verify `숨김주석` 이 잡는다.
HIDDEN_NOTE_RE = re.compile(
    r"^\[//\]: # (?:\((?P<p>(?:[^()\\\n]|\\.)*)\)"
    r"|\"(?P<d>(?:[^\"\\\n]|\\.)*)\""
    r"|'(?P<s>(?:[^'\\\n]|\\.)*)')[ \t]*$")
HIDDEN_NOTE_HINT_RE = re.compile(r"\[//\]:")
ANCHOR_NOTE_RE = re.compile(r"^v=(\d+)\s+t=(\d+)$")
LEGACY_SRC_RE = re.compile(r"<!--\s*src:\s*([^>]+?)\s*-->")
_ESCAPABLE = r"!\"#$%&'()*+,\-./:;<=>?@\[\\\]^_`{|}~"
_UNESCAPE_RE = re.compile(r"\\([" + _ESCAPABLE + r"])")


def hidden_note(body: str) -> str:
    """본문 → 숨김 주석 한 줄. 괄호가 있으면 큰따옴표 title 로 감싼다.

    `[//]: # (…)` 의 title 은 괄호를 품을 수 없다 — `(src: web URL (2026-11-28 확인))`
    은 정의가 깨져 문단으로 노출된다. 괄호를 지우면 근거 내용이 바뀌므로, 괄호가
    있으면 `[//]: # "…"` 로 쓰고 그 안의 `\\` · `"` 만 이스케이프한다.
    """
    body = " ".join(body.split())
    if "(" not in body and ")" not in body:
        return f"[//]: # ({body.replace(chr(92), chr(92) * 2)})"
    esc = body.replace("\\", "\\\\").replace('"', '\\"')
    return f'[//]: # "{esc}"'


def parse_hidden_note(line: str) -> str | None:
    """숨김 주석 줄이면 (이스케이프를 푼) 본문, 아니면 None."""
    m = HIDDEN_NOTE_RE.match(line)
    if not m:
        return None
    raw = next(g for g in (m.group("p"), m.group("d"), m.group("s")) if g is not None)
    return _UNESCAPE_RE.sub(r"\1", raw).strip()


def src_notes(text: str) -> list[str]:
    """출처 표지 본문 목록 — `[//]: # (src: …)` 와 레거시 `<!-- src: … -->` 모두."""
    out = [m.group(1).strip() for m in LEGACY_SRC_RE.finditer(text)]
    for ln in text.splitlines():
        body = parse_hidden_note(ln)
        if body and body.startswith("src:"):
            out.append(body[4:].strip())
    return out


def youtube_id(url: str | None) -> str | None:
    m = _YT_ID_RE.search(url or "")
    return m.group(1) if m else None


def video_ids(course: dict, manifests: list[dict] | None = None) -> dict[int, str]:
    """강좌 영상 번호 v(1-기반) → 영상 ID. course.yaml videos 가 정본, 못 읽으면 manifest."""
    out = {i: vid for i, v in enumerate(course.get("videos") or [], 1)
           if (vid := youtube_id(v.get("url") if isinstance(v, dict) else None))}
    for mf in manifests or []:
        video = mf.get("video") or {}
        if video.get("id") and video.get("index") and video["index"] not in out:
            out[int(video["index"])] = video["id"]
    return out


def fmt_hms(t: int) -> str:
    h, rem = divmod(int(t), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}"


def play_link(video_id: str, t: int) -> str:
    return f"[▶ {fmt_hms(t)}](https://youtu.be/{video_id}?t={int(t)})"


# 펜스 코드 블록 — 목록 안에서 들여 쓴 펜스도 펜스로 본다 (하드랩 검사와 같은 관대함)
_FENCE_OPEN_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
_FENCE_CLOSE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*$")


def fence_mask(lines: list[str]) -> list[bool]:
    """각 줄이 펜스 코드 블록(여는·닫는 줄 포함) 안인가."""
    mask: list[bool] = []
    fence = None
    for ln in lines:
        if fence is None:
            m = _FENCE_OPEN_RE.match(ln)
            if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
                fence = m.group(1)
                mask.append(True)
            else:
                mask.append(False)
            continue
        mask.append(True)
        m = _FENCE_CLOSE_RE.match(ln)
        if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
            fence = None
    return mask


_ATX_RE = re.compile(r"^ {0,3}(#{1,6})(?=[ \t]|$)[ \t]*(.*?)[ \t]*$")
_ATX_CLOSE_RE = re.compile(r"(?:^|[ \t]+)#+$")
CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
_TAG_RE = re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>]*)?/?>")


def atx_heading(line: str) -> tuple[int, str] | None:
    """ATX 헤더면 (레벨, 원문 텍스트 — 닫는 # 제외)."""
    m = _ATX_RE.match(line)
    if not m:
        return None
    return len(m.group(1)), _ATX_CLOSE_RE.sub("", m.group(2))


def _inline_plain(s: str) -> str:
    import html
    s = re.sub(r"<!--.*?-->", "", s)
    s = _TAG_RE.sub("", s)                                   # HTML 태그는 글자를 남기지 않는다
    s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", s)          # 이미지 → alt
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)           # 링크 → 텍스트
    s = re.sub(r"(?<![\w*])(\*{1,3}|_{1,3})(?=\S)(.+?)(?<=\S)\1(?![\w*])", r"\2", s)  # 강조
    s = _UNESCAPE_RE.sub(r"\1", s)
    return html.unescape(s)


def heading_plain(raw: str) -> str:
    """헤더 원문 → 렌더링된 글자 (GitHub 이 슬러그를 만드는 입력)."""
    out, pos = [], 0
    for m in CODE_SPAN_RE.finditer(raw):
        out.append(_inline_plain(raw[pos:m.start()]))
        code = m.group(2)
        if len(code) >= 2 and code[0] == code[-1] == " " and code.strip():
            code = code[1:-1]
        out.append(code)
        pos = m.end()
    out.append(_inline_plain(raw[pos:]))
    return "".join(out).strip()


# github-slugger 가 남기는 문자: Alphabetic · Mark · Decimal_Number ·
# Connector_Punctuation · 공백 · 하이픈. 나머지(구두점·기호·이모지·`·`·`—`·ZWJ 등)는
# 지운다. Alphabetic 중 범주 L/Nl/M 밖에 있는 것은 원 문자 류뿐이다. 참조 구현
# (github-slugger 2.0.0) 과 전 코드 포인트를 대조해 Unicode 13 이후 새로 배정된
# 문자 외에는 일치함을 확인했다.
_GFM_KEEP_CATS = frozenset({"Lu", "Ll", "Lt", "Lm", "Lo", "Nl", "Mn", "Mc", "Me", "Nd", "Pc"})
_GFM_OTHER_ALPHABETIC = ((0x24B6, 0x24E9), (0x1F130, 0x1F149), (0x1F150, 0x1F169),
                         (0x1F170, 0x1F189))


def _gfm_keep(ch: str) -> bool:
    if ch in " -":
        return True
    if unicodedata.category(ch) in _GFM_KEEP_CATS:
        return True
    cp = ord(ch)
    return any(a <= cp <= b for a, b in _GFM_OTHER_ALPHABETIC)


def gfm_slug(text: str) -> str:
    """헤더 텍스트 → GFM 자동 앵커 (github-slugger 규칙, 한글 유지, 중복 접미사 없음).

    소문자화 → 허용 문자 외 삭제 → 공백 하나당 하이픈 하나. 하이픈을 합치지 않는다:
    `1.17.1 라우터 · 작업 규칙` → `1171-라우터--작업-규칙`.
    """
    t = unicodedata.normalize("NFC", text).lower()
    return "".join(c for c in t if _gfm_keep(c)).replace(" ", "-")


class GfmSlugger:
    """문서 하나의 헤더 앵커 발급기 — 같은 슬러그가 다시 나오면 -1, -2 … (github-slugger)."""

    def __init__(self):
        self.occurrences: dict[str, int] = {}

    def slug(self, text: str) -> str:
        base = result = gfm_slug(text)
        while result in self.occurrences:
            self.occurrences[base] += 1
            result = f"{base}-{self.occurrences[base]}"
        self.occurrences[result] = 0
        return result


def md_headings(text: str) -> list[dict]:
    """문서의 ATX 헤더 (펜스 밖) + 렌더러가 붙이는 자동 앵커 id.

    merge(index·문서 안 링크)와 verify(링크 검사)가 공유하는 유일한 슬러거다.
    """
    lines = text.splitlines()
    mask = fence_mask(lines)
    slugger = GfmSlugger()
    out = []
    for i, ln in enumerate(lines):
        if mask[i]:
            continue
        h = atx_heading(ln)
        if not h:
            continue
        title = heading_plain(h[1])
        out.append({"line": i + 1, "level": h[0], "title": title, "id": slugger.slug(title)})
    return out


def heading_ids(text: str) -> set[str]:
    return {unicodedata.normalize("NFC", h["id"]) for h in md_headings(text)}


LEGACY_HEADER_ANCHOR_RE = re.compile(r"[ \t]*<!--\s*v=(\d+)\s+t=(\d+)\s*-->")


def section_mark(lines: list[str], idx: int, mask: list[bool] | None = None) -> dict | None:
    """헤더(lines[idx]) 의 시간 표지. 시간 표지가 없는 헤더면 None.

    우선순위: 헤더 아래 `[//]: # (v=N t=N)` > 레거시 헤더 끝 `<!-- v=N t=N -->` >
    헤더 바로 아래 ▶ 링크. 반환 {v, t, source, link: {id, t}|None,
    bad: [{line(0-기반), msg}] — 문법 오류}.
    v 가 ▶ 링크에서만 오면 None — 영상 ID → 번호 대조는 호출자가 한다(video_ids).
    """
    v = t = source = None
    bad: list[dict] = []
    lm = LEGACY_HEADER_ANCHOR_RE.search(lines[idx])
    if lm:
        v, t, source = int(lm.group(1)), int(lm.group(2)), "legacy"
    link = None
    for j in range(idx + 1, min(len(lines), idx + 4)):
        ln = lines[j]
        if not ln.strip():
            continue
        if (mask and mask[j]) or atx_heading(ln):
            break
        note = parse_hidden_note(ln)
        if note is not None:
            am = ANCHOR_NOTE_RE.match(note)
            if am:
                v, t, source = int(am.group(1)), int(am.group(2)), "note"
            elif re.match(r"^[vt]=", note):
                bad.append({"line": j, "msg": f"앵커 주석 문법 오류: {ln.strip()[:60]}"})
            continue
        if ln.lstrip().startswith("[▶"):
            pm = PLAY_LINK_RE.match(ln.lstrip())
            if pm:
                link = {"id": pm.group("id1") or pm.group("id2"),
                        "t": int(pm.group("t1") or pm.group("t2"))}
            else:
                bad.append({"line": j, "msg": f"▶ 링크 문법 오류: {ln.strip()[:60]}"})
        break
    if source is None and link:
        t, source = link["t"], "link"
    if source is None and not bad:
        return None
    return {"v": v, "t": t, "source": source, "link": link, "bad": bad}


# 원시 HTML — CommonMark 의 raw HTML 중 docs 에 나타날 수 있는 것.
# 자동 링크 `<https://…>` · `<a@b.c>` 와 엔티티 `&lt;` 는 HTML 이 아니다.
_RAW_HTML_RE = re.compile(
    r"<!--(?:.*?-->|.*$)"                                                  # 주석
    r"|<(?P<etag>[A-Za-z][A-Za-z0-9-]*)(?:\s[^<>]*)?>\s*</(?P=etag)\s*>"   # 빈 요소 <a id></a>
    r"|<(?P<close>/)?(?P<tag>[A-Za-z][A-Za-z0-9-]*)(?:\s[^<>]*)?/?>"       # 여는·닫는 태그
    r"|<![A-Za-z][^>]*>|<\?.*?\?>|<!\[CDATA\[")


def raw_html(text: str, allow: frozenset[str] | set[str] = frozenset()) -> list[dict]:
    """펜스·인라인 코드 밖의 원시 HTML 조각 [{line, html}]. allow = 허용 태그 이름(소문자)."""
    lines = text.splitlines()
    mask = fence_mask(lines)
    hits = []
    for i, ln in enumerate(lines):
        if mask[i] or "<" not in ln:
            continue
        s = CODE_SPAN_RE.sub(lambda m: " " * len(m.group(0)), ln)
        for m in _RAW_HTML_RE.finditer(s):
            tag = (m.group("etag") or m.group("tag") or "").lower()
            if tag and tag in allow:
                continue
            hits.append({"line": i + 1, "html": ln[m.start():m.end()][:80]})
    return hits


def hidden_note_problems(text: str) -> list[dict]:
    """렌더링에 노출되는 숨김 주석 [{line, msg}].

    `[//]: # (…)` 는 (1) 0열에서 시작하는 단독 줄이고 (2) title 규칙을 지키며
    (3) 앞 줄이 빈 줄·헤더·다른 숨김 주석·펜스 끝일 때만 숨겨진다. 문단·목록·인용·
    표 바로 다음 줄에 붙으면 그 블록의 이어쓰기가 되어 글자 그대로 보인다.
    """
    lines = text.splitlines()
    mask = fence_mask(lines)
    out = []
    for i, ln in enumerate(lines):
        if mask[i] or not HIDDEN_NOTE_HINT_RE.search(ln):
            continue
        s = CODE_SPAN_RE.sub("", ln)
        if not HIDDEN_NOTE_HINT_RE.search(s):
            continue
        if parse_hidden_note(ln) is None:
            hint = (" — 괄호가 들어가면 큰따옴표로 감쌀 것: [//]: # \"src: … (…)\""
                    if re.match(r"^\[//\]: # \(", ln) else "")
            out.append({"line": i + 1, "msg": f"형식 오류로 렌더링에 노출됨{hint}: {ln.strip()[:60]}"})
            continue
        prev = lines[i - 1] if i > 0 else ""
        if (prev.strip() and not atx_heading(prev) and parse_hidden_note(prev) is None
                and not (mask[i - 1] and _FENCE_CLOSE_RE.match(prev))):
            out.append({"line": i + 1,
                        "msg": f"앞 줄에 빈 줄 없이 붙어 렌더링에 노출됨: {ln.strip()[:60]}"})
    return out


def sections_from_md(md_path: Path) -> list[dict]:
    """섹션(H2/H3) 헤더와 그 시간 표지를 추출 (section_mark — 새 형식·레거시 모두)."""
    lines = md_path.read_text(encoding="utf-8").splitlines()
    mask = fence_mask(lines)
    sections = []
    for i, line in enumerate(lines):
        if mask[i]:
            continue
        h = atx_heading(line)
        if not h or h[0] not in (2, 3):
            continue
        mark = section_mark(lines, i, mask)
        if not mark or mark["t"] is None:
            continue
        title = unicodedata.normalize("NFC", LEGACY_HEADER_ANCHOR_RE.sub("", h[1]).strip())
        sections.append({"title": title, "v": mark["v"], "t": mark["t"]})
    return sections


# ── migrate-html: 기존 docs/ 의 원시 HTML 을 새 형식으로 (merge 재실행 없이) ────
#
# 손으로 보정한 docs/ 를 다시 merge 하면 보정이 날아간다. 그래서 기계용 조각만
# 결정론으로 옮기고 본문 글자는 건드리지 않는다:
#   <a id="X"></a> + 헤더      → 삭제, 링크의 #X 는 그 헤더의 GFM 앵커로
#   헤더 끝 <!-- v=N t=N -->   → 삭제 (▶ 링크와 다르거나 없으면 헤더 아래 [//]: # (v=N t=N))
#   본문·표 안 <!-- v=N t=N --> → 보이는 ▶ 링크
#   <!-- src: … --> 등 주석    → 그 블록 뒤 독립 줄 [//]: # (src: …)
# 다른 원시 HTML(<details>, 문장 속 <a id> 등)은 의도를 알 수 없어 그대로 두고 보고한다.
# 안전장치: 주석·▶ 링크·링크 대상을 뺀 보이는 글자가 전후로 같지 않으면 쓰지 않는다.

A_ID_LINE_RE = re.compile(r"^\s*<a\s+(?:id|name)\s*=\s*\"([^\"]+)\"\s*>\s*</a>\s*$")
_COMMENT_SPAN_RE = re.compile(r"[ \t]*<!--(.*?)-->[ \t]*")
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
_FRAG_LINK_RE = re.compile(r"(\]\()([^)\s#]*)#([^)\s]+)(\))")


class MigrateError(Exception):
    pass


def _join_multiline_comments(lines: list[str]) -> list[str]:
    """펜스 밖에서 여러 줄에 걸친 <!-- … --> 를 한 줄로 합친다."""
    mask = fence_mask(lines)
    out: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        if not mask[i] and "<!--" in ln and "-->" not in ln[ln.rfind("<!--"):]:
            j = i + 1
            while j < len(lines) and not mask[j] and "-->" not in lines[j]:
                j += 1
            if j < len(lines) and not mask[j]:
                out.append(" ".join([ln.rstrip()] + [x.strip() for x in lines[i + 1:j + 1]]))
                i = j + 1
                continue
        out.append(ln)
        i += 1
    return out


def _lift_comments(line: str, vids: dict[int, str], notes: list[str], stats: dict) -> str:
    """줄 안의 HTML 주석을 걷어낸다 — 앵커는 ▶ 링크로, 나머지는 notes 로."""
    spans: list[str] = []

    def hide(m):
        spans.append(m.group(0))
        return f"\x00{len(spans) - 1}\x00"

    work = CODE_SPAN_RE.sub(hide, line)          # 인라인 코드 속 <!-- --> 는 글자다
    lead = re.match(r"[ \t]*", work).group(0)
    rest = work[len(lead):]
    out: list[str] = []
    pos = 0
    for m in _COMMENT_SPAN_RE.finditer(rest):
        out.append(rest[pos:m.start()])
        acc = "".join(out)
        has_left = bool(acc.strip())
        has_right = bool(re.sub(r"<!--.*?-->", "", rest[m.end():]).strip())
        sep = " " if has_left and not acc.endswith((" ", "\t")) else ""
        body = " ".join(m.group(1).split())
        am = ANCHOR_NOTE_RE.match(body)
        if am:
            v, t = int(am.group(1)), int(am.group(2))
            if v in vids:
                out.append(sep + play_link(vids[v], t) + (" " if has_right else ""))
                stats["inline_anchor_link"] += 1
            else:
                out.append(m.group(0))
                stats["unresolved"].append(f"영상 ID 를 모르는 앵커 v={v}: {m.group(0).strip()}")
        else:
            notes.append(body)
            out.append(" " if (sep and has_right) else "")
        pos = m.end()
    out.append(rest[pos:])
    res = lead + "".join(out)
    return re.sub(r"\x00(\d+)\x00", lambda m: spans[int(m.group(1))], res)


def migrate_md_text(text: str, vids: dict[int, str]) -> tuple[str, dict]:
    """문서 하나를 새 형식으로. 반환 (새 텍스트, 통계 — a_ids: [(옛 id, 헤더 순번)])."""
    stats = {"a_id": 0, "header_anchor": 0, "header_anchor_note": 0,
             "inline_anchor_link": 0, "notes": 0, "a_ids": [], "unresolved": []}
    trailing_nl = text.endswith("\n")
    lines = _join_multiline_comments(text.splitlines())
    mask = fence_mask(lines)
    n = len(lines)

    def next_nonblank(k):
        while k < n and not lines[k].strip():
            k += 1
        return k

    # 1) 줄 분류 — (kind, line, notes)
    items: list[tuple[str, str, list[str]]] = []
    heading_no = -1
    for i, ln in enumerate(lines):
        if mask[i]:
            items.append(("fence", ln, []))
            continue
        if not ln.strip():
            items.append(("blank", ln, []))
            continue
        h = atx_heading(ln)
        if h:
            heading_no += 1
            notes: list[str] = []
            lm = LEGACY_HEADER_ANCHOR_RE.search(ln)
            head = ln
            if lm:
                v, t = int(lm.group(1)), int(lm.group(2))
                head = (ln[:lm.start()] + ln[lm.end():]).rstrip()
                stats["header_anchor"] += 1
                mark = section_mark(lines, i, mask)
                link = mark["link"] if mark else None
                same = (link and vids.get(v) == link["id"] and link["t"] == t)
                if not same and not (mark and mark["source"] == "note"):
                    notes.append(f"v={v} t={t}")     # ▶ 링크로 복원할 수 없는 기계 앵커는 보존
                    stats["header_anchor_note"] += 1
            head = _lift_comments(head, vids, notes, stats).rstrip()
            items.append(("heading", head, notes))
            continue
        am = A_ID_LINE_RE.match(ln)
        if am:
            k = next_nonblank(i + 1)
            if k < n and not mask[k] and atx_heading(lines[k]):
                stats["a_id"] += 1
                stats["a_ids"].append((am.group(1), heading_no + 1))
                items.append(("drop", ln, []))
                continue
            stats["unresolved"].append(f"헤더가 뒤따르지 않는 앵커 {ln.strip()} (줄 {i + 1})")
            items.append(("text", ln, []))
            continue
        if "<!--" not in ln:
            items.append(("text", ln, []))
            continue
        notes = []
        clean = _lift_comments(ln, vids, notes, stats)
        if notes and not clean.strip():
            items.append(("notes", "", notes))
        else:
            items.append(("text", clean.rstrip() if notes else clean, notes))

    # 2) 조립 — 블록(빈 줄로 끝나는 줄 묶음) 단위로 숨김 주석을 블록 뒤에 둔다
    res: list[str] = []
    pending: list[str] = []
    in_run = run_is_list = need_blank = skip_blank = False

    def flush():
        nonlocal pending, need_blank
        if pending:
            if res and res[-1].strip():
                res.append("")
            res.extend(hidden_note(b) for b in pending)
            stats["notes"] += len(pending)
            pending = []
            need_blank = True

    def list_continues(k: int) -> bool:
        j = k
        while j < len(items) and items[j][0] == "blank":
            j += 1
        if j >= len(items) or items[j][0] != "text":
            return False
        nxt = items[j][1]
        return bool(_LIST_ITEM_RE.match(nxt) or re.match(r"^(?: {2,}|\t)\S", nxt))

    def blank_if_needed():
        nonlocal need_blank
        if need_blank:
            res.append("")
            need_blank = False

    for k, (kind, ln, notes) in enumerate(items):
        if kind == "drop":
            skip_blank = not res or not res[-1].strip()
            continue
        if kind == "blank":
            if skip_blank:
                skip_blank = False
                continue
            if in_run and not (run_is_list and list_continues(k)):
                flush()
                in_run = False
            need_blank = False
            res.append(ln)
            continue
        skip_blank = False
        if kind == "notes":
            if in_run:
                flush()
                in_run = False
            if res and res[-1].strip() and parse_hidden_note(res[-1]) is None:
                res.append("")
            res.extend(hidden_note(b) for b in notes)
            stats["notes"] += len(notes)
            need_blank = True
            continue
        if kind == "fence":
            starting = k == 0 or items[k - 1][0] != "fence"
            if starting and in_run and not (run_is_list and re.match(r"^(?: {2,}|\t)", ln)):
                flush()                      # 문단 바로 뒤에 붙은 펜스 — 주석은 펜스 앞에
                in_run = False
            if starting:
                blank_if_needed()
            res.append(ln)
            continue
        if kind == "heading":
            if in_run:
                flush()
                in_run = False
            blank_if_needed()
            res.append(ln)
            if notes:
                # 헤더 바로 다음 줄의 정의는 숨겨진다 (헤더는 한 줄짜리 블록)
                res.extend(hidden_note(b) for b in notes)
                stats["notes"] += sum(1 for b in notes if not ANCHOR_NOTE_RE.match(b))
            continue
        blank_if_needed()
        if not in_run:
            in_run, run_is_list = True, bool(_LIST_ITEM_RE.match(ln))
        res.append(ln)
        pending.extend(notes)
    flush()
    out = "\n".join(res)
    if trailing_nl or not res:
        out += "\n"
    return out, stats


def _visible_text(text: str) -> str:
    """migrate 안전장치용 — 숨김 주석·HTML 주석·<a id>·▶ 링크·링크 대상을 뺀 글자."""
    lines = re.sub(r"<!--.*?-->", " ", text, flags=re.S).splitlines()
    mask = fence_mask(lines)
    keep = []
    for i, ln in enumerate(lines):
        if not mask[i]:
            if parse_hidden_note(ln) is not None or A_ID_LINE_RE.match(ln):
                continue
            ln = re.sub(r"\[▶[^\]]*\]\([^)]*\)", " ", ln)
            ln = re.sub(r"\]\([^)]*\)", "]", ln)
        keep.append(ln)
    return " ".join(" ".join(keep).split())


def migrate_html(course: dict, dry_run: bool = False, now: datetime | None = None) -> dict:
    """docs/*.md 를 새 형식으로 옮긴다. 멱등 — 바꿀 것이 없으면 아무것도 쓰지 않는다."""
    from urllib.parse import unquote

    docs = Path(course["paths"]["docs"])
    build = Path(course["paths"]["build"])
    allow = frozenset(course.get("verify", {}).get("allow_html_tags") or [])
    manifests = []
    for mp in sorted(build.glob("ch*/manifest.json")):
        try:
            manifests.append(json.loads(mp.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    vids = video_ids(course, manifests)
    nfc = lambda s: unicodedata.normalize("NFC", s)  # noqa: E731

    files = sorted(p for p in docs.glob("*.md") if p.is_file())
    before = {p: p.read_text(encoding="utf-8") for p in files}
    after: dict[Path, str] = {}
    stats: dict[Path, dict] = {}
    id_maps: dict[Path, dict[str, str]] = {}
    heads_by: dict[Path, list[dict]] = {}
    for p in files:
        new, st = migrate_md_text(before[p], vids)
        heads = md_headings(new)
        heads_by[p.resolve()] = heads
        id_maps[p.resolve()] = {nfc(old): heads[idx]["id"] for old, idx in st.pop("a_ids")
                                if idx < len(heads)}
        after[p], stats[p] = new, st

    # 옛 고정 슬러그(manifest sections · slugify)로 걸린 링크의 복구용 대조표
    by_title: dict[str, str] = {}
    for mf in manifests:
        for s in mf.get("sections") or []:
            by_title.setdefault(nfc(s.get("title", "")), s.get("slug", ""))

    def rewrite(p: Path, text: str) -> tuple[str, int, int]:
        n_map = n_fallback = 0
        lines = text.split("\n")
        mask = fence_mask(lines)
        for i, ln in enumerate(lines):
            if mask[i] or "#" not in ln:
                continue

            def sub(m):
                nonlocal n_map, n_fallback
                path_part, frag = m.group(2), nfc(unquote(m.group(3)))
                if path_part.startswith(("http://", "https://", "mailto:")):
                    return m.group(0)
                dest = p.resolve() if not path_part else (p.parent / unquote(path_part)).resolve()
                if dest not in id_maps:
                    return m.group(0)
                heads = heads_by[dest]
                valid = {nfc(h["id"]) for h in heads}
                if frag in valid:
                    return m.group(0)
                new = id_maps[dest].get(frag)
                if new:
                    n_map += 1
                else:
                    cands = [h["id"] for h in heads
                             if frag in (slugify(h["title"]), by_title.get(nfc(h["title"])))]
                    if len(cands) != 1:
                        return m.group(0)
                    new = cands[0]
                    n_fallback += 1
                return f"{m.group(1)}{m.group(2)}#{new}{m.group(4)}"

            lines[i] = _FRAG_LINK_RE.sub(sub, ln)
        return "\n".join(lines), n_map, n_fallback

    report = []
    changed: list[Path] = []
    for p in files:
        new, n_map, n_fb = rewrite(p, after[p])
        after[p] = new
        if _visible_text(before[p]) != _visible_text(new):
            a, b = _visible_text(before[p]), _visible_text(new)
            k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            raise MigrateError(f"{p.name}: 보이는 본문이 바뀌는 변환 — 중단 "
                               f"(…{a[max(0, k - 30):k + 30]!r} ≠ …{b[max(0, k - 30):k + 30]!r})")
        st = stats[p]
        is_changed = new != before[p]
        if is_changed:
            changed.append(p)
        report.append({
            "file": p.name, "changed": is_changed,
            "html_before": len(raw_html(before[p], allow)), "html_after": len(raw_html(new, allow)),
            "a_id_removed": st["a_id"], "header_anchor_removed": st["header_anchor"],
            "header_anchor_kept_as_note": st["header_anchor_note"],
            "inline_anchor_to_link": st["inline_anchor_link"], "hidden_notes": st["notes"],
            "links_rewritten": n_map, "links_recovered": n_fb,
            "unresolved": st["unresolved"] + [f"남은 원시 HTML {h['line']}행: {h['html']}"
                                              for h in raw_html(new, allow)],
        })

    backup = None
    if changed and not dry_run:
        now = now or datetime.now()
        backup = build / "review" / now.strftime("%Y%m%d") / f"migrate-html-{now.strftime('%H%M%S')}"
        n = 2
        while backup.exists():
            backup = backup.with_name(f"migrate-html-{now.strftime('%H%M%S')}-{n}")
            n += 1
        backup.mkdir(parents=True)
        for p in changed:
            (backup / p.name).write_text(before[p], encoding="utf-8")
        for p in changed:
            p.write_text(after[p], encoding="utf-8")
    return {
        "dry_run": dry_run, "docs": str(docs), "backup": str(backup) if backup else None,
        "changed": [p.name for p in changed],
        "html_before": sum(r["html_before"] for r in report),
        "html_after": sum(r["html_after"] for r in report),
        "files": report,
        "_diff": {p.name: (before[p], after[p]) for p in changed},
    }


def sections_sync(ws: Path, course: dict, ch: str, notes: Path | None) -> dict:
    """notes.md 의 섹션 헤더를 manifest.sections 에 동기화.

    기존 슬러그는 t(±5초) 매칭으로 재사용해 문서 간 링크를 불변으로 유지한다.
    """
    build = Path(course["paths"]["build"])
    manifest_path = build / ch / "manifest.json"
    if not manifest_path.exists():
        raise CourseError(f"{manifest_path} 없음 — 전처리(manifest 단계)를 먼저 실행하세요")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    existing = manifest.get("sections") or []

    notes = notes or (build / ch / "notes.md")
    if not notes.exists():
        raise CourseError(f"{notes} 없음")

    used = set()
    new_sections = []
    for sec in sections_from_md(notes):
        slug = None
        for old in existing:
            if abs(old.get("t", -999) - sec["t"]) <= SLUG_TOLERANCE_SEC and old["slug"] not in used:
                slug = old["slug"]
                break
        if slug is None:
            base = slugify(sec["title"])
            slug, n = base, 2
            while slug in used:
                slug, n = f"{base}-{n}", n + 1
        used.add(slug)
        new_sections.append({"slug": slug, "title": sec["title"], "t": sec["t"]})

    manifest["sections"] = sorted(new_sections, key=lambda s: s["t"])
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {"sections": manifest["sections"], "manifest": str(manifest_path)}


# ── CLI ─────────────────────────────────────────────────────────────────

def main(argv=None):
    ap = argparse.ArgumentParser(prog="l2m.py", description=__doc__)
    ap.add_argument("--workspace", "-C", help="워크스페이스 경로 (기본: cwd 상향 탐색)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("validate")
    sub.add_parser("config")
    sub.add_parser("paths")

    p = sub.add_parser("get")
    p.add_argument("key", help="점 표기 키 (예: paths.build, videos.0.url)")

    p = sub.add_parser("materials")
    p.add_argument("--ch")
    p.add_argument("--role", choices=["reference", "fill", "asset"],
                   help="유효 role 기준 (reference 선언 + 빈칸 검출 = fill)")

    p = sub.add_parser("blanks", help="빈칸(스텁) 셀 검출 — 하나라도 있으면 exit 1")
    p.add_argument("paths", nargs="+")
    p.add_argument("--kind", choices=["notebook", "code"])

    p = sub.add_parser("fill-audit", help="채운 실습의 근거 감사 — 미표기 셀·미표식 리터럴 있으면 exit 1")
    p.add_argument("ch")

    p = sub.add_parser("fill-context", help="빈칸·의심 셀별 전사 창 + OCR 프레임 슬라이스 (markdown)")
    p.add_argument("ch")
    p.add_argument("--notebook", help="대상 노트북 (기본: 챕터의 fill 자료 첫 번째)")
    p.add_argument("--cells", help="셀 번호 쉼표 목록 (기본: 검출된 빈칸+의심 셀 전부)")
    p.add_argument("--after", type=int, help="이 절대 초 이후만 검색 (앞 셀의 t)")
    p.add_argument("--window", type=int, default=240)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("write-back", help="채운 완성본을 sources/ 원본 자리에 되돌려 씀 (fill.write_back: in_place 일 때)")
    p.add_argument("ch")
    p.add_argument("--restore", action="store_true", help="백업(fill.backup)에서 원본 복원")
    p.add_argument("--force", action="store_true", help="fill.write_back 이 none 이어도 실행")

    p = sub.add_parser("limit-wait", help="429 결과 json 의 리셋 문구 → 대기 초 (못 읽으면 exit 1)")
    p.add_argument("--result-json")
    p.add_argument("--text")

    p = sub.add_parser("stage-check", help="커맨드 산출물 존재 검사 — 미비면 exit 1")
    p.add_argument("ch")
    p.add_argument("command", choices=["ingest", "fill-materials", "make-notes", "merge", "verify"])

    p = sub.add_parser("chapters")
    p.add_argument("--ids", action="store_true", help="챕터 id 만 한 줄씩 출력")

    p = sub.add_parser("model")
    p.add_argument("command")

    p = sub.add_parser("fingerprint")
    p.add_argument("paths", nargs="+")

    p = sub.add_parser("state")
    p.add_argument("action", choices=["check", "mark", "get", "clear"])
    p.add_argument("scope", nargs="?")
    p.add_argument("stage", nargs="?")
    p.add_argument("--in", dest="fp", default="")

    p = sub.add_parser("snapshot-sources")
    p.add_argument("--check", action="store_true")

    p = sub.add_parser("sections-sync")
    p.add_argument("ch")
    p.add_argument("--notes")

    p = sub.add_parser("notes-ratio", help="notes 본문(마크업 제외) / transcript 글자수 — make-notes 분량 측정의 정본")
    p.add_argument("ch")

    p = sub.add_parser("anchors", help="헤더 목록 + GFM 자동 앵커 id (index·문서 안 링크는 이 id 로)")
    p.add_argument("paths", nargs="+")

    sub.add_parser("index-policy",
                   help="docs/index.md 를 만들지 — output.index (auto: 챕터 문서 2개 이상일 때만)")

    p = sub.add_parser("migrate-html",
                       help="docs/ 의 원시 HTML(<a id>·<!-- -->)을 새 형식으로 — 멱등, 백업 후 쓰기")
    p.add_argument("--dry-run", action="store_true", help="쓰지 않고 바뀔 내용만 보고")
    p.add_argument("--diff", action="store_true", help="unified diff 를 stderr 로")

    p = sub.add_parser("slugify")
    p.add_argument("--gfm", action="store_true",
                   help="헤더 앵커(GFM 자동 슬러그, 중복 접미사 없음) — 기본은 파일명용 고정 슬러그")
    p.add_argument("text")

    args = ap.parse_args(argv)

    if args.cmd == "slugify":
        print(gfm_slug(heading_plain(args.text)) if args.gfm else slugify(args.text))
        return
    if args.cmd == "anchors":
        out = []
        for raw in args.paths:
            text = Path(raw).read_text(encoding="utf-8")
            lines = text.splitlines()
            mask = fence_mask(lines)
            heads = md_headings(text)
            for h in heads:
                mark = section_mark(lines, h["line"] - 1, mask)
                h["t"] = mark["t"] if mark else None
            out.append({"file": raw, "headings": heads})
        print(json.dumps(out if len(out) > 1 else out[0], ensure_ascii=False, indent=2))
        return
    if args.cmd == "blanks":
        reports = []
        for raw in args.paths:
            try:
                reports.append(detect_blanks(Path(raw), args.kind))
            except (OSError, ValueError) as e:
                die(f"{raw}: 읽기/파싱 실패 ({e})")
        print(json.dumps(reports, ensure_ascii=False, indent=2))
        sys.exit(1 if any(r["blanks"] for r in reports) else 0)

    if args.cmd == "limit-wait":
        text = args.text or ""
        if args.result_json:
            try:
                d = json.loads(Path(args.result_json).read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                die(f"{args.result_json}: {e}")
            text = " ".join(str(d.get(k, "")) for k in ("result", "error", "message"))
            if d.get("api_error_status") not in (429, "429") and "limit" not in text.lower():
                die("429/한도 오류가 아님", 1)
        secs = limit_wait_seconds(text)
        if secs is None:
            die("리셋 시각을 읽을 수 없음", 1)
        print(secs)
        return

    try:
        ws = find_workspace(args.workspace)
        course = load_course(ws)
    except CourseError as e:
        die(str(e))

    def emit(obj):
        print(json.dumps(obj, ensure_ascii=False, indent=2))

    if args.cmd == "validate":
        entries = resolve_materials(ws, course, None, None)
        promoted = promoted_materials(entries)
        notice_promotions(entries)
        emit({
            "ok": True,
            "workspace": str(ws),
            "schema_version": SCHEMA_VERSION,
            "title": course.get("title"),
            "videos": len(course["videos"]),
            "content_type": course["content_type"],
            "materials": len(course["materials"]),
            "material_files": {r: sum(1 for e in entries if e["role"] == r)
                               for r in ("reference", "fill", "asset")},
            "promoted_to_fill": [{"file": e["file"], "blanks": e["blanks"]} for e in promoted],
            "demoted_to_reference": [e["file"] for e in demoted_materials(entries)],
            "paths": course["paths"],
        })
    elif args.cmd == "config":
        emit({"workspace": str(ws), **course})
    elif args.cmd == "get":
        node = {"workspace": str(ws), **course}
        for part in args.key.split("."):
            try:
                node = node[int(part)] if isinstance(node, list) else node[part]
            except (KeyError, IndexError, ValueError, TypeError):
                die(f"설정 키 없음: {args.key}")
        print(node if isinstance(node, (str, int, float, bool)) else json.dumps(node, ensure_ascii=False))
    elif args.cmd == "paths":
        emit(course["paths"])
    elif args.cmd == "materials":
        entries = resolve_materials(ws, course, args.ch, args.role)
        notice_promotions(entries)
        emit(entries)
    elif args.cmd == "write-back":
        try:
            res = write_back(ws, course, args.ch, restore=args.restore, force=args.force)
        except (OSError, CourseError) as e:
            die(str(e))
        emit(res)
    elif args.cmd == "fill-audit":
        reports = fill_audit(ws, course, args.ch)
        emit(reports)
        sys.exit(0 if audit_ok(reports) else 1)  # fill 자료 없음([]) 은 통과
    elif args.cmd == "fill-context":
        if args.notebook:
            nbp = Path(args.notebook)
        else:
            fills = [m for m in resolve_materials(ws, course, args.ch, "fill")
                     if m["chapter"] == args.ch and m["kind"] == "notebook"]
            if not fills:
                die(f"{args.ch}: fill 노트북 없음", 1)
            nbp = Path(fills[0]["file"])
        wanted = [int(x) for x in args.cells.split(",")] if args.cells else None
        ctx = fill_context(course, args.ch, nbp, wanted, args.after, args.window)
        if args.json:
            emit(ctx)
        else:
            mp = Path(course["paths"]["build"]) / args.ch / "manifest.json"
            vid = ""
            if mp.exists():
                vid = (json.loads(mp.read_text(encoding="utf-8")).get("video") or {}).get("id", "")
            print(render_fill_context(ctx, vid))
    elif args.cmd == "stage-check":
        try:
            res = stage_check(ws, course, args.ch, args.command)
        except CourseError as e:
            die(str(e))
        emit(res)
        sys.exit(0 if res["ok"] else 1)
    elif args.cmd == "chapters":
        cp = Path(course["paths"]["build"]) / "chapters.json"
        if cp.exists():
            data = json.loads(cp.read_text(encoding="utf-8"))
        else:
            die("챕터 미확정 — preprocess.sh 의 chapters 단계를 먼저 실행하세요", 2)
        if args.ids:
            for c in data["chapters"]:
                print(c["id"])
        else:
            emit(data)
    elif args.cmd == "model":
        aliases = {**DEFAULT_MODEL_ALIASES, **(course.get("model_aliases") or {})}
        raw = (course.get("models") or {}).get(args.command, "high")
        print(aliases.get(raw, raw))
    elif args.cmd == "fingerprint":
        print(fingerprint([Path(p) for p in args.paths]))
    elif args.cmd == "state":
        state = state_load(course)
        if args.action == "get":
            emit(state)
            return
        if args.action == "clear":
            if not args.scope:
                die("state clear 는 <scope> [stage] 가 필요합니다")
            if args.stage:
                removed = state.get(args.scope, {}).pop(args.stage, None) is not None
            else:
                removed = state.pop(args.scope, None) is not None
            state_save(course, state)
            print(f"cleared: {args.scope}/{args.stage or '*'}" if removed
                  else f"기록 없음: {args.scope}/{args.stage or '*'}")
            return
        if not (args.scope and args.stage):
            die("state check|mark 는 <scope> <stage> 가 필요합니다")
        entry = state.get(args.scope, {}).get(args.stage)
        if args.action == "check":
            ok = bool(entry and entry.get("done") and entry.get("in") == args.fp)
            print("done" if ok else "pending")
            sys.exit(0 if ok else 1)
        state.setdefault(args.scope, {})[args.stage] = {"in": args.fp, "done": now_iso()}
        state_save(course, state)
    elif args.cmd == "snapshot-sources":
        src = Path(course["paths"]["sources"])
        snap_path = Path(course["paths"]["build"]) / "sources.hashes.json"
        current = {
            f.relative_to(src).as_posix(): sha256_file(f) for f in iter_files(src)
        }
        if args.check:
            if not snap_path.exists():
                die("sources 스냅샷 없음 — snapshot-sources 를 먼저 실행하세요", 1)
            snap = json.loads(snap_path.read_text(encoding="utf-8"))
            diff = {
                "modified": sorted(k for k in snap if k in current and snap[k] != current[k]),
                "removed": sorted(k for k in snap if k not in current),
                "added": sorted(k for k in current if k not in snap),
            }
            emit(diff)
            sys.exit(2 if (diff["modified"] or diff["removed"]) else 0)
        snap_path.parent.mkdir(parents=True, exist_ok=True)
        snap_path.write_text(
            json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        emit({"snapshot": str(snap_path), "files": len(current)})
    elif args.cmd == "notes-ratio":
        res = notes_ratio(course, args.ch)
        if res is None:
            die(f"{args.ch}: notes.md 또는 transcript.txt 없음", 1)
        emit(res)
    elif args.cmd == "sections-sync":
        try:
            emit(sections_sync(ws, course, args.ch, Path(args.notes) if args.notes else None))
        except CourseError as e:
            die(str(e))
    elif args.cmd == "index-policy":
        emit(index_policy(course))
    elif args.cmd == "migrate-html":
        import difflib
        try:
            res = migrate_html(course, dry_run=args.dry_run)
        except (MigrateError, OSError) as e:
            die(str(e), 2)
        diffs = res.pop("_diff")
        if args.diff:
            for name, (a, b) in diffs.items():
                sys.stderr.writelines(difflib.unified_diff(
                    a.splitlines(keepends=True), b.splitlines(keepends=True),
                    f"a/{name}", f"b/{name}"))
        emit(res)
        sys.exit(1 if res["html_after"] else 0)  # 옮기지 못한 원시 HTML 이 남으면 1


if __name__ == "__main__":
    main()
