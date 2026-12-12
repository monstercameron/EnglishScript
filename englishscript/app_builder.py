from __future__ import annotations

import asyncio
import base64
import html
import io
import json
import py_compile
import sys
import tempfile
import zipfile
from pathlib import Path

from . import EnglishError, compile_source
from .libraries import _web_style as web_style
from .libraries import page as page_lib

DEFAULT_PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/"
PYODIDE_CACHE_TAG = "cpython-312"
EXCLUDED_MODULES = frozenset({
    "server.py", "rename.py", "tour.py", "app_builder.py",
    "vulkan.py", "_spirv.py", "_vk.py", "system.py",
    "lean_backend.py", "web_targets.py", "_hybrid.py",
})


def build_runtime_zip():
    pkg_root = Path(__file__).resolve().parent
    include_pyc = sys.implementation.cache_tag == PYODIDE_CACHE_TAG
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        with tempfile.TemporaryDirectory() as tmp:
            for path in sorted(pkg_root.rglob("*.py")):
                if path.name in EXCLUDED_MODULES:
                    continue
                rel = path.relative_to(pkg_root.parent).as_posix()
                data = path.read_bytes().replace(b"\r\n", b"\n")
                info = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(info, data)
                if include_pyc:
                    src_tmp = Path(tmp) / rel
                    src_tmp.parent.mkdir(parents=True, exist_ok=True)
                    src_tmp.write_bytes(data)
                    pyc_path = src_tmp.parent / "__pycache__" / f"{path.stem}.{PYODIDE_CACHE_TAG}.pyc"
                    pyc_path.parent.mkdir(parents=True, exist_ok=True)
                    py_compile.compile(
                        str(src_tmp),
                        cfile=str(pyc_path),
                        dfile=f"/site/{rel}",
                        doraise=True,
                        invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
                    )
                    pyc_rel = f"{Path(rel).parent.as_posix()}/__pycache__/{path.stem}.{PYODIDE_CACHE_TAG}.pyc"
                    pinfo = zipfile.ZipInfo(pyc_rel, date_time=(2026, 1, 1, 0, 0, 0))
                    pinfo.compress_type = zipfile.ZIP_DEFLATED
                    zf.writestr(pinfo, pyc_path.read_bytes())
    return buf.getvalue()


def _collect_chapters(program, folder):
    files = {}
    if folder is None:
        return files
    base_dir = Path(folder).resolve()
    for unit in program.compiler.chapters.values():
        if unit.path is None or unit is program.compiler.main:
            continue
        p = Path(unit.path).resolve()
        try:
            rel = p.relative_to(base_dir).as_posix()
        except ValueError:
            rel = unit.file or p.name
        files[rel] = p.read_text(encoding="utf-8").replace("\r\n", "\n")
    return files


def _dry_run_metadata(program):
    title = "EnglishScript App"
    description = ""
    theme = "system"
    css = ""
    font_urls = []
    try:
        saved_store = dict(page_lib.STORE)
        page_lib._HEADLESS_DEPTH += 1
        try:
            if program.compiler.timed or program.compiler.uses_web():
                async def _probe():
                    w = await program.run_async(out=lambda *_: None, simulated=True)
                    if w.strands is not None:
                        w.strands.close()
                    return w
                try:
                    asyncio.get_running_loop()
                    running = True
                except RuntimeError:
                    running = False
                if running:
                    import concurrent.futures
                    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                        world = pool.submit(asyncio.run, _probe()).result()
                else:
                    world = asyncio.run(_probe())
            else:
                world = program.run(out=lambda *_: None)
        finally:
            page_lib._HEADLESS_DEPTH -= 1
            page_lib.STORE.clear()
            page_lib.STORE.update(saved_store)
        doc = page_lib._state(world)["backend"].document
        if getattr(doc, "title", ""):
            title = doc.title
        if getattr(doc, "description", ""):
            description = doc.description
        if getattr(doc, "theme", ""):
            theme = doc.theme
        if getattr(doc, "css", ""):
            css = doc.css
        for url in getattr(doc, "font_urls", ()):
            safe = web_style.validate_font_url(url)
            if safe and safe not in font_urls:
                font_urls.append(safe)
    except Exception:
        pass
    return title, description, theme, css, font_urls


