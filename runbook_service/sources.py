"""Evidence for the runbook passes."""
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor

from runbook_service import catalog, index

log = logging.getLogger("runbook_service")

LAW_FILE_CHARS = 6000
LAW_SECTION_CHARS = 8000
LAW_HIT_CHARS = 3000
MAX_LAW_SOURCES = 12
MAX_QUERIES = 12
EXTRA_MANUAL_CHARS = 30000
# Provenance header lines in collected law files.
PROVENANCE = re.compile(r"^(Collection status|Recorded edition|This is external authority|Status:|Source:|"
                        r"Requested snapshot|Any older|Citation:|Edition as displayed|Retrieved UTC|History as displayed)", re.I)


def _manual_body(text):
    body = text.split("## Agency draft content", 1)[-1]
    body = re.sub(r"\n\s*Source blocks:.*$", "", body.strip(), flags=re.S)
    return body.strip()


def _label(text, fallback):
    first = (text or "").split("\n", 1)[0]
    return first.lstrip("# ").strip()[:250] if first.startswith("#") else fallback


def _strip_provenance(text):
    return "\n".join(ln for ln in (text or "").splitlines() if not PROVENANCE.match(ln.strip())).strip()


def manual(brief, backend):
    """The manual files for a brief: the process file first, the division's common files, then the planner's reading list."""
    info = catalog.division(brief["division"])
    keys = catalog.process(brief["division"], brief["process"])["manual"] + info["common"]
    extra = [r["key"] for r in brief.get("read") or [] if r.get("key", "").startswith("manual/") and r["key"] not in keys]
    out, budget = [], EXTRA_MANUAL_CHARS
    for n, key in enumerate(keys + extra):
        raw = backend.read_source(key)
        body = _manual_body(raw)
        if n >= len(keys):
            if len(body) > budget:
                continue
            budget -= len(body)
        if body:
            out.append({"id": f"M{len(out) + 1}", "type": "manual", "label": _label(raw, key), "key": key, "text": body})
    return out


def procedure_missing(brief, backend):
    """Whether the process file's "Procedure Steps" section is "Not provided" (input required from the agency)."""
    keys = catalog.process(brief["division"], brief["process"])["manual"]
    return all(index.procedure_missing(backend.read_source(k)) for k in keys)


def _law_meta(backend, key):
    try:
        return json.loads(backend.read_source(key + ".metadata.json")).get("metadataAttributes", {})
    except (ValueError, KeyError, AttributeError):
        return {}


def _law_src(n, key, text, meta):
    citation = str(meta.get("citation") or _label(text, key))[:200]
    edition = meta.get("edition_as_displayed") or meta.get("requested_snapshot_date") or ""
    url = meta.get("source_url") if str(meta.get("source_url", "")).startswith("https://") else None
    return {"id": f"L{n}", "type": "authority", "label": citation, "citation": citation, "key": key,
            "url": url, "edition": str(edition), "text": text}


def _uri_key(row):
    uri = row.get("location", {}).get("s3Location", {}).get("uri", "") or row.get("documentId", "")
    return uri.split("/retrieval/dev/", 1)[-1] if "/retrieval/dev/" in uri else uri


def _row_text(row):
    return _strip_provenance(row.get("content", {}).get("text", ""))


def _stems(text):
    return {w[:-1] if w.endswith("s") and len(w) > 4 else w for w in re.findall(r"[a-z]{4,}", (text or "").lower())}


def _subject_sections(brief, idx, limit=2):
    """Law sections whose title words all appear in the request."""
    said = _stems(" ".join([brief.get("description", ""), brief.get("summary", ""),
                            *[a.get("answer", "") for a in brief.get("answers") or []]]))
    chosen = {(r.get("key"), r.get("section")) for r in brief.get("read") or []}
    out = []
    for f in idx.get("files", []):
        if f.get("kind") != "authority" or not f.get("sections"):
            continue
        if not catalog.law_applies(brief["division"], f.get("citation", ""), brief.get("law_answers")):
            continue
        for s in f["sections"]:
            words = _stems(re.sub(r"^\S+\s+[\d.]+[a-z]?", "", s["anchor"]))
            if words and words <= said and (f["key"], s["anchor"]) not in chosen:
                out.append({"key": f["key"], "section": s["anchor"], "why": "named in the request"})
    return out[:limit]


def law(brief, steps, backend):
    """Law evidence for a brief, all inside the division's law table."""
    div, answers = brief["division"], brief.get("law_answers") or {}
    info = catalog.division(div)
    out, whole = [], set()

    def add(key, text, meta):
        if text and len(out) < MAX_LAW_SOURCES:
            out.append(_law_src(len(out) + 1, key, text, meta))

    for key in info["law_files"]:
        meta = _law_meta(backend, key)
        raw = backend.read_source(key)
        if not catalog.law_applies(div, meta.get("citation") or _label(raw, key), answers):
            continue
        add(key, _strip_provenance(raw.split("\n", 1)[-1] if raw.startswith("#") else raw)[:LAW_FILE_CHARS], meta)
        whole.add(key)
    idx = index.load(backend)
    for r in (brief.get("read") or []) + _subject_sections(brief, idx):
        key = r.get("key", "")
        if not key.startswith("authority/") or key in whole:
            continue
        meta = _law_meta(backend, key)
        raw = backend.read_source(key)
        if not catalog.law_applies(div, meta.get("citation") or _label(raw, key), answers):
            continue
        span = index.section(idx, key, r.get("section", "")) if r.get("section") else None
        if span:
            add(key, _strip_provenance(raw[span[0]:span[1]])[:LAW_SECTION_CHARS], meta)
        elif not r.get("section"):
            add(key, _strip_provenance(raw.split("\n", 1)[-1] if raw.startswith("#") else raw)[:LAW_FILE_CHARS], meta)
            whole.add(key)

    queries = [" ".join([brief["process_title"], brief.get("summary", "")])[:1000]]
    queries += [" ".join([brief["process_title"], s["title"], s.get("action", "")])[:1000] for s in steps]
    queries += [r["section"] for r in brief.get("read") or [] if r.get("section")]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda q: backend.retrieve(q, div, "authority"), queries[:MAX_QUERIES]))
    merged = {}
    for rows in results:
        for row in rows:
            meta = row.get("metadata", {}) or {}
            key, text = _uri_key(row), _row_text(row)
            if key in whole or not text or not catalog.law_applies(div, meta.get("citation", ""), answers):
                continue
            hit = merged.setdefault(key, {"meta": meta, "texts": [], "hits": 0})
            hit["hits"] += 1
            if text not in hit["texts"]:
                hit["texts"].append(text)
    for key, hit in sorted(merged.items(), key=lambda kv: -kv[1]["hits"]):
        add(key, "\n...\n".join(hit["texts"])[:LAW_HIT_CHARS], hit["meta"])
    log.info("[SOURCES] %d law sources for %s from %d searches", len(out), brief["process"], len(queries[:MAX_QUERIES]))
    return out
