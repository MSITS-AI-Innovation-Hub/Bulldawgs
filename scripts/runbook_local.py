"""Local development page for the runbook generator (127.0.0.1 only)."""
import argparse
import json
import logging
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from runbook_service import budget, service  # noqa: E402
from runbook_service.aws import AWSBackend  # noqa: E402

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Runbook Generator (development)</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{font-family:system-ui,sans-serif;max-width:60rem;margin:1rem auto;padding:0 1rem;line-height:1.5;color:#1b1b1b}
label{display:block;font-weight:600;margin-top:.8rem}input,select,textarea{width:100%;padding:.4rem;font:inherit}
button{margin-top:1rem;padding:.5rem 1rem;font:inherit}fieldset{margin-top:1rem}
.runbook table{border-collapse:collapse;width:100%}.runbook td,.runbook th{border:1px solid #888;padding:.3rem;text-align:left;vertical-align:top}
.notice{font-style:italic}.step{border-left:4px solid #3b6;padding-left:.8rem;margin:1rem 0}.law-only{border-color:#c80}
.sub{font-weight:600;margin-bottom:0}.label{font-weight:normal;color:#8a5a00}[hidden]{display:none}
</style></head><body>
<h1>Runbook Generator <small>(development, synthetic data only)</small></h1>
<p id="status" role="status" aria-live="polite"></p>
<form id="intake"><h2>1. The task</h2>
<label for="division">Division</label><select id="division" required></select>
<label for="process">Process</label><select id="process"></select>
<label for="program">Program (optional)</label><input id="program" maxlength="120">
<label for="location">Region, district or caseload (optional)</label><input id="location" maxlength="120">
<label for="period">Review period (optional)</label><input id="period" maxlength="120">
<label for="role">Requested by (role or title)</label><input id="role" maxlength="120">
<label for="description">What needs to be done</label>
<textarea id="description" rows="6" minlength="20" maxlength="4000" required></textarea>
<button type="submit">Continue</button></form>
<section id="clarify" hidden><h2>2. Confirm the request</h2>
<label for="summary">Summary (formal; edit if needed)</label><textarea id="summary" rows="3"></textarea>
<h3>Details found</h3><table id="details"></table>
<div id="questions"></div>
<button id="answer" type="button">Send answers</button> <button id="write" type="button">Write the runbook</button>
</section>
<section id="result" hidden><h2>3. Runbook</h2><p id="quality"></p><p><a id="download" href="#">Download the Word file</a></p>
<div id="runbook"></div></section>
<script>
const $=id=>document.getElementById(id);let form,state={round:1,answers:[],process:"",details:[]};
const say=t=>$("status").textContent=t;
async function post(route,body){const r=await fetch("/api/"+route,{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(body)});
 const j=await r.json();if(!r.ok)throw new Error(j.error?j.error.message:"Request failed");return j}
function fill(){const d=form.divisions.find(x=>x.code===$("division").value);$("process").innerHTML='<option value="">Not sure</option>'+
 d.processes.map(p=>`<option value="${p.id}">${p.title}</option>`).join("")}
function base(){return {division:$("division").value,process:state.process||$("process").value,program:$("program").value,
 location:$("location").value,period:$("period").value,role:$("role").value,description:$("description").value}}
function showDetails(){$("details").innerHTML='<caption>Details</caption><tr><th scope="col">Detail</th><th scope="col">Value</th><th scope="col">Source</th></tr>'+
 state.details.map((d,i)=>`<tr><td>${esc(d.name)}</td><td><input aria-label="${esc(d.name)}" data-i="${i}" value="${esc(d.value)}"></td><td>${d.origin}</td></tr>`).join("")}
const esc=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function showQuestions(qs){$("questions").innerHTML=qs.length?"<h3>Questions</h3>"+qs.map(q=>`<fieldset><legend>${esc(q.text)}</legend>
 ${q.why?`<p>${esc(q.why)}</p>`:""}<label for="${q.id}">Answer (leave blank to skip)</label><input id="${q.id}" data-q="${esc(q.text)}" list="${q.id}-c">
 <datalist id="${q.id}-c">${q.choices.map(c=>`<option value="${esc(c)}">`).join("")}</datalist></fieldset>`).join(""):"<p>No further questions.</p>";
 $("answer").hidden=!qs.length}
async function turn(){say("Reading the request...");try{const out=await post("turn",{...base(),answers:state.answers,round:state.round});
 if(out.status==="ready"){state.brief=out.brief;state.process=out.brief.process;state.details=out.brief.details;$("summary").value=out.brief.summary;
  showDetails();showQuestions([]);$("clarify").hidden=false;say("The request is ready. Review the details, then write the runbook.");return}
 state.process=out.process;state.details=out.details;$("summary").value=out.summary;showDetails();showQuestions(out.questions);state.qround=out.round;
 $("clarify").hidden=false;say(out.questions.length+" question(s). Answer what applies, or write the runbook now.")}catch(e){say(e.message)}}
$("intake").addEventListener("submit",e=>{e.preventDefault();state={round:1,answers:[],process:"",details:[]};turn()});
$("answer").addEventListener("click",()=>{document.querySelectorAll("#questions input").forEach(i=>{if(i.value.trim())state.answers.push({question:i.dataset.q,answer:i.value.trim()})});
 state.round+=1;turn()});
$("write").addEventListener("click",async()=>{document.querySelectorAll("#details input").forEach(i=>state.details[+i.dataset.i].value=i.value);
 if(!state.process){say("Choose the process first.");return}
 const brief={...base(),process:state.process,summary:$("summary").value,details:state.details.filter(d=>d.value.trim())};
 say("Writing the runbook. This takes about a minute...");$("write").disabled=true;
 try{const out=await post("draft",{brief});$("runbook").innerHTML=out.html;$("download").href="/download/"+out.run_id;
  const q=out.runbook.quality;$("quality").textContent=`Items removed by checks: ${q.dropped}. Law-only steps: ${q.law_only_steps}. Grounding flags: ${q.flags.length}.`;
  $("result").hidden=false;say("Runbook ready.");$("result").focus()}catch(e){say(e.message)}finally{$("write").disabled=false}});
fetch("/api/form").then(r=>r.json()).then(f=>{form=f;$("division").innerHTML=f.divisions.map(d=>`<option value="${d.code}">${d.label}</option>`).join("");fill()});
$("division").addEventListener("change",fill);
</script></body></html>"""


def make_handler(backend):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else (json.dumps(body).encode() if ctype == "application/json" else body.encode())
            self.send_response(status)
            self.send_header("content-type", ctype)
            self.send_header("cache-control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/":
                return self._send(200, PAGE, "text/html; charset=utf-8")
            if self.path == "/api/form":
                return self._send(*service.handle("form", {}, backend))
            m = re.fullmatch(r"/download/([0-9T]+-[0-9a-f]{6})", self.path)
            if m and (service.RUNS / m.group(1) / "runbook.docx").exists():
                self.send_response(200)
                self.send_header("content-type", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
                self.send_header("content-disposition", f'attachment; filename="runbook-{m.group(1)}.docx"')
                self.end_headers()
                self.wfile.write((service.RUNS / m.group(1) / "runbook.docx").read_bytes())
                return None
            return self._send(404, {"error": {"code": "NOT_FOUND", "message": "Not found."}})

        def do_POST(self):
            route = self.path.removeprefix("/api/")
            length = int(self.headers.get("content-length", 0))
            if route not in ("turn", "draft") or length > 32000:
                return self._send(400, {"error": {"code": "INVALID_REQUEST", "message": "Unknown route or body too large."}})
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                return self._send(400, {"error": {"code": "INVALID_JSON", "message": "Send valid JSON."}})
            return self._send(*service.handle(route, payload, backend))

        def log_message(self, fmt, *args):
            logging.getLogger("runbook_service").info("[HTTP] " + fmt, *args)

    return Handler


def setup_logging():
    (ROOT / "logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, filename=ROOT / "logs" / "runbook.log",
                        format="%(asctime)s %(levelname)s %(message)s")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--profile", default="pi-admin")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    setup_logging()
    meter = budget.Meter(service.RUNS / "budget.json")
    backend = AWSBackend(meter, profile=args.profile)
    print(f"[INFO] budget so far: {meter.totals()}")
    print(f"[INFO] open http://127.0.0.1:{args.port}/")
    ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(backend)).serve_forever()


if __name__ == "__main__":
    main()
