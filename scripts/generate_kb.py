#!/usr/bin/env python3
"""Generate docs/KNOWLEDGE_BASE.md from live repository source files.

Uses only the Python standard library and a fingerprint cached in .git/kb-fingerprint
so hook invocations exit in milliseconds when no relevant files have changed.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

IGNORED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".codegraph",
    ".agent",
    ".agents",
    "test-results",
    "playwright-report",
}

WATCHED_ROOTS = ("backend", "frontend/src", "desktop", "docs", "scripts")
WATCHED_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".md", ".json", ".sh"}
OUTPUT_REL = Path("docs/KNOWLEDGE_BASE.md")


def _run_git(repo_root: Path, *args: str) -> str:
    try:
        res = subprocess.run(
            ["git", *args],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return res.stdout.strip() if res.returncode == 0 else ""
    except Exception:
        return ""


def _iter_source_files(repo_root: Path) -> list[Path]:
    files: list[Path] = []
    for rel_root in WATCHED_ROOTS:
        base = repo_root / rel_root
        if not base.exists():
            continue
        for root, dirs, filenames in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
            for name in sorted(filenames):
                p = Path(root) / name
                if p.suffix.lower() not in WATCHED_EXTS:
                    continue
                if p.relative_to(repo_root) == OUTPUT_REL:
                    continue
                files.append(p)
    return files


def _compute_fingerprint(repo_root: Path, files: list[Path]) -> str:
    h = hashlib.sha256()
    head = _run_git(repo_root, "rev-parse", "HEAD")
    h.update(f"HEAD:{head}\n".encode())
    for p in files:
        rel = p.relative_to(repo_root).as_posix()
        try:
            st = p.stat()
            h.update(f"{rel}:{st.st_size}:{st.st_mtime_ns}\n".encode())
        except OSError:
            continue
    return h.hexdigest()


def _py_docstring(path: Path) -> str:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
        doc = ast.get_docstring(tree) or ""
        return doc.splitlines()[0].strip() if doc else ""
    except Exception:
        return ""


def _extract_api_endpoints(app_py: Path) -> list[tuple[str, str, str, int]]:
    if not app_py.is_file():
        return []
    lines = app_py.read_text(encoding="utf-8", errors="ignore").splitlines()
    route_re = re.compile(r'@app\.(get|post|put|patch|delete)\(\s*["\']([^"\']+)["\']')
    def_re = re.compile(r"^\s*(?:async\s+)?def\s+([a-zA-Z0-9_]+)\s*\(")
    endpoints: list[tuple[str, str, str, int]] = []
    for i, line in enumerate(lines):
        m = route_re.search(line)
        if not m:
            continue
        method = m.group(1).upper()
        route = m.group(2)
        handler = ""
        for j in range(i + 1, min(i + 6, len(lines))):
            dm = def_re.match(lines[j])
            if dm:
                handler = dm.group(1)
                break
        endpoints.append((method, route, handler, i + 1))
    return endpoints


def _extract_db_tables(db_py: Path) -> list[tuple[str, list[str]]]:
    if not db_py.is_file():
        return []
    text = db_py.read_text(encoding="utf-8", errors="ignore")
    table_re = re.compile(
        r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+([a-zA-Z0-9_]+)\s*\((.*?)\);",
        re.S | re.I,
    )
    tables: list[tuple[str, list[str]]] = []
    for m in table_re.finditer(text):
        tname = m.group(1)
        body = m.group(2)
        cols: list[str] = []
        for raw_line in body.splitlines():
            line = raw_line.strip().rstrip(",")
            if not line or line.upper().startswith(("UNIQUE", "PRIMARY", "FOREIGN", "CHECK", "--")):
                continue
            col_name = line.split()[0]
            cols.append(col_name)
        tables.append((tname, cols))
    return tables


def _extract_ipc_channels(preload_js: Path, main_js: Path) -> list[str]:
    channels: set[str] = set()
    ipc_re = re.compile(r'ipc(?:Renderer|Main)\.(?:invoke|sendSync|on|handle)\(\s*["\']([^"\']+)["\']')
    for p in (preload_js, main_js):
        if p.is_file():
            for m in ipc_re.finditer(p.read_text(encoding="utf-8", errors="ignore")):
                channels.add(m.group(1))
    return sorted(channels)


def _generate_markdown(repo_root: Path) -> str:
    branch = _run_git(repo_root, "rev-parse", "--abbrev-ref", "HEAD") or "unknown"
    head_short = _run_git(repo_root, "rev-parse", "--short", "HEAD") or "uncommitted"
    head_msg = _run_git(repo_root, "log", "-1", "--pretty=%s") or ""
    recent_log = _run_git(repo_root, "log", "-n", "10", "--pretty=- `%h` %ad — %s", "--date=short")
    updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    endpoints = _extract_api_endpoints(repo_root / "backend/rwa_audit/api/app.py")
    tables = _extract_db_tables(repo_root / "backend/rwa_audit/db.py")
    ipc_channels = _extract_ipc_channels(repo_root / "desktop/preload.js", repo_root / "desktop/main.js")

    # Python modules
    py_modules: list[tuple[str, str]] = []
    pkg_dir = repo_root / "backend/rwa_audit"
    if pkg_dir.is_dir():
        for p in sorted(pkg_dir.rglob("*.py")):
            if "__pycache__" in p.parts or p.name == "__init__.py":
                continue
            rel = p.relative_to(repo_root).as_posix()
            py_modules.append((rel, _py_docstring(p) or "—"))

    # Frontend pages & components
    fe_pages = sorted(
        p.relative_to(repo_root).as_posix()
        for p in (repo_root / "frontend/src/pages").glob("*.tsx")
    ) if (repo_root / "frontend/src/pages").is_dir() else []
    fe_components = sorted(
        p.relative_to(repo_root).as_posix()
        for p in (repo_root / "frontend/src/components").glob("*.tsx")
    ) if (repo_root / "frontend/src/components").is_dir() else []

    # Docs & Archify diagrams
    doc_files = sorted(
        p.relative_to(repo_root).as_posix()
        for p in (repo_root / "docs").glob("*")
        if p.is_file() and p.name != OUTPUT_REL.name
    ) if (repo_root / "docs").is_dir() else []
    archify_htmls = sorted(
        p.relative_to(repo_root).as_posix()
        for p in (repo_root / ".archify").rglob("*.html")
    ) if (repo_root / ".archify").is_dir() else []

    out: list[str] = [
        "# Project Knowledge Base — Sanvi RWA Statutory Audit",
        "",
        "> **Auto-generated** by `scripts/generate_kb.py` via Antigravity (`Stop` hook) and Git (`post-commit` hook).",
        "> Do not hand-edit this file; update source files or docs and it will refresh automatically.",
        "",
        f"- **Updated:** {updated_at}",
        f"- **Branch / Commit:** `{branch}` @ `{head_short}`" + (f" — {head_msg}" if head_msg else ""),
        "",
        "---",
        "",
        "## 1. Architecture Summary",
        "",
        "- **Desktop Shell (`desktop/`):** Electron main process (`desktop/main.js`) spawns a local PyInstaller/Python FastAPI sidecar on an ephemeral `127.0.0.1` port, waits for `/health`, and loads the React UI same-origin.",
        "- **Frontend (`frontend/src/`):** React + Vite SPA served by the local sidecar (`1. Workspace`, `2. Monthly Audit`, `3. Export Pack`).",
        "- **Backend (`backend/rwa_audit/`):** Local-first FastAPI server + SQLite (`userData/rwa_audit.db`), strictly read-only on user workspace folders (`statements/`, `register/`, `All Bills/`).",
        "- **Outputs:** Writes 8-tab `Statutory_Audit_Pack_<FY>.xlsx` and `Statutory_Audit_Report_<FY>.md` to `<workspace>/audit_output/consolidated/`.",
        "",
    ]

    if ipc_channels:
        out.extend([
            "## 2. Electron IPC Channels (`desktopBridge`)",
            "",
            *[f"- `{ch}`" for ch in ipc_channels],
            "",
        ])

    out.extend([
        "## 3. Backend Modules (`backend/rwa_audit/`)",
        "",
        "| Module | Summary |",
        "|---|---|",
        *[f"| `{rel}` | {doc} |" for rel, doc in py_modules],
        "",
    ])

    if endpoints:
        out.extend([
            "## 4. FastAPI REST Endpoints (`backend/rwa_audit/api/app.py`)",
            "",
            "| Method | Route | Handler | Line |",
            "|---|---|---|---|",
            *[f"| `{m}` | `{r}` | `{h}` | L{ln} |" for m, r, h, ln in endpoints],
            "",
        ])

    if tables:
        out.extend([
            "## 5. SQLite Database Schema (`backend/rwa_audit/db.py`)",
            "",
            "| Table | Columns |",
            "|---|---|",
            *[f"| `{t}` | {', '.join(f'`{c}`' for c in cols)} |" for t, cols in tables],
            "",
        ])

    out.extend([
        "## 6. Frontend UI (`frontend/src/`)",
        "",
        "**Pages:**",
        *([f"- `{p}`" for p in fe_pages] if fe_pages else ["- *(none)*"]),
        "",
        "**Components:**",
        *([f"- `{c}`" for c in fe_components] if fe_components else ["- *(none)*"]),
        "",
    ])

    out.extend([
        "## 7. Documentation & Visual Diagrams",
        "",
        "**Docs (`docs/`):**",
        *([f"- `{d}`" for d in doc_files] if doc_files else ["- *(none)*"]),
        "",
    ])
    if archify_htmls:
        out.extend([
            "**Archify Interactive Diagrams (`.archify/`):**",
            *[f"- `{h}`" for h in archify_htmls],
            "",
        ])

    if recent_log:
        out.extend([
            "## 8. Recent Commits",
            "",
            recent_log,
            "",
        ])

    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description="Update docs/KNOWLEDGE_BASE.md when repo sources change.")
    parser.add_argument("--force", action="store_true", help="Regenerate even if fingerprint matches.")
    parser.add_argument("--quiet", action="store_true", help="Suppress status output.")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    out_path = repo_root / OUTPUT_REL
    repo_key = hashlib.sha256(str(repo_root).encode()).hexdigest()[:12]
    stamp_path = Path(tempfile.gettempdir()) / f"sanvi-kb-fp-{repo_key}"

    files = _iter_source_files(repo_root)
    fp = _compute_fingerprint(repo_root, files)

    prev_fp = stamp_path.read_text(encoding="utf-8").strip() if stamp_path.is_file() else ""
    if not args.force and out_path.is_file() and prev_fp == fp:
        if not args.quiet:
            print("KNOWLEDGE_BASE.md is already up to date.", file=sys.stderr)
        return 0

    content = _generate_markdown(repo_root)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".md.tmp")
    tmp_path.write_text(content, encoding="utf-8")
    os.replace(tmp_path, out_path)

    if stamp_path.parent.is_dir():
        stamp_path.write_text(fp + "\n", encoding="utf-8")

    if not args.quiet:
        print(f"Updated {OUTPUT_REL.as_posix()} ({len(files)} source files indexed).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
