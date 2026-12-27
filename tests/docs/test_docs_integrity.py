"""Pure-stdlib integrity tests for repository Markdown documentation and SSOT invariants."""

import ast
from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = REPO_ROOT / "docs"
ARCH_DIR = DOCS_DIR / "architecture"
ADR_DIR = DOCS_DIR / "adr"
SPECS_DIR = DOCS_DIR / "specs"

REQUIRED_DOCS = [
    DOCS_DIR / "README.md",
    ARCH_DIR / "c4.md",
    ARCH_DIR / "business-process.md",
    ARCH_DIR / "call-diagrams.md",
    ARCH_DIR / "api-and-data.md",
    DOCS_DIR / "operations" / "development-and-deployment.md",
    ADR_DIR / "README.md",
    ADR_DIR / "template.md",
    SPECS_DIR / "README.md",
    SPECS_DIR / "templates" / "outcome-spec.md",
    SPECS_DIR / "templates" / "design-plan.md",
]

ROOT_LIVING_DOCS = [
    REPO_ROOT / "README.md",
    REPO_ROOT / "AGENTS.md",
    REPO_ROOT / "CODING_STANDARDS.md",
    REPO_ROOT / "GLOSSARY.md",
    REPO_ROOT / ".gemini" / "GEMINI.md",
]

FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
INLINE_CODE_RE = re.compile(r"`[^`]*`")
MARKDOWN_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")
ADR_FILENAME_RE = re.compile(r"^(\d{4})-[a-z0-9-]+\.md$")
ROUTE_DECORATORS = {"get", "post", "put", "patch", "delete", "options", "head", "websocket"}


def _is_archived_spec(path: Path) -> bool:
    """Return True if path lives inside a per-work-item spec directory (docs/specs/gh-*/)."""
    try:
        rel = path.relative_to(SPECS_DIR)
    except ValueError:
        return False
    return bool(rel.parts) and rel.parts[0].startswith("gh-")


def _living_markdown_files() -> list[Path]:
    """Return all living Markdown files (root constitution/guides + docs/ excluding gh-* specs)."""
    files = [path for path in ROOT_LIVING_DOCS if path.exists()]
    for md_path in sorted(DOCS_DIR.rglob("*.md")):
        if not _is_archived_spec(md_path):
            files.append(md_path)
    return files


def _strip_fenced_blocks(text: str) -> list[str]:
    """Return lines outside fenced code blocks, raising AssertionError on unclosed fences."""
    outside_lines: list[str] = []
    open_fence: str | None = None

    for line in text.splitlines():
        match = FENCE_RE.match(line)
        if open_fence is None:
            if match:
                open_fence = match.group(1)
            else:
                outside_lines.append(line)
        elif (
            match and match.group(1)[0] == open_fence[0] and len(match.group(1)) >= len(open_fence)
        ):
            open_fence = None

    assert open_fence is None, "Unclosed fenced code block detected"
    return outside_lines


def _extract_mermaid_blocks(text: str) -> list[str]:
    """Extract every fenced mermaid code block and verify all fences are balanced."""
    blocks: list[str] = []
    open_fence: str | None = None
    in_mermaid = False
    current_lines: list[str] = []

    for line in text.splitlines():
        match = FENCE_RE.match(line)
        if open_fence is None:
            if match:
                open_fence = match.group(1)
                info = match.group(2).strip().lower()
                in_mermaid = info == "mermaid"
                current_lines = []
        elif (
            match and match.group(1)[0] == open_fence[0] and len(match.group(1)) >= len(open_fence)
        ):
            if in_mermaid:
                blocks.append("\n".join(current_lines).strip())
            open_fence = None
            in_mermaid = False
            current_lines = []
        elif in_mermaid:
            current_lines.append(line)

    assert open_fence is None, "Unclosed fenced code block detected"
    return blocks


def _github_slug(heading_text: str) -> str:
    """Compute a GitHub-compatible Markdown heading anchor slug."""
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", heading_text)
    cleaned = cleaned.replace("`", "").replace("*", "").replace("_", "")
    cleaned = cleaned.strip().lower()
    cleaned = re.sub(r"[^\w\s-]", "", cleaned)
    return cleaned.replace(" ", "-")


def _extract_heading_slugs(md_path: Path) -> set[str]:
    """Return all GitHub-style heading anchor slugs in a Markdown file."""
    slugs: set[str] = set()
    counts: dict[str, int] = {}

    for line in _strip_fenced_blocks(md_path.read_text(encoding="utf-8")):
        match = HEADING_RE.match(line)
        if not match:
            continue
        base = _github_slug(match.group(2))
        count = counts.get(base, 0)
        slug = base if count == 0 else f"{base}-{count}"
        counts[base] = count + 1
        slugs.add(slug)

    return slugs


