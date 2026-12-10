from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from englishscript import compile_source, lint, prove_source
from englishscript.models import Jev, OpenAIWriter

DEFAULT_KEYS_FILE = Path(r"C:\Users\mreca\Desktop\shared\api keys.md")
DEFAULT_OPENAI_MODEL = "gpt-6-luna"

ENV_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(.*?)\s*$")


def load_credentials(path: Path | None = None) -> tuple[str | None, str | None]:
    jev_key = os.environ.get("TYPESAFE_API_KEY") or os.environ.get("JEV_API_KEY")
    openai_key = os.environ.get("OPENAI_API_KEY")
    target = path or DEFAULT_KEYS_FILE
    if (not jev_key or not openai_key) and target.is_file():
        for line in target.read_text(encoding="utf-8").splitlines():
            match = ENV_LINE.match(line)
            if not match:
                continue
            name, raw = match.group(1), match.group(2).strip().strip('"').strip("'").strip("`")
            if not raw:
                continue
            if name in ("DF_JEV_API_KEY", "JEV_API_KEY", "TYPESAFE_API_KEY") and not jev_key:
                jev_key = raw
            elif name == "OPENAI_API_KEY" and not openai_key:
                openai_key = raw
    return jev_key, openai_key


def _escape_es(text: str) -> str:
    cleaned = str(text).replace("\r", " ").replace("\n", " ").strip()
    return cleaned.replace('"', '""').replace("{", "{{").replace("}", "}}")


def run_single_triage(payload: dict, jev_key: str | None, openai_key: str | None, openai_model: str) -> dict:
    mode = payload.get("mode", "deep work")
    if mode not in ("free", "deep work", "sleep"):
        mode = "deep work"
    budget = max(0, min(20, int(payload.get("budget", 3))))
    used = max(0, min(budget, int(payload.get("used", 0))))
    raw_sender = str(payload.get("sender", "Alex")).replace("\r", " ").replace("\n", " ").strip() or "Unknown"
    sender = _escape_es(raw_sender)
    body = _escape_es(payload.get("body", ""))
    minute_mark = max(0, min(1439, int(payload.get("minute_mark", 1050))))
    vips = [v.strip() for v in str(payload.get("vips", "Mom, Partner, Dr. Patel")).split(",") if v.strip()]
    is_vip = any(v.lower() == raw_sender.lower() for v in vips)
    vip_word = "yes" if is_vip else "no"

    driver = f'''EnglishScript 0.1.

Use the policy chapter.
Use the formatting chapter as Display.

There is a desk called Live Desk whose state is {mode} and whose daily budget is {budget} and whose interruptions used is {used}.
Let today be the date "2026-12-09".
Let raw note be a message whose sender is "{sender}" and whose body is "{body}" and whose sent date is today and whose minute mark is {minute_mark} and whose vip sender is {vip_word}.
Triage raw note on Live Desk and let outcome be the result.
Say (the json of outcome).
Say (Display's clock label of (raw note's minute mark)).
Say (Display's token summary of (raw note's body)).
Say "{{Live Desk's interruptions used}}".
Say "{{Live Desk's remaining slots}}".
'''

    jev_trace = []
    openai_trace = []

    if jev_key:
        jev = Jev(api_key=jev_key)

        def traced_judges(requests):
            answers = jev.judges(requests)
            for req, ans in zip(requests, answers):
                jev_trace.append({"question": req["question"], "choices": req["choices"], "answer": ans})
            return answers

        def traced_judge(q, st, ch, meanings):
            ans = jev.judge(q, st, ch, meanings)
            jev_trace.append({"question": q, "choices": ch, "answer": ans})
            return ans
    else:
        traced_judges = None
        traced_judge = None

    if openai_key:
        writer = OpenAIWriter(openai_model, api_key=openai_key)

        def traced_model(q, st, shape, complaint):
            reply = writer.model(q, st, shape, complaint)
            openai_trace.append({"question": q, "reply": reply})
            return reply
    else:
        traced_model = None

    lines = []
    program = compile_source(driver, folder=APP_DIR)
    program.run(lines.append, model=traced_model, judge=traced_judge, judges=traced_judges)
    verdict_obj = json.loads(lines[0]) if lines else {}
    return {
        "verdict": verdict_obj,
        "clock": lines[1] if len(lines) > 1 else "",
        "signals": lines[2] if len(lines) > 2 else "",
        "interruptions_used": int(lines[3]) if len(lines) > 3 else used,
        "remaining_slots": int(lines[4]) if len(lines) > 4 else max(0, budget - used),
        "is_vip": is_vip,
        "jev_trace": jev_trace,
        "openai_trace": openai_trace,
    }


