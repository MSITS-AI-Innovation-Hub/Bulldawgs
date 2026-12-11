"""Render a runbook as accessible HTML and Word."""
import datetime
from html import escape

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

SUPPLY = "What the Agency Must Write First"
SECTIONS = ["1. Purpose of This Runbook", "2. Prerequisites", "3. Procedure", "4. Forms",
            "5. Matters Not Settled by the Sources", "6. References"]
FORM_COLUMNS = ["Form", "Completed by", "Step", "Details already known", "Status"]


def _cite(r):
    return r["citation"] + (" " + r["pinpoint"] if r["pinpoint"] else "")


def _law_ref(r):
    edition = f" Recorded edition: {r['edition']}." if r.get("edition") else ""
    kind = " (SSA program guidance)" if r.get("kind") == "SSA program guidance" else ""
    return f"{r['citation']}{kind}.{edition}"


STATUS = {"draft": "Draft", "reviewed": "Reviewed", "final": "Final"}


def version_line(rb):
    """"Version 2, saved November 22, 2026 by jdoe. Status: Reviewed.", or "" for a runbook with no version."""
    v = rb.get("version")
    if not v:
        return ""
    try:
        day = datetime.datetime.fromisoformat(v["saved"]).date()
        when = f"{day.strftime('%B')} {day.day}, {day.year}"
    except (ValueError, TypeError, KeyError):
        when = "an unknown date"
    status = STATUS.get(v.get("review_status"), "Draft")
    if v.get("version") == 1:
        return f"Version 1, generated {when}. Status: {status}."
    return f"Version {v['version']}, saved {when} by {v.get('saved_by') or 'unknown'}. Status: {status}."


def step_labels(s):
    """The labels shown after a step title: law-only, added by staff, edited by staff."""
    labels = []
    if s.get("law_only"):
        labels.append(s["label"])
    if s.get("origin") == "staff":
        labels.append("Added by staff")
    elif s.get("edited"):
        labels.append("Edited by staff")
    return labels


def _req_text(r):
    note = f" Staff note: {r['note']}" if r.get("note") else ""
    return f": {r['text']} Source text: \u201c{r['quote']}\u201d{note}"


def _form_columns(rb):
    return FORM_COLUMNS + (["Staff note"] if any(f.get("note") for f in rb["forms"]) else [])


def _form_row(rb, f):
    row = [f["name"], f["completed_by"], ", ".join(str(n) for n in f["steps"]), "; ".join(f["known"]) or "None",
           f["status"]]
    return row + ([f.get("note") or "None"] if len(_form_columns(rb)) > len(FORM_COLUMNS) else [])