def _extract_relative_links(md_path: Path) -> list[str]:
    """Extract all non-external Markdown link targets outside fenced and inline code."""
    targets: list[str] = []
    for line in _strip_fenced_blocks(md_path.read_text(encoding="utf-8")):
        scrubbed = INLINE_CODE_RE.sub("", line)
        for raw_target in MARKDOWN_LINK_RE.findall(scrubbed):
            target = raw_target.strip().split()[0]
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            targets.append(target)
    return targets


def _extract_fastapi_routes(py_path: Path) -> list[str]:
    """Statically parse @app.<method>(path, ...) route paths from a FastAPI module."""
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    routes: list[str] = []

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call):
                continue
            func = decorator.func
            if (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == "app"
                and func.attr in ROUTE_DECORATORS
                and decorator.args
                and isinstance(decorator.args[0], ast.Constant)
                and isinstance(decorator.args[0].value, str)
            ):
                routes.append(decorator.args[0].value)

    return routes


def test_required_documentation_tree_exists() -> None:
    """Every required documentation file and template must exist and be non-empty."""
    for doc_path in REQUIRED_DOCS:
        assert doc_path.exists(), f"Missing required documentation file: {doc_path}"
        assert doc_path.read_text(encoding="utf-8").strip(), (
            f"Documentation file is empty: {doc_path}"
        )


def test_no_broken_relative_links_or_anchors() -> None:
    """Every relative Markdown link and #anchor across living docs must resolve."""
    slug_cache: dict[Path, set[str]] = {}
    errors: list[str] = []

    for src_path in _living_markdown_files():
        for target in _extract_relative_links(src_path):
            path_part, _, fragment = target.partition("#")
            resolved = (src_path.parent / path_part).resolve() if path_part else src_path.resolve()

            if not resolved.exists():
                errors.append(f"{src_path.relative_to(REPO_ROOT)} -> missing target '{target}'")
                continue

            if fragment and resolved.is_file() and resolved.suffix == ".md":
                if resolved not in slug_cache:
                    slug_cache[resolved] = _extract_heading_slugs(resolved)
                if fragment not in slug_cache[resolved]:
                    errors.append(
                        f"{src_path.relative_to(REPO_ROOT)} -> missing anchor '#{fragment}' "
                        f"in {resolved.relative_to(REPO_ROOT)}"
                    )

    assert not errors, "Broken documentation links found:\n" + "\n".join(errors)


def test_mermaid_diagrams_coverage_and_balance() -> None:
    """Architecture docs must have balanced, non-empty Mermaid blocks of the expected types."""
    for md_path in sorted(ARCH_DIR.glob("*.md")):
        blocks = _extract_mermaid_blocks(md_path.read_text(encoding="utf-8"))
        for idx, block in enumerate(blocks):
            assert block, f"Empty Mermaid block #{idx + 1} in {md_path.name}"

    c4_blocks = _extract_mermaid_blocks((ARCH_DIR / "c4.md").read_text(encoding="utf-8"))
    assert any(b.startswith("C4Context") for b in c4_blocks), "c4.md must contain C4Context"
    assert any(b.startswith("C4Container") for b in c4_blocks), "c4.md must contain C4Container"
    assert sum(1 for b in c4_blocks if b.startswith("C4Component")) >= 2, (
        "c4.md must contain at least 2 C4Component diagrams (Game API and Embedding Service)"
    )
    assert any(
        b.startswith("C4Deployment") or (b.startswith("flowchart") and "word-game-net" in b)
        for b in c4_blocks
    ), "c4.md must contain a Docker Compose deployment topology diagram"

    bpmn_blocks = _extract_mermaid_blocks(
        (ARCH_DIR / "business-process.md").read_text(encoding="utf-8")
    )
    assert len(bpmn_blocks) >= 3, "business-process.md must contain at least 3 BPMN workflows"
    assert all(b.startswith("flowchart") and "subgraph " in b for b in bpmn_blocks), (
        "Every BPMN diagram in business-process.md must be a flowchart with subgraph swimlanes"
    )

    call_blocks = _extract_mermaid_blocks(
        (ARCH_DIR / "call-diagrams.md").read_text(encoding="utf-8")
    )
    assert len(call_blocks) >= 6, "call-diagrams.md must contain at least 6 sequence diagrams"
    assert all(b.startswith("sequenceDiagram") for b in call_blocks), (
        "Every diagram in call-diagrams.md must be a sequenceDiagram"
    )
    combined_calls = "\n".join(call_blocks)
    for token in (
        "stamp_cache",
        "/api/game/start",
        "/v1/get_similarity",
        "InlineQuery",
        "/metrics",
    ):
        assert token in combined_calls, f"call-diagrams.md missing expected flow token '{token}'"