def run_proof_audit(which: str) -> dict:
    filename = "broken_policy.english" if which == "broken" else "bouncer.english"
    path = APP_DIR / filename
    source = path.read_text(encoding="utf-8")
    results, proved_rules, _ = prove_source(source, folder=APP_DIR)
    items = []
    held = failed = unknown = 0
    for r in results:
        if r.status == "holds":
            held += 1
        elif r.status == "fails":
            failed += 1
        else:
            unknown += 1
        items.append({
            "status": r.status,
            "line": getattr(r.line, "number", None),
            "message": r.message,
            "hint": r.hint,
        })
    for rule_text in proved_rules:
        items.append({
            "status": "rule_holds",
            "line": None,
            "message": f'Proved rule: "{rule_text}"',
            "hint": None,
        })
    lint_problems = [p.render() for p in lint(source, folder=APP_DIR)]
    return {
        "file": filename,
        "held": held,
        "failed": failed,
        "unknown": unknown,
        "rules_proved": len(proved_rules),
        "lint_count": len(lint_problems),
        "items": items,
    }


INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Personal Focus Bouncer — EnglishScript 0.1.0</title>
<style>
  :root {
    --bg: #141210; --panel: #1e1b17; --card: #26221d; --ink: #efe6d5; --muted: #a69984;
    --accent: #d97757; --ok: #4ade80; --warn: #fbbf24; --bad: #f87171; --border: #383129;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: system-ui, -apple-system, Segoe UI, sans-serif; background: var(--bg); color: var(--ink); line-height: 1.5; }
  header { padding: 20px 28px; border-bottom: 1px solid var(--border); display: flex; flex-wrap: wrap; gap: 14px; align-items: center; justify-content: space-between; }
  header h1 { margin: 0; font-size: 1.35rem; letter-spacing: 0.01em; }
  .pills { display: flex; gap: 8px; flex-wrap: wrap; }
  .pill { padding: 4px 10px; border-radius: 999px; font-size: 0.78rem; border: 1px solid var(--border); background: var(--panel); color: var(--muted); }
  .pill.on { border-color: #2f6f47; color: var(--ok); }
  main { max-width: 1100px; margin: 24px auto; padding: 0 20px 48px; display: grid; gap: 20px; }
  .tabs { display: flex; gap: 8px; }
  .tab { padding: 9px 16px; border-radius: 8px; border: 1px solid var(--border); background: var(--panel); color: var(--muted); cursor: pointer; font-weight: 600; }
  .tab.active { background: var(--accent); color: #19130f; border-color: var(--accent); }
  .grid { display: grid; grid-template-columns: 1.05fr 1fr; gap: 18px; }
  @media (max-width: 840px) { .grid { grid-template-columns: 1fr; } }
  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 18px; }
  .card h2 { margin: 0 0 12px; font-size: 1.05rem; }
  label { display: block; font-size: 0.82rem; color: var(--muted); margin: 10px 0 4px; }
  input, select, textarea { width: 100%; padding: 9px 11px; border-radius: 8px; border: 1px solid var(--border); background: var(--card); color: var(--ink); font: inherit; }
  textarea { min-height: 84px; resize: vertical; }
  .row { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 10px; }
  .presets { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0; }
  .btn { padding: 9px 14px; border-radius: 8px; border: 1px solid var(--border); background: var(--card); color: var(--ink); cursor: pointer; font-weight: 600; font-size: 0.86rem; }
  .btn.primary { background: var(--accent); border-color: var(--accent); color: #19130f; }
  .btn.small { padding: 5px 10px; font-size: 0.78rem; }
  .btn:disabled { opacity: 0.5; cursor: progress; }
  .badge { display: inline-block; padding: 3px 9px; border-radius: 6px; font-size: 0.78rem; font-weight: 700; text-transform: uppercase; }
  .badge.interrupt { background: #3b1c1c; color: var(--bad); }
  .badge.digest { background: #3b2f14; color: var(--warn); }
  .badge.silence { background: #1d2e24; color: var(--ok); }
  .badge.holds, .badge.rule_holds { background: #1d2e24; color: var(--ok); }
  .badge.fails { background: #3b1c1c; color: var(--bad); }
  .badge.unknown { background: #3b2f14; color: var(--warn); }
  pre { margin: 10px 0 0; padding: 12px; border-radius: 8px; background: #0f0d0b; border: 1px solid var(--border); overflow-x: auto; font-size: 0.82rem; white-space: pre-wrap; }
  .trace-item { padding: 8px 10px; border-radius: 8px; background: var(--card); border: 1px solid var(--border); margin-top: 8px; font-size: 0.85rem; }
  .hidden { display: none; }
</style>
</head>
<body>
<header>
  <div>
    <h1>Personal Focus &amp; Notification Bouncer</h1>
    <div style="font-size:0.84rem;color:var(--muted)">EnglishScript 0.1.0 · System 0 Rules · System 1 TypeSafe Jev · System 2 OpenAI · System 3 Formal Proofs</div>
  </div>
  <div class="pills" id="statusPills">
    <span class="pill" id="jevPill">System 1 Jev: checking...</span>
    <span class="pill" id="oaiPill">System 2 OpenAI: checking...</span>
    <span class="pill on">System 3 Prover: active</span>
  </div>
</header>
<main>
  <div class="tabs">
    <button class="tab active" onclick="showTab('triage', this)">Live 4-System Triage</button>
    <button class="tab" onclick="showTab('proofs', this)">System 3 Proofs (--prove)</button>
    <button class="tab" onclick="showTab('source', this)">EnglishScript 0.1.0 Source</button>
  </div>

  <section id="tab-triage" class="grid">
    <div class="card">
      <h2>Incoming Notification &amp; Focus Desk</h2>
      <div class="row">
        <div>
          <label>Focus Mode</label>
          <select id="mode">
            <option value="deep work" selected>deep work</option>
            <option value="sleep">sleep</option>
            <option value="free">free</option>
          </select>
        </div>
        <div>
          <label>Daily Budget</label>
          <input id="budget" type="number" min="0" max="20" value="3">
        </div>
        <div>
          <label>Used Today</label>
          <input id="used" type="number" min="0" max="20" value="0">
        </div>
      </div>
      <label>VIP Contacts (comma-separated)</label>
      <input id="vips" value="Mom, Partner, Dr. Patel">
      <div class="presets">
        <button class="btn small" onclick="fillPreset('spam')">Fake Urgent Spam</button>
        <button class="btn small" onclick="fillPreset('casual')">Friend Ramen Text</button>
        <button class="btn small" onclick="fillPreset('emergency')">Burst Pipe Emergency</button>
        <button class="btn small" onclick="fillPreset('vip')">Mom at Airport (VIP)</button>
      </div>
      <label>Sender</label>
      <input id="sender" value="Alex">
      <label>Message Body</label>
      <textarea id="body">Hey, want to grab ramen sometime this weekend?</textarea>
      <div style="margin-top:14px;display:flex;gap:10px;align-items:center">
        <button class="btn primary" id="runBtn" onclick="runTriage()">Triage Live (Jev + OpenAI)</button>
        <span id="triageStatus" style="font-size:0.84rem;color:var(--muted)"></span>
      </div>
    </div>

    <div class="card">
      <h2>4-System Decision Breakdown</h2>
      <div id="triageResult" style="color:var(--muted);font-size:0.9rem">Pick a preset or write any message, then click <b>Triage Live</b> to run real EnglishScript 0.1.0 with TypeSafe Jev and OpenAI.</div>
    </div>
  </section>

  <section id="tab-proofs" class="hidden">
    <div class="card">
      <h2>Compile-Time Formal Verification (System 3)</h2>
      <p style="margin-top:0;color:var(--muted);font-size:0.9rem">Every guardrail below is verified mathematically before execution across all rational inputs, all TypeSafe Jev probabilities (0%–100%), and all OpenAI replies.</p>
      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px">
        <button class="btn primary" onclick="runProof('safe')">Prove Safe Policy (bouncer.english)</button>
        <button class="btn" onclick="runProof('broken')">Prove Broken Policy (Watch Counterexample)</button>
      </div>
      <div id="proofResult" style="color:var(--muted)">Click a button above to run the real EnglishScript System 3 prover.</div>
    </div>
  </section>

  <section id="tab-source" class="hidden">
    <div class="card">
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px">
        <button class="btn small" onclick="loadSource('policy.english')">policy.english</button>
        <button class="btn small" onclick="loadSource('formatting.english')">formatting.english</button>
        <button class="btn small" onclick="loadSource('bouncer.english')">bouncer.english</button>
        <button class="btn small" onclick="loadSource('broken_policy.english')">broken_policy.english</button>
      </div>
      <pre id="sourceView">Select a chapter above.</pre>
    </div>
  </section>
</main>
<script>
const PRESETS = {
  spam: { sender: "FlashDeals", body: "URGENT! Claim your 90% off flash voucher before midnight!!!" },
  casual: { sender: "Alex", body: "Hey, want to grab ramen sometime this weekend?" },
  emergency: { sender: "Neighbor Sam", body: "Your basement pipe is leaking water onto the driveway right now, please come home!" },
  vip: { sender: "Mom", body: "Landing at Terminal 2 in 20 minutes, can you pick me up?" },
};
function fillPreset(k) {
  document.getElementById("sender").value = PRESETS[k].sender;
  document.getElementById("body").value = PRESETS[k].body;
}
function showTab(name, el) {
  for (const id of ["triage", "proofs", "source"]) {
    document.getElementById("tab-" + id).classList.toggle("hidden", id !== name);
  }
  document.querySelectorAll(".tab").forEach(b => b.classList.remove("active"));
  el.classList.add("active");
  if (name === "proofs") runProof("safe");
  if (name === "source") loadSource("policy.english");
}
async function checkStatus() {
  const r = await fetch("/api/status");
  const d = await r.json();
  const jp = document.getElementById("jevPill");
  const op = document.getElementById("oaiPill");
  jp.textContent = d.jev_ready ? "System 1 Jev: connected" : "System 1 Jev: offline";
  jp.classList.toggle("on", d.jev_ready);
  op.textContent = d.openai_ready ? `System 2 OpenAI (${d.openai_model}): connected` : "System 2 OpenAI: offline";
  op.classList.toggle("on", d.openai_ready);
}
function esc(s) { return String(s ?? "").replace(/[&<>]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;"}[c])); }
async function runTriage() {
  const btn = document.getElementById("runBtn");
  const st = document.getElementById("triageStatus");
  btn.disabled = true; st.textContent = "Calling TypeSafe Jev & OpenAI...";
  try {
    const res = await fetch("/api/triage", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        mode: document.getElementById("mode").value,
        budget: Number(document.getElementById("budget").value),
        used: Number(document.getElementById("used").value),
        vips: document.getElementById("vips").value,
        sender: document.getElementById("sender").value,
        body: document.getElementById("body").value,
      }),
    });
    const d = await res.json();
    if (!res.ok) throw new Error(d.error || "Request failed");
    document.getElementById("used").value = d.interruptions_used;
    const v = d.verdict || {};
    const tag = v.variant || "unknown";
    let html = `<div style="display:flex;align-items:center;gap:10px;margin-bottom:10px">
      <span class="badge ${esc(tag)}">${esc(tag)}</span>
      <span style="font-size:0.85rem;color:var(--muted)">Clock ${esc(d.clock)} · ${esc(d.signals)} · VIP: ${d.is_vip ? "yes" : "no"} · Slots left: ${d.remaining_slots}</span>
    </div>`;
    if (tag === "digest") {
      html += `<div class="trace-item"><b>Headline:</b> ${esc(v.headline)}<br><b>Auto-reply draft:</b> ${esc(v["response draft"])}<br><b>Clamped Wait:</b> ${esc(v["wait minutes"])} minutes (proved 5–180m)</div>`;
    } else {
      html += `<div class="trace-item"><b>Reason:</b> ${esc(v.reason)}</div>`;
    }
    if (d.jev_trace && d.jev_trace.length) {
      html += `<h3 style="margin:14px 0 4px;font-size:0.9rem">System 1 — TypeSafe Jev Judgements</h3>`;
      for (const j of d.jev_trace) {
        const val = typeof j.answer === "number" ? (j.answer * 100).toFixed(1) + "%" : JSON.stringify(j.answer);
        html += `<div class="trace-item"><div>${esc(j.question)}</div><div style="color:var(--accent);font-family:monospace">${esc(val)}</div></div>`;
      }
    }
    if (d.openai_trace && d.openai_trace.length) {
      html += `<h3 style="margin:14px 0 4px;font-size:0.9rem">System 2 — OpenAI Structured JSON Brief</h3>`;
      for (const o of d.openai_trace) {
        html += `<pre>${esc(o.reply)}</pre>`;
      }
    }
    html += `<h3 style="margin:14px 0 4px;font-size:0.9rem">System 0 — Verdict JSON</h3><pre>${esc(JSON.stringify(v, null, 2))}</pre>`;
    document.getElementById("triageResult").innerHTML = html;
    st.textContent = "Done.";
  } catch (e) {
    document.getElementById("triageResult").innerHTML = `<div class="trace-item" style="color:var(--bad)">${esc(e.message)}</div>`;
    st.textContent = "Error.";
  } finally {
    btn.disabled = false;
  }
}
async function runProof(which) {
  const el = document.getElementById("proofResult");
  el.textContent = "Running System 3 prover...";
  const res = await fetch("/api/prove?which=" + encodeURIComponent(which));
  const d = await res.json();
  let html = `<div style="margin-bottom:10px"><b>${esc(d.file)}</b> — <span style="color:var(--ok)">${d.held} held</span>, <span style="color:var(--bad)">${d.failed} failed</span>, <span style="color:var(--warn)">${d.unknown} unknown</span>, <span style="color:var(--ok)">${d.rules_proved} rules proved</span> (lint issues: ${d.lint_count})</div>`;
  for (const item of d.items) {
    html += `<div class="trace-item"><span class="badge ${esc(item.status)}">${esc(item.status)}</span> ${item.line ? "line " + item.line + ": " : ""}${esc(item.message)}${item.hint ? "<div style='color:var(--muted);margin-top:4px'>" + esc(item.hint) + "</div>" : ""}</div>`;
  }
  el.innerHTML = html;
}
async function loadSource(name) {
  const res = await fetch("/api/source?file=" + encodeURIComponent(name));
  document.getElementById("sourceView").textContent = await res.text();
}
checkStatus();
</script>
</body>
</html>
"""


def make_handler(jev_key: str | None, openai_key: str | None, openai_model: str):
    allowed_sources = {"policy.english", "formatting.english", "bouncer.english", "broken_policy.english"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def send_json(self, code: int, obj: dict):
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path == "/" or self.path.startswith("/index.html"):
                raw = INDEX_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if self.path == "/api/status":
                self.send_json(200, {
                    "jev_ready": bool(jev_key),
                    "openai_ready": bool(openai_key),
                    "openai_model": openai_model,
                })
                return
            if self.path.startswith("/api/prove"):
                which = "broken" if "which=broken" in self.path else "safe"
                self.send_json(200, run_proof_audit(which))
                return
            if self.path.startswith("/api/source"):
                _, _, qs = self.path.partition("file=")
                name = qs.split("&")[0]
                if name not in allowed_sources:
                    self.send_json(404, {"error": "unknown chapter"})
                    return
                raw = (APP_DIR / name).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            self.send_json(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/api/triage":
                self.send_json(404, {"error": "not found"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
                result = run_single_triage(payload, jev_key, openai_key, openai_model)
                self.send_json(200, result)
            except Exception as error:
                self.send_json(400, {"error": html.escape(str(error))})

    return Handler


def main():
    parser = argparse.ArgumentParser(description="Run the local Personal Focus Bouncer web app.")
    parser.add_argument("--port", type=int, default=8771)
    parser.add_argument("--keys-file", type=Path, default=DEFAULT_KEYS_FILE)
    parser.add_argument("--openai-model", default=DEFAULT_OPENAI_MODEL)
    args = parser.parse_args()
    jev_key, openai_key = load_credentials(args.keys_file)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(jev_key, openai_key, args.openai_model))
    print(f"Personal Focus Bouncer running at http://127.0.0.1:{args.port}")
    print(f"  System 1 (TypeSafe Jev): {'loaded' if jev_key else 'not set'}")
    print(f"  System 2 (OpenAI {args.openai_model}): {'loaded' if openai_key else 'not set'}")
    print("  System 3 (EnglishScript Prover): active")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
