from __future__ import annotations

import json
import re


def safe_payload_name(value: str | None) -> str:
    text = str(value or "app.english").replace("\\", "/")
    name = text.rsplit("/", 1)[-1]
    if not name or name in (".", "..") or "\x00" in name:
        raise ValueError("The browser app needs a safe EnglishScript file name.")
    return name


def safe_chapter_paths(chapters: dict[str, str]) -> dict[str, str]:
    result = {}
    for raw_path, content in chapters.items():
        path = str(raw_path).replace("\\", "/")
        parts = path.split("/")
        if (
            not path
            or path.startswith("/")
            or re.match(r"^[A-Za-z]:", path)
            or any(part in ("", ".", "..") or "\x00" in part for part in parts)
        ):
            raise ValueError(f'The browser chapter path "{raw_path}" must stay inside the app folder.')
        clean_path = "/".join(parts)
        if clean_path in result:
            raise ValueError(f'The browser chapter path "{raw_path}" duplicates another chapter path.')
        result[clean_path] = content
    return result


def _js_json(value) -> str:
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def route_boot_script(root_prefix: str, route: str) -> str:
    prefix = _js_json(root_prefix or "./")
    route_json = _js_json(route)
    module_path = _js_json((root_prefix or "./") + "es-hydrate.js")
    return (
        "<script>(function(){"
        "function capture(event){if(!window.__esPendingClicks)window.__esPendingClicks=[];if(window.__esPendingClicks.length>=50)return;"
        "var button=event.target&&event.target.closest?event.target.closest('[data-kind=\"button\"]'):void 0;if(!button)return;"
        "var name=button.getAttribute('data-name')||'',owner=button.closest('main')||document;"
        "var matches=Array.from(owner.querySelectorAll('[data-kind=\"button\"]')).filter(function(item){return (item.getAttribute('data-name')||'')===name;});"
        "window.__esPendingClicks.push({name:name,index:Math.max(0,matches.indexOf(button))});}"
        "if(!window.__esClickCaptureInstalled){document.addEventListener('click',capture,true);window.__esClickCaptureInstalled=true;window.__esClickCapture=capture;}"
        "function show(error){if(window.__esPendingClicks)window.__esPendingClicks.length=0;if(window.__esClickCapture){document.removeEventListener('click',window.__esClickCapture,true);window.__esClickCapture=void 0;}window.__esClickCaptureInstalled=false;if(document.getElementById('es-hydration-preview'))document.getElementById('es-hydration-preview').remove();if(document.getElementById('es-hydration-error'))return;var box=document.createElement('p');box.id='es-hydration-error';box.setAttribute('role','alert');"
        "box.textContent='This page could not start its live features. '+(error&&error.message?error.message:'Please reload the page.');"
        "box.style.cssText='margin:1rem;padding:1rem;border:1px solid #b91c1c;color:#7f1d1d;background:#fff;';"
        "var main=document.getElementById('englishscript-page');if(main)main.appendChild(box);else document.body.appendChild(box);}"
        f"import({module_path}).then(function(m){{return m.hydrate({prefix}, {route_json});}}).catch(show);"
        "})();"
        "</script>"
    )


def lazy_snippet_script(root_prefix: str, route: str) -> str:
    prefix = _js_json(root_prefix or "./")
    route_json = _js_json(route)
    module_path = _js_json((root_prefix or "./") + "es-hydrate.js")
    return (
        "<script>"
        "(function(){"
        "var pending;"
        "var capture=function(ev){if(!window.__esPendingClicks)window.__esPendingClicks=[];if(window.__esPendingClicks.length>=50)return;var b=ev.target&&ev.target.closest?ev.target.closest('[data-kind=\"button\"]'):void 0;if(!b)return;var n=b.getAttribute('data-name')||'';var owner=b.closest('main')||document;var matches=Array.from(owner.querySelectorAll('[data-kind=\"button\"]')).filter(function(x){return (x.getAttribute('data-name')||'')===n;});window.__esPendingClicks.push({name:n,index:Math.max(0,matches.indexOf(b))});};"
        "if(!window.__esClickCaptureInstalled){document.addEventListener('click',capture,true);window.__esClickCaptureInstalled=true;}"
        "document.addEventListener('click',function(ev){"
        "var button=ev.target&&ev.target.closest?ev.target.closest('.es-snippet-btn'):void 0;"
        "if(!button)return;"
        "if(!pending){"
        f"var clickedIndex=Array.from(document.querySelectorAll('.es-snippet-btn')).indexOf(button);"
        f"pending=import({module_path}).then(function(m){{document.removeEventListener('click',capture,true);window.__esClickCaptureInstalled=false;return m.hydrate({prefix},{route_json});}}).then(function(){{var buttons=Array.from(document.querySelectorAll('.es-snippet-btn')).filter(function(x){{return !x.closest('[aria-hidden=\"true\"]');}});if(buttons[clickedIndex])buttons[clickedIndex].click();}}).catch(function(error){{pending=void 0;document.removeEventListener('click',capture,true);window.__esClickCaptureInstalled=false;if(window.__esPendingClicks)window.__esPendingClicks.length=0;if(document.getElementById('es-hydration-preview'))document.getElementById('es-hydration-preview').remove();if(!document.getElementById('es-hydration-error')){{var box=document.createElement('p');box.id='es-hydration-error';box.setAttribute('role','alert');box.textContent='This example could not start its live features. '+(error&&error.message?error.message:'Please reload the page.');box.style.cssText='margin:1rem;padding:1rem;border:1px solid #b91c1c;color:#7f1d1d;background:#fff;';document.body.appendChild(box);}}}});"
        "}"
        "});"
        "})();"
        "</script>"
    )


