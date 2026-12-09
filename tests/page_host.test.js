const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { connect, safe } = require(path.join(__dirname, '..', 'docs', 'play', 'page-host.js'));

function matches(element, selector) {
  return selector.split(',').map(part => part.trim()).some(part => {
    if (part === '*') return true;
    if (part.startsWith('.')) return element.className.split(' ').includes(part.slice(1));
    if (part.startsWith('[')) return element.hasAttribute(part.slice(1, -1));
    return element.tagName === part;
  });
}

class Element {
  constructor(document, tagName) {
    Object.assign(this, { ownerDocument: document, tagName, attributes: new Map(), children: [], parentNode: null, listeners: {} });
    Object.assign(this, { className: '', value: '', checked: false, selected: false, hidden: false, disabled: false, width: 300, height: 150, text: '' });
  }
  get textContent() { return this.text + this.children.map(child => child.textContent).join(''); }
  set textContent(value) { this.children.forEach(child => { child.parentNode = null; }); this.children = []; this.text = String(value); }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  getAttribute(name) { return this.attributes.has(name) ? this.attributes.get(name) : null; }
  hasAttribute(name) { return this.attributes.has(name); }
  removeAttribute(name) { this.attributes.delete(name); }
  remove() { if (this.parentNode) this.parentNode.children.splice(this.parentNode.children.indexOf(this), 1); this.parentNode = null; }
  insertBefore(child, before) {
    child.remove();
    child.parentNode = this;
    this.children.splice(before ? this.children.indexOf(before) : this.children.length, 0, child);
  }
  appendChild(child) { this.insertBefore(child, null); }
  replaceChildren(...children) { this.textContent = ''; children.forEach(child => this.appendChild(child)); }
  closest(selector) { for (let at = this; at; at = at.parentNode) if (matches(at, selector)) return at; return null; }
  querySelectorAll(selector) { return this.children.flatMap(child => [...(matches(child, selector) ? [child] : []), ...child.querySelectorAll(selector)]); }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  contains(other) { for (let at = other; at; at = at.parentNode) if (at === this) return true; return false; }
  get isConnected() { return this.ownerDocument.body.contains(this); }
  get nextElementSibling() { return this.parentNode ? this.parentNode.children[this.parentNode.children.indexOf(this) + 1] || null : null; }
  get previousElementSibling() { return this.parentNode ? this.parentNode.children[this.parentNode.children.indexOf(this) - 1] || null : null; }
  focus() { this.ownerDocument.activeElement = this; }
  blur() { this.dispatch('blur'); }
  addEventListener(name, listener, options = {}) {
    (this.listeners[name] = this.listeners[name] || []).push(listener);
    if (options.signal) options.signal.addEventListener('abort', () => { this.listeners[name] = this.listeners[name].filter(each => each !== listener); });
  }
  dispatch(name, details = {}) {
    const event = { type: name, target: this, prevented: false, preventDefault() { this.prevented = true; }, ...details };
    for (let at = this; at; at = at.parentNode) (at.listeners[name] || []).forEach(listener => listener(event));
    return event;
  }
  getContext() {
    const canvas = this;
    return {
      createImageData: (width, height) => ({ width, height, data: new Uint8ClampedArray(width * height * 4) }),
      putImageData(image) { canvas.drawn = image; },
    };
  }
}

function page({ still = true, storage } = {}) {
  const timers = [];
  const document = { activeElement: null };
  document.defaultView = { matchMedia: () => ({ matches: still }), setTimeout: (callback, delay) => timers.push({ callback, delay }) };
  document.createElement = tag => new Element(document, tag);
  document.body = document.createElement('body');
  const container = document.createElement('main');
  document.body.appendChild(container);
  const posted = [];
  const worker = {
    listeners: [],
    postMessage: message => posted.push(message),
    addEventListener(name, listener) { this.listeners.push(listener); },
    removeEventListener(name, listener) { this.listeners = this.listeners.filter(each => each !== listener); },
    send(patches) { this.listeners.forEach(listener => listener({ data: { type: 'page', patches: JSON.stringify(patches) } })); },
  };
  const memory = new Map();
  const store = storage === undefined ? {
    get length() { return memory.size; },
    key: index => [...memory.keys()][index],
    getItem: key => memory.get(key) ?? null,
    setItem: (key, value) => memory.set(key, value),
  } : storage;
  return { document, container, worker, posted, memory, timers, store, events: () => posted.map(message => JSON.parse(message.event)) };
}

