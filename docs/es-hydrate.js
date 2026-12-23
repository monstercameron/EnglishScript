const PYODIDE_BASE = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/";
let booting;
let capturedClicks = window.__esPendingClicks || (window.__esPendingClicks = []);
let captureInstalled = false;
let replayingClicks = false;
function showFailure(error) {
  if (document.getElementById('es-hydration-error')) return;
  const box = document.createElement('p');
  box.id = 'es-hydration-error'; box.setAttribute('role', 'alert');
  box.textContent = 'This page could not start its live features. ' + (error && error.message ? error.message : 'Please reload the page.');
  box.style.cssText = 'margin:1rem;padding:1rem;border:1px solid #b91c1c;color:#7f1d1d;background:#fff;';
  const main = document.getElementById('englishscript-page');
  if (main) main.appendChild(box); else document.body.appendChild(box);
}
function captureClick(event) {
  if (replayingClicks || capturedClicks.length >= 50) return;
  const button = event.target && event.target.closest ? event.target.closest('[data-kind="button"]') : void 0;
  if (!button) return;
  const name = button.getAttribute('data-name') || '';
  const owner = button.closest('main') || document;
  const matches = Array.from(owner.querySelectorAll('[data-kind="button"]')).filter(item => (item.getAttribute('data-name') || '') === name);
  capturedClicks.push({ name, index: Math.max(0, matches.indexOf(button)) });
}
function replayClicks() {
  const main = document.getElementById('englishscript-page');
  const pending = capturedClicks.splice(0);
  if (!main) return;
  replayingClicks = true;
  for (const item of pending) {
    const matches = Array.from(main.querySelectorAll('[data-kind="button"]')).filter(button => (button.getAttribute('data-name') || '') === item.name);
    if (matches[item.index]) matches[item.index].click();
  }
  replayingClicks = false;
  if (window.__esClickCapture) { document.removeEventListener('click', window.__esClickCapture, true); window.__esClickCapture = void 0; }
  else if (captureInstalled) document.removeEventListener('click', captureClick, true);
  captureInstalled = false; window.__esClickCaptureInstalled = false;
}
function discardClicks() {
  capturedClicks.splice(0);
  if (window.__esClickCapture) { document.removeEventListener('click', window.__esClickCapture, true); window.__esClickCapture = void 0; }
  else if (captureInstalled) document.removeEventListener('click', captureClick, true);
  captureInstalled = false; window.__esClickCaptureInstalled = false;
  const preview = document.getElementById('es-hydration-preview'); if (preview) preview.remove();
}
async function fetchSiteAssets(rootPrefix) {
  const page = new URL(location.href);
  if (!page.pathname.endsWith('/')) page.pathname += '/';
  const roots = [];
  try { const preferred = new URL(rootPrefix || './', page); if (preferred.origin === location.origin) roots.push(preferred); } catch (_) {}
  const fallback = new URL('.', import.meta.url);
  if (fallback.origin === location.origin && !roots.some(root => root.href === fallback.href)) roots.push(fallback);
  let lastError;
  for (const root of roots) {
    try {
      const rootPrefix = root.href;
      const [zipRes, appRes] = await Promise.all([fetch(rootPrefix + 'es-runtime.zip'), fetch(rootPrefix + 'es-app.json')]);
      if (zipRes.ok && appRes.ok) return { zipRes, appRes };
      lastError = new Error('The live page files could not be loaded.');
    } catch (error) { lastError = error; }
  }
  throw lastError || new Error('The live page files could not be loaded.');
}
export async function hydrate(rootPrefix = './', routePath = '/') {
  if (!captureInstalled) { if (!window.__esClickCaptureInstalled) { document.addEventListener('click', captureClick, true); window.__esClickCaptureInstalled = true; } captureInstalled = true; }
  if (booting) return booting;
  booting = (async () => {
    if (routePath && routePath !== '/' && location.hash !== '#' + routePath) {
      history.replaceState(void 0, '', '#' + routePath);
    }
    const [mod, siteAssets] = await Promise.all([
      import(PYODIDE_BASE + 'pyodide.mjs'),
      fetchSiteAssets(rootPrefix),
    ]);
    const { zipRes, appRes } = siteAssets;
    const pyodide = await mod.loadPyodide({ indexURL: PYODIDE_BASE });
    pyodide.unpackArchive(new Uint8Array(await zipRes.arrayBuffer()), 'zip', { extractDir: '/site' });
    const payload = await appRes.json();
    const mainName = String(payload.name || 'app.english').replace(/\\/g, '/').split('/').pop();
    if (!mainName || mainName === '.' || mainName === '..' || mainName.indexOf(String.fromCharCode(0)) >= 0) throw new Error('The app file name is not safe for this page.');
    pyodide.FS.mkdirTree('/work');
    for (const [rel, text] of Object.entries(payload.chapters || {})) {
      const path = String(rel).replace(/\\/g, '/');
      const parts = path.split('/');
      if (!path || path.startsWith('/') || /^[A-Za-z]:/.test(path) || parts.some(part => !part || part === '.' || part === '..' || part.indexOf(String.fromCharCode(0)) >= 0)) throw new Error('A chapter path leaves the app folder.');
      const full = '/work/' + parts.join('/');
      const dir = full.slice(0, full.lastIndexOf('/'));
      pyodide.FS.mkdirTree(dir);
      pyodide.FS.writeFile(full, text);
    }
    pyodide.FS.writeFile('/work/' + mainName, payload.main);
    pyodide.globals.set('_es_main_name', mainName);
    pyodide.globals.set('_es_timed', !!payload.timed);
    pyodide.globals.set('_es_allow_hosts', payload.allow_hosts || null);
    const page = document.getElementById('englishscript-page');
    const preview = page && page.cloneNode(true);
    const savedHTML = page && page.innerHTML;
    const wasHidden = page && page.hidden;
    if (preview) {
      preview.id = 'es-hydration-preview';
      preview.setAttribute('aria-hidden', 'true');
      for (const item of preview.querySelectorAll('a[href],area[href],button,input,select,textarea,iframe,object,embed,[tabindex],[contenteditable="true"],audio[controls],video[controls],summary')) item.setAttribute('tabindex', '-1');
      page.hidden = true;
      page.after(preview);
    }
    try {
      await pyodide.runPythonAsync(`
import os, sys
sys.path.insert(0, '/site')
os.chdir('/work')
from englishscript import compile_file
from englishscript.libraries import web as _es_web
_es_web_h = _es_web.make_browser_handler(_es_allow_hosts)
_es_prog = compile_file('/work/' + _es_main_name)
if _es_timed or _es_prog.compiler.timed or _es_prog.compiler.uses_web():
    await _es_prog.run_async(out=lambda *_: None, web=_es_web_h)
else:
    _es_prog.run(out=lambda *_: None, web=_es_web_h)
`);
      if (preview) preview.remove();
      if (page) page.hidden = wasHidden;
      const errorBox = document.getElementById('es-hydration-error'); if (errorBox) errorBox.remove();
      window.__esHydrated = true;
      replayClicks();
    } catch (error) {
      if (page) { page.innerHTML = savedHTML; page.hidden = wasHidden; }
      if (preview) preview.remove();
      throw error;
    }
  })();
  try { return await booting; }
  catch (error) { booting = void 0; discardClicks(); showFailure(error); throw error; }
}