def hydrator_js(pyodide_url: str) -> str:
    pyodide_base = pyodide_url if pyodide_url.endswith("/") else pyodide_url + "/"
    pyodide_lit = _js_json(pyodide_base)
    return (
        f"const PYODIDE_BASE = {pyodide_lit};\n"
        "let booting;\n"
        "let capturedClicks = window.__esPendingClicks || (window.__esPendingClicks = []);\n"
        "let captureInstalled = false;\n"
        "let replayingClicks = false;\n"
        "function showFailure(error) {\n"
        "  if (document.getElementById('es-hydration-error')) return;\n"
        "  const box = document.createElement('p');\n"
        "  box.id = 'es-hydration-error'; box.setAttribute('role', 'alert');\n"
        "  box.textContent = 'This page could not start its live features. ' + (error && error.message ? error.message : 'Please reload the page.');\n"
        "  box.style.cssText = 'margin:1rem;padding:1rem;border:1px solid #b91c1c;color:#7f1d1d;background:#fff;';\n"
        "  const main = document.getElementById('englishscript-page');\n"
        "  if (main) main.appendChild(box); else document.body.appendChild(box);\n"
        "}\n"
        "function captureClick(event) {\n"
        "  if (replayingClicks || capturedClicks.length >= 50) return;\n"
        "  const button = event.target && event.target.closest ? event.target.closest('[data-kind=\"button\"]') : void 0;\n"
        "  if (!button) return;\n"
        "  const name = button.getAttribute('data-name') || '';\n"
        "  const owner = button.closest('main') || document;\n"
        "  const matches = Array.from(owner.querySelectorAll('[data-kind=\"button\"]')).filter(item => (item.getAttribute('data-name') || '') === name);\n"
        "  capturedClicks.push({ name, index: Math.max(0, matches.indexOf(button)) });\n"
        "}\n"
        "function replayClicks() {\n"
        "  const main = document.getElementById('englishscript-page');\n"
        "  const pending = capturedClicks.splice(0);\n"
        "  if (!main) return;\n"
        "  replayingClicks = true;\n"
        "  for (const item of pending) {\n"
        "    const matches = Array.from(main.querySelectorAll('[data-kind=\"button\"]')).filter(button => (button.getAttribute('data-name') || '') === item.name);\n"
        "    if (matches[item.index]) matches[item.index].click();\n"
        "  }\n"
        "  replayingClicks = false;\n"
        "  if (window.__esClickCapture) { document.removeEventListener('click', window.__esClickCapture, true); window.__esClickCapture = void 0; }\n"
        "  else if (captureInstalled) document.removeEventListener('click', captureClick, true);\n"
        "  captureInstalled = false; window.__esClickCaptureInstalled = false;\n"
        "}\n"
        "function discardClicks() {\n"
        "  capturedClicks.splice(0);\n"
        "  if (window.__esClickCapture) { document.removeEventListener('click', window.__esClickCapture, true); window.__esClickCapture = void 0; }\n"
        "  else if (captureInstalled) document.removeEventListener('click', captureClick, true);\n"
        "  captureInstalled = false; window.__esClickCaptureInstalled = false;\n"
        "  const preview = document.getElementById('es-hydration-preview'); if (preview) preview.remove();\n"
        "}\n"
        "async function fetchSiteAssets(rootPrefix) {\n"
        "  const page = new URL(location.href);\n"
        "  if (!page.pathname.endsWith('/')) page.pathname += '/';\n"
        "  const roots = [];\n"
        "  try { const preferred = new URL(rootPrefix || './', page); if (preferred.origin === location.origin) roots.push(preferred); } catch (_) {}\n"
        "  const fallback = new URL('.', import.meta.url);\n"
        "  if (fallback.origin === location.origin && !roots.some(root => root.href === fallback.href)) roots.push(fallback);\n"
        "  let lastError;\n"
        "  for (const root of roots) {\n"
        "    try {\n"
        "      const rootPrefix = root.href;\n"
        "      const [zipRes, appRes] = await Promise.all([fetch(rootPrefix + 'es-runtime.zip'), fetch(rootPrefix + 'es-app.json')]);\n"
        "      if (zipRes.ok && appRes.ok) return { zipRes, appRes };\n"
        "      lastError = new Error('The live page files could not be loaded.');\n"
        "    } catch (error) { lastError = error; }\n"
        "  }\n"
        "  throw lastError || new Error('The live page files could not be loaded.');\n"
        "}\n"
        "export async function hydrate(rootPrefix = './', routePath = '/') {\n"
        "  if (!captureInstalled) { if (!window.__esClickCaptureInstalled) { document.addEventListener('click', captureClick, true); window.__esClickCaptureInstalled = true; } captureInstalled = true; }\n"
        "  if (booting) return booting;\n"
        "  booting = (async () => {\n"
        "    if (routePath && routePath !== '/' && location.hash !== '#' + routePath) {\n"
        "      history.replaceState(void 0, '', '#' + routePath);\n"
        "    }\n"
        "    const [mod, siteAssets] = await Promise.all([\n"
        "      import(PYODIDE_BASE + 'pyodide.mjs'),\n"
        "      fetchSiteAssets(rootPrefix),\n"
        "    ]);\n"
        "    const { zipRes, appRes } = siteAssets;\n"
        "    const pyodide = await mod.loadPyodide({ indexURL: PYODIDE_BASE });\n"
        "    pyodide.unpackArchive(new Uint8Array(await zipRes.arrayBuffer()), 'zip', { extractDir: '/site' });\n"
        "    const payload = await appRes.json();\n"
        "    const mainName = String(payload.name || 'app.english').replace(/\\\\/g, '/').split('/').pop();\n"
        "    if (!mainName || mainName === '.' || mainName === '..' || mainName.indexOf(String.fromCharCode(0)) >= 0) throw new Error('The app file name is not safe for this page.');\n"
        "    pyodide.FS.mkdirTree('/work');\n"
        "    for (const [rel, text] of Object.entries(payload.chapters || {})) {\n"
        "      const path = String(rel).replace(/\\\\/g, '/');\n"
        "      const parts = path.split('/');\n"
        "      if (!path || path.startsWith('/') || /^[A-Za-z]:/.test(path) || parts.some(part => !part || part === '.' || part === '..' || part.indexOf(String.fromCharCode(0)) >= 0)) throw new Error('A chapter path leaves the app folder.');\n"
        "      const full = '/work/' + parts.join('/');\n"
        "      const dir = full.slice(0, full.lastIndexOf('/'));\n"
        "      pyodide.FS.mkdirTree(dir);\n"
        "      pyodide.FS.writeFile(full, text);\n"
        "    }\n"
        "    pyodide.FS.writeFile('/work/' + mainName, payload.main);\n"
        "    pyodide.globals.set('_es_main_name', mainName);\n"
        "    pyodide.globals.set('_es_timed', !!payload.timed);\n"
        "    pyodide.globals.set('_es_allow_hosts', payload.allow_hosts || null);\n"
        "    const page = document.getElementById('englishscript-page');\n"
        "    const preview = page && page.cloneNode(true);\n"
        "    const savedHTML = page && page.innerHTML;\n"
        "    const wasHidden = page && page.hidden;\n"
        "    if (preview) {\n"
        "      preview.id = 'es-hydration-preview';\n"
        "      preview.setAttribute('aria-hidden', 'true');\n"
        "      for (const item of preview.querySelectorAll('a[href],area[href],button,input,select,textarea,iframe,object,embed,[tabindex],[contenteditable=\"true\"],audio[controls],video[controls],summary')) item.setAttribute('tabindex', '-1');\n"
        "      page.hidden = true;\n"
        "      page.after(preview);\n"
        "    }\n"
        "    try {\n"
        "      await pyodide.runPythonAsync(`\n"
        "import os, sys\n"
        "sys.path.insert(0, '/site')\n"
        "os.chdir('/work')\n"
        "from englishscript import compile_file\n"
        "from englishscript.libraries import web as _es_web\n"
        "_es_web_h = _es_web.make_browser_handler(_es_allow_hosts)\n"
        "_es_prog = compile_file('/work/' + _es_main_name)\n"
        "if _es_timed or _es_prog.compiler.timed or _es_prog.compiler.uses_web():\n"
        "    await _es_prog.run_async(out=lambda *_: None, web=_es_web_h)\n"
        "else:\n"
        "    _es_prog.run(out=lambda *_: None, web=_es_web_h)\n"
        "`);\n"
        "      if (preview) preview.remove();\n"
        "      if (page) page.hidden = wasHidden;\n"
        "      const errorBox = document.getElementById('es-hydration-error'); if (errorBox) errorBox.remove();\n"
        "      replayClicks();\n"
        "    } catch (error) {\n"
        "      if (page) { page.innerHTML = savedHTML; page.hidden = wasHidden; }\n"
        "      if (preview) preview.remove();\n"
        "      throw error;\n"
        "    }\n"
        "  })();\n"
        "  try { return await booting; }\n"
        "  catch (error) { booting = void 0; discardClicks(); showFailure(error); throw error; }\n"
        "}\n"
    )