def build_app_html(
    source,
    *,
    folder=None,
    name=None,
    pyodide_url=DEFAULT_PYODIDE_URL,
    runtime_zip=None,
    extra_files=None,
    allow_hosts=None,
):
    program = compile_source(source, folder=folder, name=name)
    if "system" in program.compiler.libraries:
        raise EnglishError(
            'The "system" library accesses local files and arguments and cannot be packaged into a browser app.',
            stage="compile",
            hint='Remove "Use the system library." or run this program with python -m englishscript.',
            teach="library",
        )
    chapters = _collect_chapters(program, folder)
    if extra_files:
        for rel, text in extra_files.items():
            clean_rel = str(rel).replace("\\", "/").lstrip("/")
            if ".." not in clean_rel.split("/"):
                chapters[clean_rel] = str(text).replace("\r\n", "\n")
    title, description, theme, initial_css, font_urls = _dry_run_metadata(program)
    zip_bytes = runtime_zip if runtime_zip is not None else build_runtime_zip()
    payload = {
        "main": source.replace("\r\n", "\n"),
        "name": name or "app.english",
        "chapters": chapters,
        "timed": bool(program.compiler.timed or program.compiler.asks or program.compiler.uses_web()),
        "allow_hosts": list(allow_hosts) if allow_hosts is not None else None,
    }
    payload_b64 = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("ascii")
    zip_b64 = base64.b64encode(zip_bytes).decode("ascii")
    pyodide_base = pyodide_url if pyodide_url.endswith("/") else pyodide_url + "/"
    pyodide_base_js = json.dumps(pyodide_base).replace("<", "\\u003c")
    theme_attr = f' data-theme="{html.escape(theme, quote=True)}"' if theme in ("light", "dark") else ""
    desc_tag = f'\n<meta name="description" content="{html.escape(description, quote=True)}">' if description else ""
    font_tags = ""
    if font_urls:
        links = [
            '<link rel="preconnect" href="https://fonts.googleapis.com">',
            '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>',
        ]
        for url in font_urls:
            links.append(f'<link rel="stylesheet" href="{html.escape(url, quote=True)}">')
        font_tags = "\n" + "\n".join(links)
    safe_css = initial_css.replace("</", "<\\/")

    return f'''<!doctype html>
<html lang="en"{theme_attr}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title, quote=False)}</title>{desc_tag}{font_tags}
<style id="es-boot-style">
  #es-splash {{
    min-height: 100dvh; display: flex; flex-direction: column; align-items: center; justify-content: center;
    gap: 12px; padding: 24px; text-align: center;
    background: var(--es-token-surface, #f7f5f0); color: var(--es-token-ink, #1b1917);
    font-family: var(--es-default-font, system-ui, -apple-system, sans-serif);
  }}
  #es-splash[hidden] {{ display: none !important; }}
  #es-splash .es-bar {{ width: min(280px, 80vw); height: 6px; border-radius: 999px; background: var(--es-token-border, #d6d3cd); overflow: hidden; }}
  #es-splash .es-fill {{ height: 100%; width: 15%; background: var(--es-token-accent, #2563eb); transition: width 0.25s ease; }}
  #es-splash .es-msg {{ font-size: 0.95rem; color: var(--es-token-muted, #6b655e); max-width: 440px; }}
  #es-splash .es-err {{ color: var(--es-token-bad, #b91c1c); white-space: pre-wrap; text-align: left; font-family: ui-monospace, monospace; font-size: 0.85rem; max-width: 680px; padding: 12px 16px; border: 1px solid currentColor; border-radius: 8px; }}
</style>
<style id="es-app-style">
{safe_css}
</style>
</head>
<body>
<div id="es-splash" role="status" aria-live="polite">
  <strong>{html.escape(title, quote=False)}</strong>
  <div class="es-bar"><div class="es-fill" id="es-fill"></div></div>
  <div class="es-msg" id="es-msg">Starting WebAssembly runtime…</div>
</div>
<main id="englishscript-page"></main>
<script id="es-payload" type="application/octet-stream">{payload_b64}</script>
<script id="es-runtime" type="application/octet-stream">{zip_b64}</script>
<script type="module">
const PYODIDE_BASE = {pyodide_base_js};
const splash = document.getElementById("es-splash");
const msg = document.getElementById("es-msg");
const fill = document.getElementById("es-fill");

function progress(pct, text) {{
  fill.style.width = pct + "%";
  msg.textContent = text;
}}

function showError(text) {{
  msg.className = "es-err";
  msg.textContent = text;
}}

function decodeB64Bytes(id) {{
  const b64 = document.getElementById(id).textContent.trim();
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes;
}}

async function boot() {{
  if (location.protocol === "file:" && !/^https?:\\/\\//i.test(PYODIDE_BASE)) {{
    showError("Local WebAssembly files cannot be fetched over file://.\\nServe this folder with: python -m http.server");
    return;
  }}
  progress(25, "Loading Pyodide WebAssembly…");
  const mod = await import(PYODIDE_BASE + "pyodide.mjs");
  const pyodide = await mod.loadPyodide({{ indexURL: PYODIDE_BASE }});
  progress(65, "Unpacking EnglishScript runtime…");
  pyodide.unpackArchive(decodeB64Bytes("es-runtime"), "zip", {{ extractDir: "/site" }});
  const payload = JSON.parse(new TextDecoder().decode(decodeB64Bytes("es-payload")));
  pyodide.FS.mkdirTree("/work");
  for (const [rel, text] of Object.entries(payload.chapters || {{}})) {{
    const full = "/work/" + rel;
    const dir = full.slice(0, full.lastIndexOf("/"));
    pyodide.FS.mkdirTree(dir);
    pyodide.FS.writeFile(full, text);
  }}
  pyodide.FS.writeFile("/work/" + payload.name, payload.main);
  progress(85, "Compiling and verifying EnglishScript…");
  pyodide.globals.set("_es_main_name", payload.name);
  pyodide.globals.set("_es_timed", Boolean(payload.timed));
  pyodide.globals.set("_es_allow_hosts", payload.allow_hosts || null);
  await pyodide.runPythonAsync(`
import asyncio, os, sys
sys.path.insert(0, "/site")
os.chdir("/work")
from englishscript import compile_file
from englishscript.libraries import page as _es_page, web as _es_web

_es_hosts = list(_es_allow_hosts) if _es_allow_hosts is not None else None
_es_browser_web = _es_web.make_browser_handler(allow_hosts=_es_hosts)
_es_program = compile_file("/work/" + _es_main_name)
if _es_timed or _es_program.compiler.timed or _es_program.compiler.uses_web():
    _es_world = await _es_program.run_async(out=lambda *_: None, web=_es_browser_web)
else:
    _es_world = _es_program.run(out=lambda *_: None, web=_es_browser_web)
`);
  progress(100, "Ready.");
  splash.hidden = true;
}}

boot().catch(err => showError(String(err && err.stack ? err.stack : err)));
</script>
</body>
</html>
'''


def build_app_file(source_path, output_path, *, pyodide_url=DEFAULT_PYODIDE_URL, extra_files=None, allow_hosts=None):
    src = Path(source_path).resolve()
    text = src.read_text(encoding="utf-8")
    rendered = build_app_html(
        text, folder=src.parent, name=src.name, pyodide_url=pyodide_url, extra_files=extra_files, allow_hosts=allow_hosts,
    )
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(rendered, encoding="utf-8", newline="\n")
    return out