def test_adr_numbering_structure_and_index() -> None:
    """ADRs must be sequentially numbered from 0001, structured cleanly, and 100% indexed."""
    adr_files = sorted(p for p in ADR_DIR.glob("*.md") if ADR_FILENAME_RE.match(p.name))
    assert len(adr_files) >= 5, f"Expected at least 5 baseline ADRs, found {len(adr_files)}"

    index_text = (ADR_DIR / "README.md").read_text(encoding="utf-8")
    required_headings = {"Status", "Date", "Context", "Decision", "Consequences"}

    for expected_num, adr_path in enumerate(adr_files, start=1):
        match = ADR_FILENAME_RE.match(adr_path.name)
        assert match is not None
        actual_num = int(match.group(1))
        assert actual_num == expected_num, (
            f"ADR numbering gap or mismatch: expected {expected_num:04d}, got {adr_path.name}"
        )

        headings = {
            m.group(2).strip()
            for line in _strip_fenced_blocks(adr_path.read_text(encoding="utf-8"))
            if (m := HEADING_RE.match(line))
        }
        missing = required_headings - headings
        assert not missing, f"{adr_path.name} missing required ADR headings: {sorted(missing)}"
        assert adr_path.name in index_text, f"{adr_path.name} is not indexed in docs/adr/README.md"


def test_no_orphan_living_docs_and_ssot_guards() -> None:
    """Every living doc under docs/ must be linked from an index, and root pointers must be clean."""
    index_files = [DOCS_DIR / "README.md", ADR_DIR / "README.md", SPECS_DIR / "README.md"]
    linked_docs: set[Path] = set()

    for idx_file in index_files:
        for target in _extract_relative_links(idx_file):
            path_part = target.partition("#")[0]
            if path_part:
                linked_docs.add((idx_file.parent / path_part).resolve())

    orphans = [
        doc.relative_to(REPO_ROOT)
        for doc in sorted(DOCS_DIR.rglob("*.md"))
        if doc != DOCS_DIR / "README.md"
        and not _is_archived_spec(doc)
        and doc.resolve() not in linked_docs
    ]
    assert not orphans, f"Orphan living docs not linked from any docs index: {orphans}"

    readme_links = {
        (REPO_ROOT / target.partition("#")[0]).resolve()
        for target in _extract_relative_links(REPO_ROOT / "README.md")
        if target.partition("#")[0]
    }
    assert (DOCS_DIR / "README.md").resolve() in readme_links, (
        "README.md must link to docs/README.md"
    )

    gemini_path = REPO_ROOT / ".gemini" / "GEMINI.md"
    if gemini_path.exists():
        gemini_text = gemini_path.read_text(encoding="utf-8")
        for canonical in ("AGENTS.md", "CODING_STANDARDS.md", "GLOSSARY.md", "docs/README.md"):
            assert canonical in gemini_text, f".gemini/GEMINI.md must reference {canonical}"
        assert "Python 3.12" not in gemini_text, "Stale 'Python 3.12' found in .gemini/GEMINI.md"
        assert "├── dicts/" not in gemini_text, (
            "Stale top-level 'dicts/' found in .gemini/GEMINI.md"
        )


def test_fastapi_routes_documented_in_api_reference() -> None:
    """Every FastAPI route in Game API and Embedding Service must appear in api-and-data.md."""
    api_doc = (ARCH_DIR / "api-and-data.md").read_text(encoding="utf-8")
    route_sources = [
        REPO_ROOT / "src" / "game" / "api.py",
        REPO_ROOT / "src" / "embedding_service" / "main.py",
    ]

    discovered_routes: list[tuple[str, str]] = []
    for py_path in route_sources:
        routes = _extract_fastapi_routes(py_path)
        assert routes, (
            f"AST extractor found zero FastAPI routes in {py_path.relative_to(REPO_ROOT)}"
        )
        discovered_routes.extend((str(py_path.relative_to(REPO_ROOT)), route) for route in routes)

    assert ("src/game/api.py", "/api/duel/{duel_id}/ws") in discovered_routes, (
        "AST extractor must also find WebSocket routes"
    )

    missing = [f"{src}: {route}" for src, route in discovered_routes if f"`{route}`" not in api_doc]
    assert not missing, (
        "FastAPI route(s) missing from docs/architecture/api-and-data.md:\n" + "\n".join(missing)
    )


def test_historical_gh47_spec_archive_preserved() -> None:
    """Historical gh-47 spec archive must remain present and intact."""
    gh47_dir = SPECS_DIR / "gh-47-make-embeddings-pre-calculated-o"
    assert (gh47_dir / "outcome-spec.md").is_file()
    assert (gh47_dir / "design-plan.md").is_file()