def html(rb):
    """The runbook as an HTML fragment."""
    e = escape
    out = [f'<article class="runbook" lang="en"><h1>{e(rb["title"])}</h1>', f'<p class="notice">{e(rb["notice"])}</p>']
    if version_line(rb):
        out.append(f'<p class="version">{e(version_line(rb))}</p>')
    if rb.get("agency_to_supply"):
        out.append(f"<h2>{SUPPLY}</h2><ul>" + "".join(f"<li>{e(x['text'])}</li>" for x in rb["agency_to_supply"]) + "</ul>")
    out += [f"<h2>{SECTIONS[0]}</h2>", f"<p>{e(rb['purpose'])}</p>"]
    if rb["details"]:
        out.append('<table><caption>Details of the request</caption><thead><tr><th scope="col">Detail</th>'
                   '<th scope="col">Value</th></tr></thead><tbody>')
        out += [f"<tr><td>{e(d['name'])}</td><td>{e(d['value'])}</td></tr>" for d in rb["details"]]
        out.append("</tbody></table>")
    out.append(f"<h2>{SECTIONS[1]}</h2>")
    out.append("<ul>" + "".join(f"<li>{e(p)}</li>" for p in rb["prerequisites"]) + "</ul>" if rb["prerequisites"]
               else "<p>No prerequisites are stated in the manual.</p>")
    out.append(f"<h2>{SECTIONS[2]}</h2>")
    for s in rb["steps"]:
        labels = step_labels(s)
        label = f' <span class="label">({e("; ".join(labels))})</span>' if labels else ""
        out.append(f'<section class="step{" law-only" if s["law_only"] else ""}"><h3>Step {s["n"]}. {e(s["title"])}{label}</h3>')
        out.append(f"<dl><dt>Performed by</dt><dd>{e(s['actor'])}</dd><dt>Timing</dt><dd>{e(s['timing'])}</dd></dl>")
        if not s["law_only"]:
            out.append(f"<p>{e(s['action'])}</p>")
            if s.get("edited") and s.get("quote"):
                out.append(f'<p class="sub">Manual source as generated: &ldquo;{e(s["quote"])}&rdquo;</p>')
        if s["required_by"]:
            out.append('<p class="sub">Required by:</p><ul>' + "".join(
                f"<li><strong>{e(_cite(r))}</strong>{e(_req_text(r))}</li>" for r in s["required_by"]) + "</ul>")
        if s["forms"]:
            out.append('<p class="sub">Forms:</p><ul>' + "".join(
                f"<li>{e(f['name'])} (completed by {e(f['completed_by'])})</li>" for f in s["forms"]) + "</ul>")
        out.append("</section>")
    out.append(f"<h2>{SECTIONS[3]}</h2>")
    if rb["forms"]:
        out.append("<table><caption>Forms named in the procedure</caption><thead><tr>"
                   + "".join(f'<th scope="col">{c}</th>' for c in _form_columns(rb)) + "</tr></thead><tbody>")
        for f in rb["forms"]:
            out.append("<tr>" + "".join(f"<td>{e(c)}</td>" for c in _form_row(rb, f)) + "</tr>")
        out.append("</tbody></table>")
    else:
        out.append("<p>No forms are named in the manual for this process.</p>")
    out.append(f"<h2>{SECTIONS[4]}</h2>")
    out.append("<ul>" + "".join(f"<li>{e(u['text'])} {e(u['why'])}</li>" for u in rb["unsettled"]) + "</ul>"
               if rb["unsettled"] else "<p>No unsettled matters were identified.</p>")
    out.append(f"<h2>{SECTIONS[5]}</h2><ul>")
    for r in rb["references"]["laws"]:
        text = e(_law_ref(r))
        out.append(f'<li><a href="{e(r["url"])}">{text}</a></li>' if r.get("url") else f"<li>{text}</li>")
    out.append(f"<li>Basis of the procedure: {e(rb['references']['basis'])}</li></ul></article>")
    return "".join(out)


def _header_row(table):
    """Mark the first row as a header row so screen readers and page breaks repeat it."""
    tr_pr = table.rows[0]._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    tr_pr.append(el)
    for cell in table.rows[0].cells:
        for run in cell.paragraphs[0].runs:
            run.bold = True


def _describe(table, title, description):
    """Give the table a title and description (Word's Alt Text), which screen readers announce."""
    tbl_pr = table._tbl.tblPr
    for tag, value in (("w:tblCaption", title), ("w:tblDescription", description)):
        el = OxmlElement(tag)
        el.set(qn("w:val"), value)
        tbl_pr.append(el)


def _hyperlink(paragraph, text, url):
    """Append text as a real hyperlink, so screen readers list it as a link and it can be opened."""
    rel = paragraph.part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
                                   is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), rel)
    run = OxmlElement("w:r")
    r_pr = OxmlElement("w:rPr")
    style = OxmlElement("w:rStyle")
    style.set(qn("w:val"), "Hyperlink")
    r_pr.append(style)
    for tag, attr, value in (("w:color", "w:val", "0563C1"), ("w:u", "w:val", "single")):
        el = OxmlElement(tag)
        el.set(qn(attr), value)
        r_pr.append(el)
    run.append(r_pr)
    text_el = OxmlElement("w:t")
    text_el.text = text
    text_el.set(qn("xml:space"), "preserve")
    run.append(text_el)
    link.append(run)
    paragraph._p.append(link)


