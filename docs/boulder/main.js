const lab = document.querySelector('.lab');
const screen = document.querySelector('#screen');
const restart = document.querySelector('#restart');
const palette = [[236, 240, 220], [180, 193, 164], [99, 117, 97], [40, 56, 46]];
const practiceResponse = 'Calibration complete. Keep exploring.';
const directions = { ArrowUp: 'Up', ArrowDown: 'Down', ArrowLeft: 'Left', ArrowRight: 'Right' };
let worker;
let host;
let generation = 0;
let timers = new Set();

function say(name, text) {
  lab.querySelector(`[data-slot="${name}"]`).replaceChildren(Object.assign(document.createElement('p'), { textContent: text }));
}

function halt() {
  generation += 1;
  if (host) host.stop();
  if (worker) worker.terminate();
  host = undefined;
  worker = undefined;
  for (const timer of timers) clearTimeout(timer);
  timers = new Set();
}

function showError(message) {
  halt();
  say('Display', 'Stopped');
  say('Connection', 'Stopped');
  say('Activity', /reload/i.test(message) ? message : message + ' Try restarting the field or reloading the page.');
}

function startField() {
  halt();
  const current = generation;
  screen.replaceChildren(Object.assign(document.createElement('span'), { className: 'loading', textContent: 'Preparing field…' }));
  lab.querySelector('[data-slot="Pad"]').replaceChildren();
  say('Display', 'Starting');
  say('Connection', 'Connecting');
  say('Activity', 'Preparing the field…');
  try {
    const activeWorker = worker = new Worker('worker.js');
    host = window.pageHost.connect(lab, activeWorker, { palette, onError: error => showError(error.message) });
    activeWorker.onmessage = ({ data }) => {
      if (current !== generation) return;
      if (data.type === 'request') {
        const timer = setTimeout(() => {
          timers.delete(timer);
          if (current !== generation) return;
          try { activeWorker.postMessage({ type: 'reply', id: data.id, text: practiceResponse }); }
          catch (error) { showError(`Could not send the practice reply: ${error.message || 'unknown error'}.`); }
        }, 5000);
        timers.add(timer);
      }
      if (data.type === 'error') showError(data.message || 'The field could not continue.');
    };
    activeWorker.onerror = () => {
      if (current === generation) showError('The field worker (worker.js) could not load or stopped unexpectedly. Check your connection.');
    };
    activeWorker.onmessageerror = () => {
      if (current === generation) showError('The field worker sent an unreadable message.');
    };
    activeWorker.postMessage({ type: 'start', memory: host.memory() });
  } catch (error) {
    showError(`The field worker could not start: ${error.message || 'unknown error'}.`);
  }
}

window.addEventListener('keydown', event => {
  const direction = directions[event.key];
  if (!direction || event.altKey || event.ctrlKey || event.metaKey || (event.target.closest('button, a, input, textarea, select, [contenteditable=true]') && !event.target.closest('.direction-pad'))) return;
  event.preventDefault();
  const button = lab.querySelector(`.direction-pad [data-name="${direction}"]`);
  if (button) button.click();
});
restart.addEventListener('click', () => {
  startField();
  screen.focus();
});
startField();
