(function () {
  const PREFIX = 'englishscript:';
  const LEAVING = 260;
  const SHADES = [[255, 255, 255], [170, 170, 170], [85, 85, 85], [0, 0, 0]];
  const TAGS = new Set([
    'section', 'header', 'nav', 'aside', 'article', 'footer', 'dialog', 'details', 'summary',
    'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'div', 'p', 'hr', 'label', 'input', 'textarea', 'button',
    'span', 'canvas', 'img', 'a', 'table', 'caption', 'tbody', 'tr', 'td', 'select', 'option', 'pre', 'code',
  ]);
  const MEMBERS = new Set(['className', 'textContent', 'value', 'checked', 'selected', 'hidden', 'disabled', 'open']);
  const ATTRIBUTES = /^(?:role|type|autocomplete|contenteditable|spellcheck|title|placeholder|value|disabled|style|src|alt|href|tabindex|min|max|step|rows|target|rel|open|aria-[a-z-]+|data-[a-z-]+)$/;
  const ALLOWED_STYLE_PROPS = new Set([
    'display', 'flex-direction', 'flex-wrap', 'flex', 'gap', 'align-items', 'justify-content',
    'grid-template-columns', 'grid-column', 'margin', 'margin-top', 'margin-right', 'margin-bottom',
    'margin-left', 'padding', 'padding-top', 'padding-right', 'padding-bottom', 'padding-left',
    'width', 'min-width', 'max-width', 'height', 'min-height', 'max-height', 'overflow', 'overflow-y',
    'position', 'top', 'right', 'bottom', 'left', 'inset', 'z-index', 'background', 'background-color',
    'color', 'border', 'border-top', 'border-right', 'border-bottom', 'border-left', 'border-radius',
    'outline', 'outline-offset', 'box-shadow', 'opacity', 'font-family', 'font-size', 'font-weight',
    'font-style', 'line-height', 'letter-spacing', 'text-align', 'text-transform', 'text-decoration',
    'white-space', 'text-overflow', 'cursor', 'transform', 'transition', 'animation', 'object-fit',
    'aspect-ratio',
  ]);
  const STYLES = { text: 'es-code-text', keyword: 'es-code-keyword', string: 'es-code-string', number: 'es-code-number' };
  const CLICKS = { 'es-button': 'pressed', 'es-card-star': 'starred', 'es-card-cross': 'dismissed', 'es-clickable': 'panel_pressed' };

  function safe(address, pictures = false) {
    address = String(address).trim();
    const head = address.split('/', 1)[0].split('?', 1)[0].split('#', 1)[0];
    if (!head.includes(':')) return address;
    const scheme = head.split(':', 1)[0].toLowerCase();
    if (scheme === 'http' || scheme === 'https' || (scheme === 'mailto' && !pictures)) return address;
    const lower = address.toLowerCase();
    if (pictures && lower.startsWith('data:image/') && !lower.startsWith('data:image/svg')) return address;
    return '';
  }

  function attribute(name, value) {
    if (name === 'src') return safe(value, true);
    if (name === 'href') return safe(value);
    if (name === 'style') return /^width: \d{1,3}%$/.test(value) ? value : '';
    return value;
  }

  function localStore(window) {
    try {
      return window.localStorage;
    } catch (_) {
      return null;
    }
  }

  function connect(container, worker, options = {}) {
    const document = container.ownerDocument;
    const window = document.defaultView || {};
    const storage = 'storage' in options ? options.storage : localStore(window);
    const palette = options.palette || SHADES;
    const channel = options.channel || '';
    const elements = new Map([[0, container]]);
    const ids = new WeakMap([[container, 0]]);
    const written = new WeakMap();
    const keyboards = new Map();
    let stopped = false;

    function send(event, element, value) {
      if (stopped || !ids.has(element)) return;
      const message = value === undefined ? { event, id: ids.get(element) } : { event, id: ids.get(element), value };
      worker.postMessage(channel ? { type: 'page', channel, event: JSON.stringify(message) } : { type: 'page', event: JSON.stringify(message) });
    }

    function sendKey(event, id, value) {
      if (stopped) return;
      const message = value === undefined ? { event, id } : { event, id, value };
      worker.postMessage(channel ? { type: 'page', channel, event: JSON.stringify(message) } : { type: 'page', event: JSON.stringify(message) });
    }

    function find(target, selector) {
      const element = target && target.closest ? target.closest(selector) : null;
      return element && ids.has(element) ? element : null;
    }

    function slot(element) {
      const name = element.getAttribute('data-name');
      for (const place of container.querySelectorAll('[data-slot]')) {
        if (place.getAttribute('data-slot') === name) return place;
      }
      return null;
    }

    function put(parentId, id, beforeId) {
      const element = elements.get(id);
      const parent = elements.get(parentId);
      element.removeAttribute('data-leaving');
      const place = parentId === 0 ? slot(element) : null;
      if (place) {
        if (element.parentNode !== place) place.replaceChildren(element);
        return;
      }
      const before = beforeId === null ? null : elements.get(beforeId);
      parent.insertBefore(element, before && before.parentNode === parent ? before : null);
    }

    function forget(element) {
      for (const each of [element, ...element.querySelectorAll('*')]) {
        if (ids.has(each)) elements.delete(ids.get(each));
      }
    }

    function handOn(element) {
      const active = document.activeElement;
      if (!active || !element.contains(active)) return;
      for (let neighbour of [element.nextElementSibling, element.previousElementSibling]) {
        while (neighbour && neighbour.hasAttribute('data-leaving')) neighbour = neighbour.nextElementSibling;
        if (!neighbour) continue;
        (neighbour.querySelector('input, button, [contenteditable]') || neighbour).focus();
        return;
      }
    }

    function leave(element) {
      handOn(element);
      const still = !window.matchMedia || window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (still) {
        element.remove();
        return;
      }
      element.setAttribute('data-leaving', 'true');
      window.setTimeout(() => {
        if (element.hasAttribute('data-leaving')) element.remove();
      }, LEAVING);
    }

    function draw(canvas, width, height, data) {
      const pixels = Uint8Array.from(atob(data), letter => letter.charCodeAt(0));
      if (!Number.isInteger(width) || !Number.isInteger(height) || width < 1 || height < 1 || pixels.length !== width * height) {
        throw new Error('The page received an invalid frame.');
      }
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      const context = canvas.getContext('2d');
      const image = context.createImageData(width, height);
      for (let index = 0; index < pixels.length; index++) {
        const color = palette[pixels[index]];
        if (!color) throw new Error('The page received an unknown shade.');
        const offset = index * 4;
        image.data[offset] = color[0];
        image.data[offset + 1] = color[1];
        image.data[offset + 2] = color[2];
        image.data[offset + 3] = 255;
      }
      context.putImageData(image, 0, 0);
    }

    function write(body, first, lines) {
      if (body.className !== 'es-code-body' || !Number.isInteger(first) || !Array.isArray(lines)) {
        throw new Error('The page received invalid code.');
      }
      const rows = lines.map((runs, index) => {
        const line = document.createElement('span');
        line.className = 'es-code-line';
        line.setAttribute('data-line', String(first + index));
        for (const [style, text] of runs) {
          if (!Object.hasOwn(STYLES, style)) throw new Error('The page received an unknown style of code.');
          const run = document.createElement('span');
          run.className = STYLES[style];
          run.textContent = String(text);
          line.appendChild(run);
        }
        return line;
      });
      body.replaceChildren(...rows);
      const view = body.parentNode;
      if (view) {
        view.scrollTop = 0;
        view.scrollLeft = 0;
      }
    }

    function keep(key, line) {
      try {
        storage.setItem(PREFIX + key, line);
      } catch (_) {
      }
    }

    function apply(text) {
      const active = document.activeElement;
      const gone = [];
      for (const [op, ...rest] of JSON.parse(text)) {
        if (op === 'keep') {
          keep(String(rest[0]), String(rest[1]));
          continue;
        }
        if (op === 'forget') {
          try { storage.removeItem(PREFIX + String(rest[0])); } catch (_) {}
          continue;
        }
        if (op === 'title') {
          document.title = String(rest[0]);
          continue;
        }
        if (op === 'desc') {
          if (document.querySelector && document.head) {
            let meta = document.querySelector('meta[name="description"]');
            if (!meta) {
              meta = document.createElement('meta');
              meta.setAttribute('name', 'description');
              document.head.appendChild(meta);
            }
            meta.setAttribute('content', String(rest[0]));
          }
          continue;
        }
        if (op === 'theme') {
          const mode = String(rest[0]);
          if (document.documentElement) {
            if (mode === 'system') document.documentElement.removeAttribute('data-theme');
            else document.documentElement.setAttribute('data-theme', mode);
          }
          continue;
        }
        if (op === 'css') {
          if (document.getElementById && document.head) {
            let tag = document.getElementById('es-app-style');
            if (!tag) {
              tag = document.createElement('style');
              tag.setAttribute('id', 'es-app-style');
              document.head.appendChild(tag);
            }
            tag.textContent = String(rest[0]);
          }
          continue;
        }
        if (op === 'route') {
          if (window.location) {
            const wanted = '#' + String(rest[0]);
            if (window.location.hash !== wanted) window.location.hash = wanted;
          }
          continue;
        }
        if (op === 'copy') {
          try { window.navigator.clipboard.writeText(String(rest[0])); } catch (_) {}
          continue;
        }
        if (op === 'download') {
          try {
            const blob = new Blob([String(rest[1])], { type: 'text/plain;charset=utf-8' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.setAttribute('href', url);
            a.setAttribute('download', String(rest[0]));
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(url);
          } catch (_) {}
          continue;
        }
        if (op === 'keys') {
          const [serial, keys, typingKeys] = rest;
          if (!Array.isArray(keys) || !keys.length) keyboards.delete(serial);
          else keyboards.set(serial, { keys: new Set(keys.map(String)), typing: new Set((typingKeys || []).map(String)) });
          continue;
        }
        if (op === 'make') {
          const [id, tag] = rest;
          if (!TAGS.has(tag)) throw new Error(`The page cannot make the element "${tag}".`);
          const element = document.createElement(tag);
          elements.set(id, element);
          ids.set(element, id);
          continue;
        }
        const element = elements.get(rest[0]);
        if (!element) continue;
        if (op === 'set' && MEMBERS.has(rest[1])) {
          element[rest[1]] = rest[2];
          if (rest[1] === 'textContent') written.set(element, rest[2]);
        } else if (op === 'style' && ALLOWED_STYLE_PROPS.has(rest[1])) {
          const prop = String(rest[1]);
          const val = String(rest[2]);
          if (element.style && element.style.setProperty) {
            if (!val) element.style.removeProperty(prop);
            else element.style.setProperty(prop, val);
          }
        } else if (op === 'focus') {
          if (element.focus) element.focus();
        } else if (op === 'scroll') {
          if (element.scrollIntoView) element.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        } else if (op === 'dialog') {
          const want = Boolean(rest[1]);
          if (want && element.showModal && !element.open) {
            try { element.showModal(); } catch (_) { element.setAttribute('open', ''); }
          } else if (!want && element.close && element.open) {
            try { element.close(); } catch (_) { element.removeAttribute('open'); }
          } else {
            element.open = want;
          }
        } else if (op === 'attr' && ATTRIBUTES.test(rest[1])) {
          element.setAttribute(rest[1], attribute(rest[1], String(rest[2])));
        } else if (op === 'unattr') {
          element.removeAttribute(rest[1]);
        } else if (op === 'put') {
          put(...rest);
        } else if (op === 'remove') {
          element.remove();
        } else if (op === 'leave') {
          leave(element);
          gone.push(element);
        } else if (op === 'frame') {
          draw(element, rest[1], rest[2], rest[3]);
        } else if (op === 'code') {
          write(element, rest[1], rest[2]);
        }
      }
      gone.forEach(forget);
      if (active && active.isConnected && document.activeElement !== active) active.focus();
    }

    function receive({ data }) {
      if (stopped || !data || data.type !== 'page' || (data.channel || '') !== channel) return;
      try {
        apply(data.patches);
      } catch (error) {
        if (!options.onError) throw error;
        options.onError(error);
      }
    }

    const listening = new AbortController();
    const until = { signal: listening.signal };
    container.addEventListener('click', event => {
      for (const [css, name] of Object.entries(CLICKS)) {
        const element = find(event.target, '.' + css);
        if (element) return send(name, element);
      }
    }, until);
    container.addEventListener('input', event => {
      const field = find(event.target, '.es-field');
      if (field) send('typed', field, field.value);
      const editor = find(event.target, '.es-editor');
      if (editor) send('edited', editor, editor.value);
      const slider = find(event.target, '.es-slider-input');
      if (slider) send('slid', slider, slider.value);
    }, until);
    container.addEventListener('change', event => {
      const box = find(event.target, '.es-card-box');
      if (box) send('ticked', box, box.checked);
      const tog = find(event.target, '.es-toggle-input');
      if (tog) send('checked', tog, tog.checked);
      const cb = find(event.target, '.es-checkbox-input');
      if (cb) send('box_checked', cb, cb.checked);
      const menu = find(event.target, '.es-menu');
      if (menu) send('picked', menu, menu.value);
    }, until);
    container.addEventListener('close', event => {
      const dlg = find(event.target, '.es-dialog');
      if (dlg) send('dialog_dismissed', dlg);
    }, { ...until, capture: true });
    container.addEventListener('toggle', event => {
      const exp = find(event.target, '.es-expander');
      if (exp) send('expander_toggled', exp, Boolean(exp.open));
    }, { ...until, capture: true });
    container.addEventListener('keydown', event => {
      const field = find(event.target, '.es-field');
      if (field && event.key === 'Enter') send('entered', field, field.value);
      const clickable = find(event.target, '.es-clickable');
      if (clickable && event.target === clickable && (event.key === 'Enter' || event.key === ' ')) {
        event.preventDefault();
        send('panel_pressed', clickable);
      }
      const words = find(event.target, '.es-card-words');
      if (!words) return;
      if (event.key === 'Enter') {
        event.preventDefault();
        words.blur();
      } else if (event.key === 'Escape') {
        words.textContent = written.get(words) ?? '';
        words.blur();
      }
    }, until);
    container.addEventListener('blur', event => {
      const words = find(event.target, '.es-card-words');
      if (!words) return;
      written.set(words, words.textContent);
      send('reworded', words, words.textContent);
    }, { ...until, capture: true });
    function isTypingTarget(target) {
      if (!target) return false;
      const tag = String(target.tagName || '').toLowerCase();
      return tag === 'input' || tag === 'textarea' || tag === 'select' || Boolean(target.isContentEditable);
    }
    function matchKeyChord(keys, event) {
      const key = String(event.key);
      if (!event.altKey && !event.ctrlKey && !event.metaKey) return keys.has(key) ? key : null;
      const k = key.length === 1 ? key.toLowerCase() : key;
      const shift = Boolean(event.shiftKey);
      const candidates = [];
      if (event.ctrlKey || event.metaKey) candidates.push((shift ? 'Mod+Shift+' : 'Mod+') + k);
      if (event.ctrlKey) candidates.push((shift ? 'Ctrl+Shift+' : 'Ctrl+') + k);
      if (event.metaKey) candidates.push((shift ? 'Meta+Shift+' : 'Meta+') + k);
      if (event.altKey) candidates.push((shift ? 'Alt+Shift+' : 'Alt+') + k);
      for (const cand of candidates) if (keys.has(cand)) return cand;
      return null;
    }
    if (window.addEventListener) {
      window.addEventListener('hashchange', () => {
        if (!window.location) return;
        const raw = String(window.location.hash || '').replace(/^#/, '') || '/';
        sendKey('route', 0, raw.startsWith('/') ? raw : '/' + raw);
      }, until);
      window.addEventListener('keydown', event => {
        if (!keyboards.size || event.repeat) return;
        const typing = isTypingTarget(event.target);
        const hasMod = Boolean(event.altKey || event.ctrlKey || event.metaKey);
        for (const [serial, spec] of keyboards) {
          const matched = matchKeyChord(spec.keys, event);
          if (!matched) continue;
          if (typing && !spec.typing.has(matched) && !hasMod) continue;
          event.preventDefault();
          sendKey('keydown', serial, matched);
        }
      }, until);
      window.addEventListener('keyup', event => {
        if (!keyboards.size) return;
        const key = String(event.key);
        for (const [serial, spec] of keyboards) {
          const matched = matchKeyChord(spec.keys, event) || (spec.keys.has(key) ? key : null);
          if (matched) sendKey('keyup', serial, matched);
        }
      }, until);
      window.addEventListener('blur', () => {
        if (keyboards.size) sendKey('keyblur', 0);
      }, until);
    }
    if (document.addEventListener) {
      document.addEventListener('visibilitychange', () => {
        if (keyboards.size && document.hidden) sendKey('keyblur', 0);
      }, until);
    }
    worker.addEventListener('message', receive);

    return {
      apply,
      memory() {
        const kept = {};
        try {
          for (let index = 0; index < storage.length; index++) {
            const key = storage.key(index);
            if (key && key.startsWith(PREFIX)) kept[key.slice(PREFIX.length)] = storage.getItem(key);
          }
        } catch (_) {
        }
        return JSON.stringify(kept);
      },
      stop() {
        stopped = true;
        listening.abort();
        worker.removeEventListener('message', receive);
        for (const [id, element] of elements) {
          if (id !== 0 && 'disabled' in element) element.disabled = true;
        }
      },
    };
  }

  const pageHost = { connect, safe };
  if (typeof module !== 'undefined' && module.exports) module.exports = pageHost;
  if (typeof window !== 'undefined') window.pageHost = pageHost;
}());