const counter = [
  ['make', 1, 'p'], ['set', 1, 'className', 'es-note'], ['attr', 1, 'data-name', 'Tally'],
  ['make', 2, 'button'], ['set', 2, 'className', 'es-button'], ['attr', 2, 'data-name', 'Clicker'],
  ['set', 1, 'textContent', '0'], ['set', 2, 'textContent', 'One more'],
  ['put', 0, 1, null], ['put', 0, 2, null],
];

test('patches build elements and a press is sent back', () => {
  const { container, worker, events, store } = page();
  connect(container, worker, { storage: store });
  worker.send(counter);
  const [tally, clicker] = container.children;
  assert.equal(tally.className, 'es-note');
  assert.equal(tally.textContent, '0');
  assert.equal(clicker.getAttribute('data-name'), 'Clicker');
  clicker.dispatch('click');
  assert.deepEqual(events(), [{ event: 'pressed', id: 2 }]);
  worker.send([['set', 1, 'textContent', '1'], ['put', 0, 2, 1]]);
  assert.deepEqual(container.children, [clicker, tally]);
  assert.equal(tally.textContent, '1');
});

test('fields, boxes, menus and card words report what a person did', () => {
  const { container, worker, events, store, document } = page();
  connect(container, worker, { storage: store });
  worker.send([
    ['make', 1, 'input'], ['set', 1, 'className', 'es-field'], ['put', 0, 1, null],
    ['make', 2, 'input'], ['set', 2, 'className', 'es-card-box'], ['put', 0, 2, null],
    ['make', 3, 'select'], ['set', 3, 'className', 'es-menu'], ['put', 0, 3, null],
    ['make', 4, 'span'], ['set', 4, 'className', 'es-card-words'], ['set', 4, 'textContent', 'Sweep'], ['put', 0, 4, null],
  ]);
  const [field, box, menu, words] = container.children;
  field.value = 'milk';
  field.dispatch('input');
  field.dispatch('keydown', { key: 'Enter' });
  box.checked = true;
  box.dispatch('change');
  menu.value = '7';
  menu.dispatch('change');
  words.textContent = 'Sweep the hall';
  assert.equal(words.dispatch('keydown', { key: 'Enter' }).prevented, true);
  words.textContent = 'oops';
  words.focus();
  words.dispatch('keydown', { key: 'Escape' });
  assert.equal(words.textContent, 'Sweep the hall');
  assert.deepEqual(events(), [
    { event: 'typed', id: 1, value: 'milk' }, { event: 'entered', id: 1, value: 'milk' },
    { event: 'ticked', id: 2, value: true }, { event: 'picked', id: 3, value: '7' },
    { event: 'reworded', id: 4, value: 'Sweep the hall' }, { event: 'reworded', id: 4, value: 'Sweep the hall' },
  ]);
  assert.equal(document.activeElement, words);
});

test('addresses, attributes and tags a program may not use are refused', () => {
  const { container, worker, store } = page();
  connect(container, worker, { storage: store });
  worker.send([
    ['make', 1, 'a'], ['attr', 1, 'href', 'javascript:alert(1)'], ['attr', 1, 'onclick', 'alert(1)'], ['put', 0, 1, null],
    ['make', 2, 'img'], ['attr', 2, 'src', 'data:image/svg+xml,<svg/>'], ['attr', 2, 'style', 'background: red'], ['put', 0, 2, null],
    ['make', 3, 'a'], ['attr', 3, 'href', 'https://example.com/'], ['set', 3, 'innerHTML', '<b>no</b>'], ['put', 0, 3, null],
  ]);
  const [bad, picture, good] = container.children;
  assert.equal(bad.getAttribute('href'), '');
  assert.equal(bad.hasAttribute('onclick'), false);
  assert.equal(picture.getAttribute('src'), '');
  assert.equal(picture.getAttribute('style'), '');
  assert.equal(good.getAttribute('href'), 'https://example.com/');
  assert.equal(good.innerHTML, undefined);
  assert.throws(() => worker.send([['make', 4, 'script']]), /cannot make the element "script"/);
  assert.equal(safe('mailto:a@b.c'), 'mailto:a@b.c');
  assert.equal(safe('mailto:a@b.c', true), '');
  assert.equal(safe('data:image/png;base64,AA', true), 'data:image/png;base64,AA');
  assert.equal(safe('../todo.html'), '../todo.html');
});