def _table(doc, columns, rows, title, description):
    table = doc.add_table(rows=1, cols=len(columns))
    table.style = "Table Grid"
    _describe(table, title, description)
    for cell, text in zip(table.rows[0].cells, columns):
        cell.paragraphs[0].add_run(text)
    for row in rows:
        for cell, text in zip(table.add_row().cells, row):
            cell.text = text
    _header_row(table)
    return table


def docx(rb, path):
    """Write the runbook as a Word file."""
    import docx as _docx
    doc = _docx.Document()
    doc.core_properties.title = rb["title"]
    doc.styles["Normal"].font.size = Pt(11)
    doc.add_heading(rb["title"], level=1)
    doc.add_paragraph(rb["notice"]).runs[0].italic = True
    if version_line(rb):
        doc.add_paragraph(version_line(rb))
    if rb.get("agency_to_supply"):
        doc.add_heading(SUPPLY, level=2)
        for x in rb["agency_to_supply"]:
            doc.add_paragraph(x["text"], style="List Bullet")
    doc.add_heading(SECTIONS[0], level=2)
    doc.add_paragraph(rb["purpose"])
    if rb["details"]:
        _table(doc, ["Detail", "Value"], [[d["name"], d["value"]] for d in rb["details"]],
               "Runbook details", "Details of this runbook, one per row: name and value.")
    doc.add_heading(SECTIONS[1], level=2)
    for p in rb["prerequisites"] or ["No prerequisites are stated in the manual."]:
        doc.add_paragraph(p, style="List Bullet" if rb["prerequisites"] else None)
    doc.add_heading(SECTIONS[2], level=2)
    for s in rb["steps"]:
        labels = step_labels(s)
        doc.add_heading(f"Step {s['n']}. {s['title']}" + (f" ({'; '.join(labels)})" if labels else ""), level=3)
        doc.add_paragraph(f"Performed by: {s['actor']}")
        doc.add_paragraph(f"Timing: {s['timing']}")
        if not s["law_only"]:
            doc.add_paragraph(s["action"])
            if s.get("edited") and s.get("quote"):
                doc.add_paragraph(f"Manual source as generated: \u201c{s['quote']}\u201d")
        if s["required_by"]:
            doc.add_paragraph("Required by:")
            for r in s["required_by"]:
                para = doc.add_paragraph(style="List Bullet")
                para.add_run(_cite(r)).bold = True
                para.add_run(_req_text(r))
        if s["forms"]:
            doc.add_paragraph("Forms:")
            for f in s["forms"]:
                doc.add_paragraph(f"{f['name']} (completed by {f['completed_by']})", style="List Bullet")
    doc.add_heading(SECTIONS[3], level=2)
    if rb["forms"]:
        _table(doc, _form_columns(rb), [_form_row(rb, f) for f in rb["forms"]],
               "Forms", "Forms named in the procedure, one per row, with who completes each and its status.")
    else:
        doc.add_paragraph("No forms are named in the manual for this process.")
    doc.add_heading(SECTIONS[4], level=2)
    for u in rb["unsettled"] or [{"text": "No unsettled matters were identified.", "why": ""}]:
        doc.add_paragraph(f"{u['text']} {u['why']}".strip(), style="List Bullet" if rb["unsettled"] else None)
    doc.add_heading(SECTIONS[5], level=2)
    for r in rb["references"]["laws"]:
        para = doc.add_paragraph(style="List Bullet")
        if str(r.get("url") or "").startswith("https://"):
            _hyperlink(para, _law_ref(r), r["url"])
        else:
            para.add_run(_law_ref(r))
    doc.add_paragraph(f"Basis of the procedure: {rb['references']['basis']}", style="List Bullet")
    doc.save(str(path))
