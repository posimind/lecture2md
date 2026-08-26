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
  l2m.py materials [--ch chN] [--role R] # 자료 글롭 해석 + 챕터 매핑
  l2m.py chapters                        # 확정된 챕터 경계 JSON
  l2m.py model <command>                 # 커맨드별 모델 라우팅 해석
  l2m.py fingerprint <path...>           # 증분 처리용 지문
  l2m.py state check <scope> <stage> --in FP   # 완료+지문일치 → exit 0
  l2m.py state mark  <scope> <stage> --in FP   # 단계 완료 기록
  l2m.py snapshot-sources [--check]      # sources/ 해시 스냅샷 생성/대조
  l2m.py sections-sync <chN> [--notes P] # notes.md 헤더 → manifest sections 동기화
  l2m.py slugify <text>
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
ANCHOR_RE = re.compile(r"<!--\s*v=(\d+)\s+t=(\d+)\s*-->")
HEADER_ANCHOR_RE = re.compile(
    r"^(#{2,3})\s+(.+?)\s*<!--\s*v=(\d+)\s+t=(\d+)\s*-->\s*$"
)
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
    if data["content_type"] not in ("code", "theory", "mixed"):
        raise CourseError(f"content_type={data['content_type']!r} (code|theory|mixed)")

    tr = data.setdefault("transcript", {})
    tr.setdefault("source", "auto")
    tr.setdefault("whisper_model", "mlx-community/whisper-large-v3-turbo")

    cap = data.setdefault("capture", {})
    cap.setdefault("tool", "crv")
    cap.setdefault("min_gap_sec", 2)
    cap.setdefault("dedup", "phash")

    out = data.setdefault("output", {})
    out.setdefault("split", "chapter")
    out.setdefault("max_chars_per_file", 60000)
    out.setdefault("filename", "{ch}-{nn}-{slug}.md")
    out.setdefault("index", True)
    out.setdefault("toc_depth", 2)
    out.setdefault("frame_images", "diagrams")
    if out["split"] not in ("chapter", "section"):
        raise CourseError(f"output.split={out['split']!r} (chapter|section)")

    ver = data.setdefault("verify", {})
    ver.setdefault("notes_ratio", [0.5, 0.7])
    ver.setdefault("coverage_bucket_min", 5)
    # 전사 품질 임계치 (whisper 반복 루프·침묵 환각 검출)
    ver.setdefault("transcript_min_chars_per_min", 60)
    ver.setdefault("transcript_min_uniqueness", 0.5)
    ver.setdefault("transcript_max_top_share", 0.2)

    al = data.setdefault("align", {})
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

    data.setdefault("models", {})
    data.setdefault("chapters", "auto")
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


def resolve_materials(ws: Path, course: dict, ch: str | None, role: str | None) -> list[dict]:
    out = []
    for m in course["materials"]:
        if role and m["role"] != role:
            continue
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
            entry = {
                "kind": m["kind"],
                "role": m["role"],
                "map": m["map"],
                "file": str(f),
                "chapter": chapter,
            }
            if ch is None or chapter == ch or (chapter is None and m["map"] == "by_toc"):
                out.append(entry)
    return out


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


# ── 프레임 kind 1차 분류 (build_manifest 가 기록, 커맨드가 선별에 사용) ─

CODE_TOKEN_RE = re.compile(
    r"[{};]|::|->|=>|==|!=|</|/>"
    r"|\b(?:def|class|import|from|return|const|let|var|void|int|float|bool"
    r"|include|public|private|static|template|namespace|struct|enum|impl|fn"
    r"|for|while|try|except|catch)\b"
)


def classify_frame_kind(ocr_text: str | None, pdf_page: int | None) -> str:
    """프레임 결정론 1차 분류: slide / code / unknown.

    - slide: 슬라이드 pdf 페이지에 정렬됨 (align 결과 — 확정 신호)
    - code:  OCR 라인 다수가 코드 토큰을 포함 (보수적 휴리스틱)
    - unknown: 판단 유보 — 판서·데모·다이어그램 등, LLM 열람 후보

    확정 판단이 아니라 make-notes/add-frames 의 프레임 열람 비용을 줄이는
    힌트다. 애매하면 unknown 으로 남긴다.
    """
    if pdf_page:
        return "slide"
    if not ocr_text:
        return "unknown"
    lines = [ln for ln in ocr_text.splitlines() if ln.strip()]
    if len(lines) < 4:
        return "unknown"
    hits = sum(1 for ln in lines if CODE_TOKEN_RE.search(ln))
    return "code" if hits / len(lines) >= 0.4 else "unknown"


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


def sections_from_md(md_path: Path) -> list[dict]:
    """헤더 라인 말미의 기계 앵커 <!-- v=N t=N --> 를 섹션 목록으로 추출."""
    sections = []
    for line in md_path.read_text(encoding="utf-8").splitlines():
        m = HEADER_ANCHOR_RE.match(line)
        if m:
            title = unicodedata.normalize("NFC", m.group(2).strip())
            sections.append({"title": title, "v": int(m.group(3)), "t": int(m.group(4))})
    return sections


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
    p.add_argument("--role", choices=["reference", "fill", "asset"])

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

    p = sub.add_parser("slugify")
    p.add_argument("text")

    args = ap.parse_args(argv)

    if args.cmd == "slugify":
        print(slugify(args.text))
        return

    try:
        ws = find_workspace(args.workspace)
        course = load_course(ws)
    except CourseError as e:
        die(str(e))

    def emit(obj):
        print(json.dumps(obj, ensure_ascii=False, indent=2))

    if args.cmd == "validate":
        emit({
            "ok": True,
            "workspace": str(ws),
            "schema_version": SCHEMA_VERSION,
            "title": course.get("title"),
            "videos": len(course["videos"]),
            "content_type": course["content_type"],
            "materials": len(course["materials"]),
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
        emit(resolve_materials(ws, course, args.ch, args.role))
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
    elif args.cmd == "sections-sync":
        try:
            emit(sections_sync(ws, course, args.ch, Path(args.notes) if args.notes else None))
        except CourseError as e:
            die(str(e))


if __name__ == "__main__":
    main()