test('an element named for a slot takes the slot s place', () => {
  const { container, worker, store, document } = page();
  const slot = document.createElement('div');
  slot.setAttribute('data-slot', 'Tally');
  slot.textContent = 'Starting';
  container.appendChild(slot);
  connect(container, worker, { storage: store });
  worker.send(counter);
  assert.equal(slot.children[0].getAttribute('data-name'), 'Tally');
  assert.equal(slot.textContent, '0');
  assert.equal(container.children[1].getAttribute('data-name'), 'Clicker');
});

test('a thing that is removed leaves after a quarter second, or at once for reduced motion', () => {
  for (const still of [true, false]) {
    const { container, worker, store, timers } = page({ still });
    connect(container, worker, { storage: store });
    worker.send(counter);
    const tally = container.children[0];
    worker.send([['leave', 1]]);
    if (still) {
      assert.equal(tally.parentNode, null);
      assert.equal(timers.length, 0);
    } else {
      assert.equal(tally.getAttribute('data-leaving'), 'true');
      assert.equal(timers[0].delay, 260);
      timers[0].callback();
      assert.equal(tally.parentNode, null);
    }
    worker.send([['set', 1, 'textContent', 'gone']]);
    assert.equal(tally.textContent, '0');
  }
});

test('frames are drawn in the page s palette', () => {
  const { container, worker, store } = page();
  connect(container, worker, { storage: store, palette: [[1, 2, 3], [4, 5, 6], [7, 8, 9], [10, 11, 12]] });
  worker.send([['make', 1, 'canvas'], ['put', 0, 1, null], ['frame', 1, 2, 1, Buffer.from([3, 1]).toString('base64')]]);
  const canvas = container.children[0];
  assert.equal(canvas.width, 2);
  assert.equal(canvas.height, 1);
  assert.deepEqual([...canvas.drawn.data], [10, 11, 12, 255, 4, 5, 6, 255]);
  assert.throws(() => worker.send([['frame', 1, 2, 2, Buffer.from([0]).toString('base64')]]), /invalid frame/);
});

test('what is remembered is kept in storage and read back at the start', () => {
  const { container, worker, store, memory } = page();
  memory.set('englishscript:visits', 'once');
  memory.set('elsewhere', 'not ours');
  const host = connect(container, worker, { storage: store });
  assert.equal(host.memory(), '{"visits":"once"}');
  worker.send([['keep', 'visits', 'twice']]);
  assert.equal(memory.get('englishscript:visits'), 'twice');
  const blocked = page({ storage: null });
  const quiet = connect(blocked.container, blocked.worker, { storage: null });
  assert.equal(quiet.memory(), '{}');
  blocked.worker.send([['keep', 'visits', 'twice']]);
});

test('a stopped host disables its controls and sends nothing more', () => {
  const { container, worker, store, posted } = page();
  const host = connect(container, worker, { storage: store });
  worker.send(counter);
  host.stop();
  const clicker = container.children[1];
  assert.equal(clicker.disabled, true);
  clicker.dispatch('click');
  worker.send([['set', 1, 'textContent', 'late']]);
  assert.equal(container.children[0].textContent, '0');
  assert.equal(posted.length, 0);
  assert.deepEqual(Object.values(container.listeners).flat(), []);
});

