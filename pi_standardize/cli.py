"""Command line entry point for the standardization pipeline: pi-standardize."""

import argparse
from pathlib import Path

import yaml

from .convert import extract_blocks, read_blocks, write_blocks
from .gaps import find_gaps, render_gap_report
from .harmonize import _statement_lists, harmonize_chapter
from .log import REPORT, get_logger, setup_logging
from .manual import render_manual
from .render_docx import check_accessibility, render_chapter
from .mapper import build_chapter
from .template import GLOSSARY_PATH, ROOT, load_template, validate_chapter

CONTENT = Path("content")
SOURCES = {
    "DIR": "Director Outline.docx",
    "PE": "Program Evaluation Draft.docx",
    "QA": "Quality Assurance Draft.docx",
    "IA": "Internal Audit Draft.docx",
    "CR": "Compliance Review Draft.docx",
}

MAPPINGS = {
    "DIR": "director_outline.yaml",
    "PE": "program_evaluation.yaml",
    "QA": "quality_assurance.yaml",
    "IA": "internal_audit.yaml",
    "CR": "compliance_review.yaml",
}


def chapter_path(doc_id: str) -> Path:
    """Return the chapter file path for a document."""
    return CONTENT / "chapters" / f"{doc_id}.yaml"


def load_chapter(doc_id: str) -> dict:
    """Read a chapter from content/chapters."""
    return yaml.safe_load(chapter_path(doc_id).read_text())


def save_chapter(doc_id: str, chapter: dict) -> None:
    """Write a chapter to content/chapters as YAML."""
    path = chapter_path(doc_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(chapter, sort_keys=False, allow_unicode=True, width=1000))


def _docs(args) -> list[str]:
    """Return the document IDs a command applies to."""
    return list(SOURCES) if getattr(args, "all", False) else [args.doc]


def _build(args) -> None:
    """Build chapters from mapping files (stage 2)."""
    log = get_logger()
    template = load_template()
    for doc_id in _docs(args):
        mapping_file = ROOT / "mappings" / MAPPINGS[doc_id]
        if not mapping_file.exists():
            log.warning("%s: no mapping file yet (%s); skipped", doc_id, mapping_file.name)
            continue
        mapping = yaml.safe_load(mapping_file.read_text())
        edits_file = CONTENT / "edits" / f"{doc_id}.yaml"
        edits = yaml.safe_load(edits_file.read_text()) if edits_file.exists() else {}
        blocks = read_blocks(CONTENT / "blocks" / f"{doc_id}.jsonl")
        chapter = build_chapter(blocks, mapping, template, edits=edits)
        errors = validate_chapter(chapter)
        save_chapter(doc_id, chapter)
        log.log(REPORT, "%s: unmapped=%s schema_errors=%d --> %s", doc_id, chapter["unmapped"], len(errors), chapter_path(doc_id))
        for err in errors:
            log.error("%s: schema: %s", doc_id, err)


def _harmonize(args) -> None:
    """Apply glossary and citation rules to built chapters (stage 3)."""
    log = get_logger()
    glossary = yaml.safe_load(GLOSSARY_PATH.read_text())
    for doc_id in _docs(args):
        if not chapter_path(doc_id).exists():
            log.warning("%s: no chapter yet; run build first", doc_id)
            continue
        chapter = harmonize_chapter(load_chapter(doc_id), glossary)
        save_chapter(doc_id, chapter)
        flags = [f for lst in _statement_lists(chapter) for st in lst for f in st["flags"] if not f.startswith("edit:")]
        log.log(REPORT, "%s: %d flags", doc_id, len(flags))
        for flag in flags:
            log.info("%s: flag: %s", doc_id, flag)


def _render(args) -> None:
    """Render chapters to accessible Word files and check them (stage 4)."""
    log = get_logger()
    template = load_template()
    for doc_id in _docs(args):
        if not chapter_path(doc_id).exists():
            log.warning("%s: no chapter yet; run build first", doc_id)
            continue
        out = CONTENT / "out" / f"{doc_id}.docx"
        render_chapter(load_chapter(doc_id), template, out)
        issues = check_accessibility(out)
        log.log(REPORT, "%s: --> %s accessibility=%s", doc_id, out, "pass" if not issues else "fail")
        for issue in issues:
            log.error("%s: accessibility: %s", doc_id, issue)


