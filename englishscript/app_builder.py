from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
import html
import io
import json
import py_compile
import re
import sys
import tempfile
import zipfile
from pathlib import Path

from . import EnglishError, _hybrid, compile_source
from .libraries import _web_style as web_style
from .libraries import page as page_lib

DEFAULT_PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/"
PYODIDE_CACHE_TAG = "cpython-312"
EXCLUDED_MODULES = frozenset({
    "server.py", "rename.py", "tour.py", "app_builder.py",
    "vulkan.py", "_spirv.py", "_vk.py", "system.py",
    "lean_backend.py", "web_targets.py", "_hybrid.py", "_page_server.py",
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


def _collect_chapters(program, folder, source=""):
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
    _add_replacements(files, base_dir, source)
    return files


_REPLACES = re.compile(r'^\s*Replace the [^"\n]*? chapter with "([^"\n]+)"', re.I | re.M)


def _add_replacements(files, base_dir, main_text):
    """The files that a "Replace the ... chapter" sentence reads while the program runs."""
    waiting = [main_text, *files.values()]
    while waiting:
        folders = {Path(name).parent for name in files} | {Path()}
        for name in [folder / said for said in _REPLACES.findall(waiting.pop()) for folder in sorted(folders)]:
            beside = (base_dir / name).resolve()
            if name.as_posix() not in files and beside.is_relative_to(base_dir) and beside.is_file():
                files[name.as_posix()] = beside.read_text(encoding="utf-8").replace("\r\n", "\n")
                waiting.append(files[name.as_posix()])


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


def _refuse_what_stays_behind(compiler):
    for library in sorted(compiler.libraries):
        if f"{library}.py" in EXCLUDED_MODULES:
            raise EnglishError(
                f'The "{library}" library works only on a computer of your own, so it isn\'t in a browser app.',
                stage="compile", teach="library",
                hint=f'Remove "Use the {library} library." or run this program with python -m englishscript.')


def _may_be_rewritten(compiler):
    """Such a verb runs only with its proof, so the page has to prove the program again."""
    return any(getattr(shape, "may_be_rewritten", False) for _, proc in compiler.procs.every()
               for shape in getattr(proc, "shapes", (proc,)))


def build_app_html(
    source,
    *,
    folder=None,
    name=None,
    pyodide_url=DEFAULT_PYODIDE_URL,
    runtime_zip=None,
    extra_files=None,
    allow_hosts=None,
    answers=None,
    ai_proxy=None,
):
    program = compile_source(source, folder=folder, name=name)
    if "system" in program.compiler.libraries:
        raise EnglishError(
            'The "system" library accesses local files and arguments and cannot be packaged into a browser app.',
            stage="compile",
            hint='Remove "Use the system library." or run this program with python -m englishscript.',
            teach="library",
        )
    _refuse_what_stays_behind(program.compiler)
    chapters = _collect_chapters(program, folder, source)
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
        "answers": answers,
        "ai_proxy": ai_proxy,
        "proves": _may_be_rewritten(program.compiler),
        "says": "page" not in program.compiler.libraries,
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
  #es-said {{ margin: 32px auto; padding: 0 20px; max-width: 42rem; line-height: 1.6; overflow-wrap: anywhere;
    font-family: var(--es-default-font, system-ui, -apple-system, sans-serif); }}
  #es-said p {{ margin: 0 0 0.5em; min-height: 1em; white-space: pre-wrap; }}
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
<main id="englishscript-page">{'' if "page" in program.compiler.libraries else '<div id="es-said" role="log"></div>'}</main>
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
  progress(85, "Reading the program…");
  pyodide.globals.set("_es_main_name", payload.name);
  pyodide.globals.set("_es_proves", Boolean(payload.proves));
  pyodide.globals.set("_es_says", Boolean(payload.says));
  pyodide.globals.set("_es_timed", Boolean(payload.timed));
  pyodide.globals.set("_es_allow_hosts", payload.allow_hosts || null);
  pyodide.globals.set("_es_ai_proxy", payload.ai_proxy || "");
  if (payload.answers) pyodide.FS.writeFile("/answers.jsonl", payload.answers);
  pyodide.globals.set("_es_answers", payload.answers ? "/answers.jsonl" : "");
  await pyodide.runPythonAsync(`
import asyncio, os, sys
sys.path.insert(0, "/site")
os.chdir("/work")
from englishscript import EnglishError, compile_source
from englishscript._page_listener import page_listeners as _es_page_listeners
from englishscript.libraries import page as _es_page, web as _es_web

_es_hosts = list(_es_allow_hosts) if _es_allow_hosts is not None else None
_es_browser_web = _es_web.make_browser_handler(allow_hosts=_es_hosts)
with open("/work/" + _es_main_name, encoding="utf-8") as _es_file:
    _es_program = compile_source(_es_file.read(), folder="/work", name=_es_main_name, prove=_es_proves)
def _es_out(text=""):
    if _es_says:
        import js
        line = js.document.createElement("p")
        line.textContent = str(text)
        js.document.getElementById("es-said").appendChild(line)
_es_who = _es_page_listeners(_es_answers, _es_ai_proxy)
_es_who = dict(model=_es_who[0], judge=_es_who[1], judges=_es_who.judges)
_es_problem = ""
try:
    if _es_timed or _es_program.compiler.timed or _es_program.compiler.uses_web():
        _es_world = await _es_program.run_async(out=_es_out, web=_es_browser_web, **_es_who)
    else:
        _es_world = _es_program.run(out=_es_out, web=_es_browser_web, **_es_who)
except EnglishError as _es_error:
    _es_problem = _es_error.render(_es_main_name)
`);
  const problem = pyodide.globals.get("_es_problem");
  if (problem) {{
    showError(problem);
    return;
  }}
  progress(100, "Ready.");
  splash.hidden = true;
}}

