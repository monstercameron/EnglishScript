const PYODIDE = 'https://cdn.jsdelivr.net/pyodide/v0.26.4/full/';
let python, act, replay, answer, play, readerEvent, talkOpen, talkAsk, talkReply, talkPage, talkClose, content, saved = [], started = false, accepting = false, choosing = false;
function report(error) { self.postMessage({ type: 'error', message: String(error && error.message || error) }); }
self.redPage = patches => self.postMessage({ type: 'page', patches });
self.redState = state => self.postMessage({ type: 'state', state: JSON.parse(state) });
self.redSound = commands => self.postMessage({ type: 'sound', commands: JSON.parse(commands) });
self.redReader = patches => self.postMessage({ type: 'page', channel: 'reader', patches });
self.redError = message => report(message);
self.redReady = () => { accepting = true; };
function fingerprint(paths, texts) {
  let low = 0x811c9dc5, high = 0x01000193;
  for (let i = 0; i < paths.length; i++) {
    const text = `${paths[i]}\u0000${texts[i]}\u0000`;
    for (let j = 0; j < text.length; j++) {
      low = Math.imul(low ^ text.charCodeAt(j), 0x01000193);
      high = Math.imul(high ^ text.charCodeAt(j), 0x5bd1e995);
    }
  }
  return (low >>> 0).toString(16).padStart(8, '0') + (high >>> 0).toString(16).padStart(8, '0');
}
async function start({ history = [], content: savedContent, offersChoice = false, memory = '{}' }) {
  if (started) return;
  started = true;
  try {
    importScripts(new URL("../play/worker-start.js" + new URL(self.location.href).search, self.location.href).href);
  } catch (_) {
    throw new Error("Could not load startup helper worker-start.js. Check your connection and site files, then reload.");
  }
  python = await self.workerStart.python(PYODIDE);
  const paths = await self.workerStart.download("chapters.json", "chapter manifest", "json");
  if (!Array.isArray(paths) || !paths.includes('main.english') || paths.some(path => typeof path !== 'string' || !/^[a-zA-Z0-9_./-]+\.english$/.test(path) || path.includes('..'))) throw new Error('The chapter manifest chapters.json is invalid. Check the site files, then reload.');
  const resources = await self.workerStart.download("resources.json", "project files", "json");
  if (!Array.isArray(resources) || resources.some(path => typeof path !== "string" || !/^[\w.-]+(?:\/[\w.-]+)*$/.test(path) || path.split("/").some(part => part === "." || part === ".."))) throw new Error("Invalid project file list.");
  const sources = Array.from(new Set([...paths, ...resources]));
  const [archive, bridge, panel, ...files] = await Promise.all([
    self.workerStart.download("../play/englishscript.zip", "compiler archive", "arrayBuffer"),
    self.workerStart.download("bridge.py", "bridge", "text"),
    self.workerStart.download("panel.english", "chapter", "text"),
    ...sources.map(path => self.workerStart.download(path, "project file", "text"))
  ]);
  const readerFiles = Promise.all(["reader.english", "companion_model.english"].map(path => self.workerStart.download(path, "chapter", "text")));
  readerFiles.catch(() => {});
  content = fingerprint([...sources, "panel.english"], [...files, panel]);
  python.FS.mkdirTree('/site');
  python.FS.mkdirTree('/work');
  self.workerStart.unpack(python, archive);
  python.FS.writeFile('/work/panel.english', panel);
  for (let i = 0; i < sources.length; i++) {
    const target = '/work/' + sources[i];
    const slash = target.lastIndexOf('/');
    python.FS.mkdirTree(target.slice(0, slash));
    python.FS.writeFile(target, files[i]);
  }
  try { python.runPython(bridge); } catch (error) { throw new Error('Could not initialize bridge.py. Check the site files, then reload. ' + String(error && error.message || error)); }
  act = python.globals.get('act');
  replay = python.globals.get('replay');
  answer = python.globals.get('answer');
  play = python.globals.get('play');
  talkOpen = python.globals.get('talk_open');
  talkAsk = python.globals.get('talk_ask');
  talkReply = python.globals.get('talk_reply');
  talkPage = python.globals.get('talk_page');
  talkClose = python.globals.get('talk_close');
  saved = history;
  choosing = offersChoice && history.length > 0 && savedContent !== content;
  const stage = choosing ? 'choosing' : history.length ? 'restoring' : 'connecting';
  const version = !choosing ? 'same' : savedContent === undefined ? 'older' : 'changed';
  const run = python.globals.get('start');
  try { await run(stage, version); } catch (error) { throw new Error('Could not compile or start the adventure chapters. Check the diagnostic below and reload after fixing the problem. ' + String(error && error.message || error)); } finally { run.destroy(); }
  if (!accepting) return;
  if (choosing) self.postMessage({ type: 'changed', content });
  else restore(history);
  await openReader(paths, readerFiles, memory);
}
async function openReader(paths, files, memory) {
  try {
    const [reader, model] = await files;
    python.FS.writeFile('/work/reader.english', reader);
    python.FS.writeFile('/work/companion_model.english', model);
    python.FS.writeFile('/work/chapters.json', JSON.stringify(paths));
    await python.globals.get('open_reader')('/work', String(memory));
    readerEvent = python.globals.get('answer_reader');
  } catch (error) {
    self.postMessage({ type: 'reader-failed', message: String(error && error.message || error) });
  }
}
function choose(event) {
  const stage = answer(event);
  if (!stage || !choosing) return;
  choosing = false;
  const fresh = stage !== 'restoring';
  self.postMessage({ type: 'chosen', fresh });
  restore(fresh ? [] : saved);
}
function restore(history) {
  try {
    if (history.length) replay(JSON.stringify(history));
  } catch (error) {
    self.postMessage({ type: 'restore-failed', message: String(error && error.message || error) });
    return;
  }
  self.postMessage({ type: 'ready', content });
}
self.onmessage = ({ data: message }) => {
  if (message.type === 'start') start(message).catch(report);
  else if (message.type === 'page' && message.channel === 'reader') {
    if (readerEvent) try { readerEvent(String(message.event)); } catch (error) { self.postMessage({ type: 'reader-failed', message: String(error && error.message || error) }); }
  }
  else if (message.type === 'page' && accepting) {
    try { choose(String(message.event)); } catch (error) { report(error); }
  }
  else if (message.type === 'playing' && accepting) {
    try { play(Boolean(message.saving), Boolean(message.watching)); } catch (error) { report(error); }
  }
  else if (accepting && ['talk-open','talk-ask','talk-reply','talk-page','talk-close'].includes(message.type)) {
    const operation = message.type.slice(5);
    try {
      const session = Number(message.session), request = Number(message.request);
      if (operation === 'open') talkOpen();
      else if (operation === 'ask') {
        const result = talkAsk(session, request, String(message.question || '').slice(0, 200));
        if (result) self.postMessage({ type: 'talk-asked', session, request, ...JSON.parse(result) });
      } else if (operation === 'reply') talkReply(session, request, String(message.response || ''));
      else if (operation === 'page') talkPage(session);
      else talkClose(session);
    } catch (error) { report(error); }
    self.postMessage({ type: 'talk-ack', operation });
  }
  else if (message.type === 'action' && accepting && ['up','down','left','right','a','b','start','select','tick'].includes(message.action)) {
    try { act(message.action); self.postMessage({ type: 'ack', action: message.action }); } catch (error) { report(error); }
  }
};