def _report(args) -> None:
    """Write the gap report for all built chapters (stage 5)."""
    log = get_logger()
    template = load_template()
    contradictions_file = CONTENT / "contradictions.yaml"
    contradictions = yaml.safe_load(contradictions_file.read_text()) if contradictions_file.exists() else []
    gaps = []
    for doc_id in SOURCES:
        if not chapter_path(doc_id).exists():
            continue
        blocks = read_blocks(CONTENT / "blocks" / f"{doc_id}.jsonl")
        gaps += find_gaps(load_chapter(doc_id), template, blocks, contradictions)
    out = CONTENT / "out" / "gap_report.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_gap_report(gaps))
    counts = {}
    for g in gaps:
        counts[g.kind] = counts.get(g.kind, 0) + 1
    log.log(REPORT, "%d gaps --> %s %s", len(gaps), out, counts)


def _manual(args) -> None:
    """Combine all built chapters into one manual, Introduction first (optional stage after render)."""
    log = get_logger()
    present = [doc_id for doc_id in SOURCES if chapter_path(doc_id).exists()]
    missing = [doc_id for doc_id in SOURCES if doc_id not in present]
    if missing:
        log.warning("manual: no chapter yet for %s; run build first", ", ".join(missing))
    if not present:
        return
    out = CONTENT / "out" / "Program_Integrity_Manual.docx"
    render_manual([load_chapter(doc_id) for doc_id in present], load_template(), out)
    issues = check_accessibility(out)
    log.log(REPORT, "manual: %d chapters --> %s accessibility=%s", len(present), out, "pass" if not issues else "fail")
    for issue in issues:
        log.error("manual: accessibility: %s", issue)


def _extract(args) -> None:
    """Convert drafts into numbered blocks (stage 1)."""
    log = get_logger()
    docs = list(SOURCES) if args.all else [args.doc]
    for doc_id in docs:
        src = Path(args.input) if args.input else CONTENT / "sources" / SOURCES[doc_id]
        blocks = extract_blocks(src, doc_id)
        out = CONTENT / "blocks" / f"{doc_id}.jsonl"
        write_blocks(blocks, out)
        struck = sum(b.struck for b in blocks)
        log.log(REPORT, "%s: %d blocks (%d struck) --> %s", doc_id, len(blocks), struck, out)


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for every pipeline command."""
    parser = argparse.ArgumentParser(prog="pi-standardize")
    parser.add_argument("--verbose", action="store_true", help="Print detail lines to the console as well as the log file")
    sub = parser.add_subparsers(dest="command", required=True)
    ex = sub.add_parser("extract", help="Convert .docx drafts into numbered blocks")
    group = ex.add_mutually_exclusive_group(required=True)
    group.add_argument("--doc", choices=list(SOURCES))
    group.add_argument("--all", action="store_true")
    ex.add_argument("--in", dest="input", help="Override the source path (single --doc only)")
    ex.set_defaults(func=_extract)
    for name, func, help_text in (
        ("build", _build, "Build chapters from mapping files"),
        ("harmonize", _harmonize, "Apply glossary and citation rules"),
        ("render", _render, "Write accessible Word files"),
    ):
        cmd = sub.add_parser(name, help=help_text)
        g = cmd.add_mutually_exclusive_group(required=True)
        g.add_argument("--doc", choices=list(SOURCES))
        g.add_argument("--all", action="store_true")
        cmd.set_defaults(func=func)
    rep = sub.add_parser("report", help="Write the gap report for all built chapters")
    rep.set_defaults(func=_report)
    man = sub.add_parser("manual", help="Combine all chapters into one Word manual")
    man.set_defaults(func=_manual)
    return parser


def main(argv: list[str] | None = None) -> None:
    """Parse arguments, configure logging, and run the chosen command."""
    args = build_parser().parse_args(argv)
    setup_logging(verbose=args.verbose)
    get_logger().debug("command: %s", vars(args) | {"func": args.func.__name__})
    args.func(args)


if __name__ == "__main__":
    main()