boot().catch(err => showError(String(err && err.stack ? err.stack : err)));
</script>
</body>
</html>
'''


def build_app_file(source_path, output_path, *, pyodide_url=DEFAULT_PYODIDE_URL, extra_files=None, allow_hosts=None,
                   answers=None, ai_proxy=None):
    src = Path(source_path).resolve()
    text = src.read_text(encoding="utf-8")
    rendered = build_app_html(
        text, folder=src.parent, name=src.name, pyodide_url=pyodide_url, extra_files=extra_files, allow_hosts=allow_hosts,
        answers=answers, ai_proxy=ai_proxy,
    )
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(rendered, encoding="utf-8", newline="\n")
    return out


_VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})
_CONTROL_TAGS = frozenset({"button", "input", "textarea", "select", "canvas"})
_FOR_ROUTE_RE = re.compile(r'^\s*For\s+"(/[^"]*)"\s*:\s*$', re.IGNORECASE)
_WHENEVER_BUTTON_RE = re.compile(r"^\s*Whenever\s+(.+?)\s+(?:is|becomes)\s+pressed\s*:\s*$", re.IGNORECASE)
_USE_THEME_RE = re.compile(r"^\s*Use\s+(dark|light)\s+mode\s*\.\s*$", re.IGNORECASE)
_TOGGLE_THEME_RE = re.compile(r"^\s*Toggle\s+dark\s+mode\s*\.\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class RouteReport:
    route: str
    file_path: str
    mode: str
    reason: str
    title: str
    description: str
    controls: tuple[str, ...]
    snippet_buttons: int


@dataclass(frozen=True)
class HybridSiteBuild:
    files: dict[str, bytes]
    reports: tuple[RouteReport, ...]


def _normalize_route(path: str) -> str:
    text = str(path or "").strip()
    if text.startswith("#"):
        text = text[1:]
    if not text or text == "/":
        return "/"
    if not text.startswith("/"):
        text = "/" + text
    while "//" in text:
        text = text.replace("//", "/")
    if len(text) > 1 and text.endswith("/"):
        text = text[:-1]
    return text


def _all_source_texts(program, source: str) -> list[str]:
    texts = [source]
    for unit in program.compiler.chapters.values():
        if unit is program.compiler.main:
            continue
        if unit.path is not None and Path(unit.path).is_file():
            try:
                texts.append(Path(unit.path).read_text(encoding="utf-8"))
            except OSError:
                pass
    return texts


def discover_routes(program, source: str) -> tuple[str, ...]:
    found = ["/"]
    seen = {"/"}
    table = getattr(program.compiler, "web_routes", None)
    if table is not None and hasattr(table, "routes"):
        for route in table.routes:
            pattern = getattr(route, "pattern", "")
            if pattern and "{" not in pattern:
                norm = _normalize_route(pattern)
                if norm not in seen:
                    seen.add(norm)
                    found.append(norm)
    for text in _all_source_texts(program, source):
        for raw_line in text.splitlines():
            match = _FOR_ROUTE_RE.match(raw_line)
            if match:
                norm = _normalize_route(match.group(1))
                if norm not in seen:
                    seen.add(norm)
                    found.append(norm)
    rest = sorted(r for r in found if r != "/")
    return ("/", *rest)


def _route_file_map(routes: tuple[str, ...], *, flat_html: bool = True, reserved_files=()) -> dict[str, str]:
    reserved = {str(item).replace("\\", "/").lstrip("/") for item in reserved_files}
    mapping: dict[str, str] = {}
    for route in routes:
        clean = _normalize_route(route)
        if clean == "/":
            mapping[clean] = "index.html"
            continue
        segments = [seg for seg in clean.lstrip("/").split("/") if seg and seg not in (".", "..")]
        if not segments:
            mapping[clean] = "index.html"
            continue
        if flat_html and len(segments) == 1:
            candidate = f"{segments[0]}.html"
            if candidate not in reserved:
                mapping[clean] = candidate
                continue
        mapping[clean] = "/".join(segments) + "/index.html"
    return mapping


def _href_for_route(target_file: str, root_prefix: str) -> str:
    if target_file.endswith("/index.html"):
        folder = target_file[:-len("index.html")]
        return (root_prefix + folder) or "./"
    return root_prefix + target_file


def _rewrite_href(href: str, route_files: dict[str, str], root_prefix: str) -> str:
    raw = str(href or "").strip()
    if not raw:
        return raw
    if raw.startswith("#/"):
        path_part = raw[1:]
        frag = ""
        if "#" in path_part:
            path_part, frag = path_part.split("#", 1)
            frag = "#" + frag
        norm = _normalize_route(path_part)
        if norm in route_files:
            return _href_for_route(route_files[norm], root_prefix) + frag
        return raw
    if raw.startswith(("#", "http://", "https://", "mailto:", "tel:", "javascript:", "data:", "/")):
        return raw
    if root_prefix:
        return root_prefix + raw
    return raw


def _detect_theme_buttons(program) -> dict[str, tuple[str | None, str | None]]:
    found: dict[str, tuple[str | None, str | None]] = {}
    reactions = getattr(program.compiler, "reactions_sym", ()) or ()
    for entry in reactions:
        if len(entry) < 3 or entry[0] != "button":
            continue
        body_syms, header_line = entry[1], entry[2]
        match = _WHENEVER_BUTTON_RE.match(getattr(header_line, "text", "") or "")
        if not match:
            continue
        button_name = match.group(1).strip()
        button_key = button_name.casefold()
        raw_lines = []

        def gather_lines(ln):
            if ln is None:
                return
            raw_lines.append(getattr(ln, "text", "") or "")
            for ch in getattr(ln, "children", ()) or ():
                gather_lines(ch)

        for child in getattr(header_line, "children", ()) or ():
            gather_lines(child)

        uses_dark = any(_USE_THEME_RE.match(t) and _USE_THEME_RE.match(t).group(1).lower() == "dark" for t in raw_lines)
        uses_light = any(_USE_THEME_RE.match(t) and _USE_THEME_RE.match(t).group(1).lower() == "light" for t in raw_lines)
        uses_toggle = any(_TOGGLE_THEME_RE.match(t) for t in raw_lines)
        if not ((uses_dark and uses_light) or uses_toggle):
            continue

        allowed = True
        dark_label = None
        light_label = None

        def check_syms(nodes, branch_mode=None):
            nonlocal allowed, dark_label, light_label
            for sym in nodes or ():
                if sym is None:
                    continue
                cls = sym.__class__.__name__
                if cls == "SNoop":
                    continue
                if cls == "SAssign":
                    if sym.target_kind == "var" and getattr(sym, "val_type", "") == "yes or no":
                        continue
                    if (sym.target_kind == "field"
                            and getattr(sym, "prop", "") == "label"
                            and getattr(sym.target, "value", None) == button_key
                            and sym.expr.__class__.__name__ == "SConst"
                            and isinstance(sym.expr.value, str)):
                        if branch_mode == "dark":
                            dark_label = sym.expr.value
                        elif branch_mode == "light":
                            light_label = sym.expr.value
                        continue
                    allowed = False
                    return
                if cls == "SIf":
                    for _, branch in getattr(sym, "branches", ()):
                        mode = _branch_theme_mode(branch, header_line)
                        check_syms(branch, mode or branch_mode)
                    else_steps = getattr(sym, "else_steps", ()) or ()
                    if else_steps:
                        mode = _branch_theme_mode(else_steps, header_line)
                        check_syms(else_steps, mode or branch_mode)
                    continue
                allowed = False
                return

        check_syms(body_syms)
        if allowed:
            if dark_label is None or light_label is None:
                dl, ll = _extract_theme_labels_from_lines(raw_lines)
                dark_label = dark_label or dl
                light_label = light_label or ll
            found[button_key] = (light_label, dark_label)
    return found


def _branch_theme_mode(branch_syms, header_line) -> str | None:
    line_nos = {getattr(getattr(s, "line", None), "number", None) for s in branch_syms}
    line_nos.discard(None)
    if not line_nos:
        return None
    lo, hi = min(line_nos) - 1, max(line_nos) + 1
    mode = None

    def scan(ln):
        nonlocal mode
        if ln is None:
            return
        num = getattr(ln, "number", None)
        text = getattr(ln, "text", "") or ""
        if num is not None and lo <= num <= hi:
            m = _USE_THEME_RE.match(text)
            if m:
                mode = m.group(1).lower()
        for ch in getattr(ln, "children", ()) or ():
            scan(ch)

    scan(header_line)
    return mode


def _extract_theme_labels_from_lines(raw_lines: list[str]) -> tuple[str | None, str | None]:
    dark_label = None
    light_label = None
    cur = None
    label_re = re.compile(r'label\s+to\s+"([^"]+)"', re.IGNORECASE)
    for text in raw_lines:
        m = _USE_THEME_RE.match(text)
        if m:
            cur = m.group(1).lower()
        lm = label_re.search(text)
        if lm:
            if cur == "dark" and dark_label is None:
                dark_label = lm.group(1)
            elif cur == "light" and light_label is None:
                light_label = lm.group(1)
    return dark_label, light_label


def _render_prerendered_node(
    node,
    omitted_ids: set[int],
    *,
    route_files: dict[str, str],
    root_prefix: str,
    theme_buttons: dict[str, tuple[str | None, str | None]],
    skip_hidden: bool = True,
) -> str:
    if id(node) in omitted_ids:
        return ""
    if skip_hidden and getattr(node, "hidden", False):
        return ""
    tag = str(node.tag).lower()
    attrs = []
    seen_attrs = set()

    if node.className:
        attrs.append(f'class="{html.escape(str(node.className), quote=True)}"')
        seen_attrs.add("class")

    style_parts = []
    if node.attributes.get("style"):
        style_parts.append(str(node.attributes["style"]).strip().rstrip(";"))
    for prop, val in getattr(node, "styles", {}).items():
        if val is not None and val != "":
            style_parts.append(f"{prop}: {val}")

    data_name = str(node.attributes.get("data-name") or "").strip()
    is_theme_btn = tag == "button" and data_name.casefold() in theme_buttons

    for k, v in node.attributes.items():
        lk = str(k).lower()
        if lk in ("class", "style"):
            continue
        if lk == "hidden" and not node.hidden and str(v) == "false":
            continue
        val_str = str(v)
        if tag == "a" and lk == "href":
            val_str = _rewrite_href(val_str, route_files, root_prefix)
        attrs.append(f'{html.escape(k, quote=True)}="{html.escape(val_str, quote=True)}"')
        seen_attrs.add(lk)

    if is_theme_btn:
        if "data-es-theme-toggle" not in seen_attrs:
            attrs.append('data-es-theme-toggle="true"')
            seen_attrs.add("data-es-theme-toggle")
        light_label, dark_label = theme_buttons[data_name.casefold()]
        if light_label and "data-theme-light-label" not in seen_attrs:
            attrs.append(f'data-theme-light-label="{html.escape(light_label, quote=True)}"')
        if dark_label and "data-theme-dark-label" not in seen_attrs:
            attrs.append(f'data-theme-dark-label="{html.escape(dark_label, quote=True)}"')

    if style_parts:
        merged_style = "; ".join(part for part in style_parts if part)
        attrs.append(f'style="{html.escape(merged_style, quote=True)}"')
        seen_attrs.add("style")

    if tag == "input":
        if node.value != "" and "value" not in seen_attrs:
            attrs.append(f'value="{html.escape(str(node.value), quote=True)}"')
        if node.checked and "checked" not in seen_attrs:
            attrs.append("checked")
    if tag == "option" and node.selected and "selected" not in seen_attrs:
        attrs.append("selected")
    if tag in ("details", "dialog") and node.open and "open" not in seen_attrs:
        attrs.append("open")
    if node.hidden and "hidden" not in seen_attrs:
        attrs.append("hidden")
    if node.disabled and "disabled" not in seen_attrs:
        attrs.append("disabled")

    open_tag = f"<{tag}" + (" " + " ".join(attrs) if attrs else "") + ">"
    if tag in _VOID_TAGS:
        return open_tag
    if tag == "textarea":
        body = html.escape(str(node.value if node.value != "" else node.textContent), quote=False)
        return f"{open_tag}{body}</{tag}>"
    if node.children:
        inner = "".join(
            _render_prerendered_node(
                child,
                omitted_ids,
                route_files=route_files,
                root_prefix=root_prefix,
                theme_buttons=theme_buttons,
                skip_hidden=skip_hidden,
            )
            for child in node.children
        )
    else:
        inner = html.escape(str(node.textContent or ""), quote=False)
    return f"{open_tag}{inner}</{tag}>"


def _first_visible_paragraph_text(root_node, omitted_ids: set[int]) -> str:
    def walk(node):
        if id(node) in omitted_ids or getattr(node, "hidden", False):
            return ""
        tag = str(getattr(node, "tag", "") or "").lower()
        if tag in ("nav", "footer", "aside"):
            return ""
        if tag == "p":
            text = " ".join(str(getattr(node, "textContent", "") or "").split())
            if text:
                return text[:240]
        for child in getattr(node, "children", ()) or ():
            found = walk(child)
            if found:
                return found
        return ""

    for child in getattr(root_node, "children", ()) or ():
        found = walk(child)
        if found:
            return found
    return ""


def _inspect_visible_controls(root_node, omitted_ids: set[int], theme_buttons: dict[str, tuple[str | None, str | None]]):
    answering = {class_name for class_name, _, _ in page_lib.EVENTS.values()}
    controls: list[str] = []
    snippet_buttons = 0

    def walk(node):
        nonlocal snippet_buttons
        if id(node) in omitted_ids or getattr(node, "hidden", False):
            return
        tag = str(node.tag).lower()
        cls = str(getattr(node, "className", "") or "")
        attrs = getattr(node, "attributes", {}) or {}
        if "es-snippet-btn" in cls:
            snippet_buttons += 1
            return
        if tag in _CONTROL_TAGS or attrs.get("contenteditable") == "true" or answering & set(cls.split()):
            name = str(attrs.get("data-name") or "").strip()
            if tag == "button" and name.casefold() in theme_buttons:
                pass
            else:
                label = name or (str(getattr(node, "textContent", "") or "").strip()[:32]) or tag
                controls.append(label)
        for child in getattr(node, "children", ()) or ():
            walk(child)

    for child in getattr(root_node, "children", ()) or ():
        walk(child)
    return tuple(controls), snippet_buttons


def _theme_head_script() -> str:
    return (
        "<script>"
        "(function(){"
        'var k="es:theme",r=document.documentElement;'
        "try{var s=localStorage.getItem(k);if(s==='light'||s==='dark')r.setAttribute('data-theme',s);}catch(e){}"
        "})();"
        "</script>"
    )


def _theme_body_script() -> str:
    return (
        "<script>"
        "(function(){"
        'var k="es:theme",r=document.documentElement;'
        "function sync(){"
        "var dark=r.getAttribute('data-theme')==='dark';"
        "document.querySelectorAll('[data-es-theme-toggle]').forEach(function(b){"
        "var l=b.getAttribute(dark?'data-theme-dark-label':'data-theme-light-label');"
        "if(l)b.textContent=l;"
        "});}"
        "sync();"
        "document.addEventListener('click',function(ev){"
        "if(window.__esHydrated)return;"
        "var b=ev.target&&ev.target.closest?ev.target.closest('[data-es-theme-toggle]'):void 0;"
        "if(!b)return;"
        "var nxt=r.getAttribute('data-theme')==='dark'?'light':'dark';"
        "r.setAttribute('data-theme',nxt);"
        "try{localStorage.setItem(k,nxt);}catch(e){}"
        "sync();"
        "});"
        "if(typeof MutationObserver==='function'){"
        "new MutationObserver(function(){"
        "var cur=r.getAttribute('data-theme');"
        "if(cur==='light'||cur==='dark'){try{localStorage.setItem(k,cur);}catch(e){}sync();}"
        "}).observe(r,{attributes:true,attributeFilter:['data-theme']});}"
        "})();"
        "</script>"
    )


def _hash_redirect_head_script(route_files: dict[str, str]) -> str:
    targets = {
        route: _href_for_route(path, "")
        for route, path in sorted(route_files.items())
        if route != "/"
    }
    if not targets:
        return ""
    table_js = json.dumps(targets, ensure_ascii=False, sort_keys=True).replace("<", "\\u003c")
    return (
        "<script>"
        "(function(){"
        f"var m={table_js},h=location.hash||'';"
        "if(h.indexOf('#/')!==0)return;"
        "var raw=h.slice(1),q=raw.indexOf('?'),f=raw.indexOf('#');"
        "var cut=q>=0&&f>=0?Math.min(q,f):(q>=0?q:f);"
        "var p=(cut>=0?raw.slice(0,cut):raw).replace(/\\/+$/,'')||'/';"
        "var rest=cut>=0?raw.slice(cut):'';"
        "if(m[p]){window.__esRedirecting=true;location.replace(m[p]+rest);}"
        "})();"
        "</script>"
    )


def _guarded_route_boot_script(root_prefix: str, route: str, *, guard_redirect: bool = False) -> str:
    script = _hybrid.route_boot_script(root_prefix, route)
    if not guard_redirect:
        return script
    return script.replace("<script>(function(){", "<script>(function(){if(window.__esRedirecting)return;", 1)


def _render_hybrid_page(
    *,
    title: str,
    description: str,
    theme: str,
    font_urls: list[str],
    css_href: str,
    inner_html: str,
    head_scripts: list[str],
    body_scripts: list[str],
) -> str:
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
    head_block = ("\n" + "\n".join(head_scripts)) if head_scripts else ""
    body_block = ("\n" + "\n".join(body_scripts)) if body_scripts else ""
    return (
        "<!doctype html>\n"
        f'<html lang="en"{theme_attr}>\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(title, quote=False)}</title>{desc_tag}{font_tags}\n"
        f'<link rel="stylesheet" href="{html.escape(css_href, quote=True)}">{head_block}\n'
        "</head>\n"
        "<body>\n"
        f'<main id="englishscript-page">{inner_html}</main>{body_block}\n'
        "</body>\n"
        "</html>\n"
    )


def build_hybrid_app_site(
    source: str,
    *,
    folder=None,
    name=None,
    pyodide_url: str = DEFAULT_PYODIDE_URL,
    runtime_zip: bytes | None = None,
    extra_files: dict[str, str] | None = None,
    allow_hosts=None,
    flat_html: bool = True,
    reserved_files=(),
    postprocess_html=None,
) -> HybridSiteBuild:
    """Prerender each route statically where provable and hydrate interactive routes lazily."""
    program = compile_source(source, folder=folder, name=name)
    if "system" in program.compiler.libraries:
        raise EnglishError(
            'The "system" library accesses local files and arguments and cannot be packaged into a browser app.',
            stage="compile",
            hint='Remove "Use the system library." or run this program with python -m englishscript.',
            teach="library",
        )
    routes = discover_routes(program, source)
    route_files = _route_file_map(routes, flat_html=flat_html, reserved_files=reserved_files)
    theme_buttons = _detect_theme_buttons(program)
    chapters = _collect_chapters(program, folder, source)
    if extra_files:
        for rel, text in sorted(extra_files.items()):
            clean_rel = str(rel).replace("\\", "/").lstrip("/")
            if ".." not in clean_rel.split("/"):
                chapters[clean_rel] = str(text).replace("\r\n", "\n")

    has_timed_or_web = bool(program.compiler.timed or program.compiler.uses_web())

    def _run_world(initial_route: str = "/"):
        saved_store = dict(page_lib.STORE)
        page_lib._HEADLESS_DEPTH += 1
        try:
            if has_timed_or_web:
                async def _probe():
                    w = await program.run_async(out=lambda *_: None, simulated=True)
                    if w.strands is not None:
                        w.strands.close()
                    return w
                world = asyncio.run(_probe())
            else:
                world = program.run(out=lambda *_: None)
            if initial_route != "/":
                page_lib.navigate(world, initial_route)
            return world
        finally:
            page_lib._HEADLESS_DEPTH -= 1
            page_lib.STORE.clear()
            page_lib.STORE.update(saved_store)

    saved_store = dict(page_lib.STORE)
    page_lib._HEADLESS_DEPTH += 1
    try:
        if has_timed_or_web:
            async def _probe_main():
                w = await program.run_async(out=lambda *_: None, simulated=True)
                if w.strands is not None:
                    w.strands.close()
                return w
            world = asyncio.run(_probe_main())
        else:
            world = program.run(out=lambda *_: None)

        state = page_lib._state(world)
        doc = state["backend"].document
        chosen_css = getattr(doc, "css", "") or web_style.BASE_CSS
        palettes = state.get("palettes") or {}
        has_dark_palette = any(bool(pal.get("dark")) for pal in palettes.values())
        font_urls = []
        for url in getattr(doc, "font_urls", ()):
            safe = web_style.validate_font_url(url)
            if safe and safe not in font_urls:
                font_urls.append(safe)
        default_description = getattr(doc, "description", "") or ""
        default_theme = getattr(doc, "theme", "") or "system"
        has_router = bool(state.get("routers"))

        files: dict[str, bytes] = {}
        reports: list[RouteReport] = []
        any_needs_runtime = False

        for route in routes:
            if has_router:
                page_lib.navigate(world, route)
                active_world = world
            else:
                active_world = world if route == "/" else _run_world(route)
            active_state = page_lib._state(active_world)
            active_doc = active_state["backend"].document
            omitted_ids = {
                id(binding.node)
                for binding in (active_state.get("bound") or {}).values()
                if "omitted" in binding.thing.marks
            }
            rel_html = route_files[route]
            root_prefix = "../" * rel_html.count("/")
            controls, snippet_count = _inspect_visible_controls(active_doc.root, omitted_ids, theme_buttons)
            if any(not keyboard.removed for keyboard in active_world.things.get("keyboard", ())):
                controls += ("the keyboard",)

            if not controls and snippet_count == 0 and not has_timed_or_web:
                mode = "static"
                reason = "no interactive controls or live snippets beyond links and theme toggle"
            elif not controls and snippet_count > 0 and not has_timed_or_web:
                mode = "lazy-live"
                noun = "button" if snippet_count == 1 else "buttons"
                reason = f"reading page with {snippet_count} embedded live snippet {noun}; Pyodide loads only on click"
            else:
                mode = "live"
                parts = []
                if controls:
                    shown = ", ".join(controls[:6]) + (f", and {len(controls) - 6} more" if len(controls) > 6 else "")
                    parts.append(f"visible interactive controls: {shown}")
                if snippet_count:
                    parts.append(f"{snippet_count} live snippet buttons")
                if has_timed_or_web:
                    parts.append("uses timed or web operations")
                reason = "; ".join(parts) or "could not be proved static"

            inner_html = "".join(
                _render_prerendered_node(
                    child,
                    omitted_ids,
                    route_files=route_files,
                    root_prefix=root_prefix,
                    theme_buttons=theme_buttons,
                    skip_hidden=True,
                )
                for child in active_doc.root.children
            )
            page_title = getattr(active_doc, "title", "") or "EnglishScript"
            page_desc = getattr(active_doc, "description", "") or default_description
            if route != "/" and page_desc == default_description:
                standfirst = _first_visible_paragraph_text(active_doc.root, omitted_ids)
                if standfirst:
                    page_desc = standfirst
            page_theme = getattr(active_doc, "theme", "") or default_theme

            head_scripts = []
            if route == "/" and len(routes) > 1:
                redirect_js = _hash_redirect_head_script(route_files)
                if redirect_js:
                    head_scripts.append(redirect_js)
            if has_dark_palette or theme_buttons:
                head_scripts.append(_theme_head_script())

            body_scripts = []
            if has_dark_palette or theme_buttons:
                body_scripts.append(_theme_body_script())
            if mode == "live":
                any_needs_runtime = True
                body_scripts.append(_guarded_route_boot_script(root_prefix, route, guard_redirect=(route == "/")))
            elif mode == "lazy-live":
                any_needs_runtime = True
                body_scripts.append(_hybrid.lazy_snippet_script(root_prefix, route))

            rendered_html = _render_hybrid_page(
                title=page_title,
                description=page_desc,
                theme=page_theme,
                font_urls=font_urls,
                css_href=root_prefix + "style.css",
                inner_html=inner_html,
                head_scripts=head_scripts,
                body_scripts=body_scripts,
            )
            if postprocess_html is not None:
                rendered_html = postprocess_html(rendered_html, rel_html)

            files[rel_html] = rendered_html.encode("utf-8")
            reports.append(RouteReport(
                route=route,
                file_path=rel_html,
                mode=mode,
                reason=reason,
                title=page_title,
                description=page_desc,
                controls=controls,
                snippet_buttons=snippet_count,
            ))
    finally:
        page_lib._HEADLESS_DEPTH -= 1
        page_lib.STORE.clear()
        page_lib.STORE.update(saved_store)

    files["style.css"] = (chosen_css or web_style.BASE_CSS).encode("utf-8")
    if any_needs_runtime:
        zip_bytes = runtime_zip if runtime_zip is not None else build_runtime_zip()
        payload = {
            "main": source.replace("\r\n", "\n"),
            "name": _hybrid.safe_payload_name(name or "app.english"),
            "chapters": _hybrid.safe_chapter_paths(chapters),
            "timed": bool(program.compiler.timed or program.compiler.asks or program.compiler.uses_web()),
            "allow_hosts": list(allow_hosts) if allow_hosts is not None else None,
        }
        hydrator = _hybrid.hydrator_js(pyodide_url).replace(
            "replayClicks();\n",
            "window.__esHydrated = true;\n      replayClicks();\n",
            1,
        )
        files["es-runtime.zip"] = zip_bytes
        files["es-app.json"] = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        files["es-hydrate.js"] = hydrator.encode("utf-8")

    return HybridSiteBuild(files=files, reports=tuple(reports))