test('every kind the library makes is drawn with nothing dropped', () => {
  const program = `
Use the page library.
There is a panel called Box whose title is "Box".
There is a heading called Banner whose wording is "Hello".
There is a note called Tally whose wording is "0" and whose panel is Box.
There is a field called Entry whose wording is "" and whose hint is "Type".
There is a button called Go whose label is "Go".
Now Go is chosen.
There is a card called Chore whose wording is "Sweep" and whose tag is "home".
Now Chore is starred.
There is a gauge called Meter whose level is 1 and whose limit is 4.
There is a canvas called Screen whose width is 2 and whose height is 1 and whose caption is "Dots".
There is a picture called Photo whose source is "a.png" and whose caption is "A".
There is a link called Away whose wording is "Away" and whose target is "https://example.com/".
There is a table called Ledger whose title is "Ledger".
There is a row called Head whose table is Ledger.
Now Head is leading.
There is a cell called Label whose wording is "Name" and whose row is Head.
There is a menu called Season whose hint is "Which?".
There is an option called Spring whose wording is "Spring" and whose menu is Season.
`;
  const script = [
    'import asyncio, json, sys',
    'from englishscript import compile_source',
    'from englishscript.libraries import page',
    'sent = []',
    'asyncio.run(compile_source(sys.stdin.read()).run_async(out=lambda text="": None, on_world=lambda world: page.use_remote_page(world, sent.append)))',
    'print(sent[0])',
  ].join('\n');
  const text = require('node:child_process').execFileSync(process.env.PYTHON || 'python', ['-c', script], {
    cwd: path.join(__dirname, '..'), input: program, encoding: 'utf8',
  });
  const patches = JSON.parse(text);
  const { container, worker, store } = page();
  connect(container, worker, { storage: store, onError: error => assert.fail(error.message) });
  worker.send(patches);
  const all = container.querySelectorAll('*');
  assert.equal(all.length, patches.filter(patch => patch[0] === 'make').length);
  const written = new Set();
  for (const [op, id, name] of patches.filter(patch => patch[1] !== 0)) {
    if (op === 'attr') written.add(`${id} ${name}`);
    if (op === 'unattr') written.delete(`${id} ${name}`);
  }
  assert.equal(all.reduce((sum, each) => sum + each.attributes.size, 0), written.size);
  assert.deepEqual(container.children.map(each => each.getAttribute('data-kind')),
    ['panel', 'heading', 'field', 'button', 'card', 'gauge', 'canvas', 'picture', 'link', 'table', 'menu']);
  assert.equal(container.querySelector('.es-gauge-bar').getAttribute('style'), 'width: 25%');
  assert.deepEqual([...container.querySelector('.es-canvas').drawn.data], [255, 255, 255, 255, 255, 255, 255, 255]);
});

test('a broken patch goes to the page s handler', () => {
  const { container, worker, store } = page();
  const errors = [];
  connect(container, worker, { storage: store, onError: error => errors.push(error.message) });
  worker.send([['make', 1, 'iframe']]);
  assert.deepEqual(errors, ['The page cannot make the element "iframe".']);
});

test('a code is drawn as lines of styled runs, and nothing else', () => {
  const { container, worker, store } = page();
  const errors = [];
  connect(container, worker, { storage: store, onError: error => errors.push(error.message) });
  worker.send([
    ['make', 1, 'pre'], ['set', 1, 'className', 'es-code'], ['attr', 1, 'tabindex', '0'],
    ['make', 2, 'code'], ['set', 2, 'className', 'es-code-body'], ['put', 1, 2, null], ['put', 0, 1, null],
    ['code', 2, 7, [[['keyword', 'Say'], ['text', ' '], ['string', '"<b>"'], ['text', '\n']], [['number', '42']]]],
  ]);
  const body = container.children[0].children[0];
  assert.deepEqual(body.children.map(line => [line.className, line.getAttribute('data-line')]), [['es-code-line', '7'], ['es-code-line', '8']]);
  assert.deepEqual(body.children[0].children.map(run => [run.tagName, run.className, run.textContent]),
    [['span', 'es-code-keyword', 'Say'], ['span', 'es-code-text', ' '], ['span', 'es-code-string', '"<b>"'], ['span', 'es-code-text', '\n']]);
  assert.equal(body.textContent, 'Say "<b>"\n42');
  worker.send([['code', 2, 1, [[['onclick', 'x']]]]]);
  worker.send([['code', 1, 1, []]]);
  assert.deepEqual(errors, ['The page received an unknown style of code.', 'The page received invalid code.']);
});

test('a host on a channel hears only its own patches and names its channel', () => {
  const { container, worker, store, posted, events } = page();
  connect(container, worker, { storage: store, channel: 'reader' });
  worker.send(counter);
  assert.equal(container.children.length, 0);
  worker.listeners.forEach(listener => listener({ data: { type: 'page', channel: 'reader', patches: JSON.stringify(counter) } }));
  container.children[1].dispatch('click');
  assert.equal(posted[0].channel, 'reader');
  assert.deepEqual(events(), [{ event: 'pressed', id: 2 }]);
});
