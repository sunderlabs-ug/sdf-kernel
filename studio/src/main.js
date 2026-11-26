import './studio.css';
import { mountDesignPicker } from './study-view.js';
import { createViewport } from './viewport.js';
import { createSweepView } from './sweep-view.js';
import { readGeneratedDesign, readStudyDesign } from './study-designs.js';

const find = (id) => document.getElementById(id);
const diameter = find('diameter');
const station = find('station');
const runSweep = find('run-sweep');
const diameterValue = find('diameter-value');
const reset = find('reset');
const home = find('home');
const status = find('status');
const error = find('error');

const worker = new Worker(new URL('./solid.worker.js', import.meta.url), { type: 'module' });
let viewport;
let sourceVolume;
let requested;
let busy = false;
let failed = false;
let sweeping = false;
const sweepView = createSweepView(find, (design) => {
  station.value = design.station;
  diameter.value = design.diameter;
  queueEdit();
});

function lockEdits(locked) {
  diameter.disabled = locked;
  station.disabled = locked;
  reset.disabled = locked;
}

function showError(message) {
  failed = true;
  worker.terminate();
  status.textContent = 'Unavailable';
  status.dataset.state = 'error';
  error.textContent = message;
  error.hidden = false;
  lockEdits(true);
  runSweep.disabled = true;
}

function queueEdit() {
  requested = { diameter: Number(diameter.value), station: Number(station.value) };
  diameterValue.textContent = `${requested.diameter.toFixed(1)} mm`;
  if (busy || failed || sweeping) return;
  runSweep.disabled = true;
  busy = true;
  status.textContent = 'Updating geometry';
  status.dataset.state = 'working';
  worker.postMessage({ type: 'edit', ...requested });
}

const cubicCentimetres = (value) => (value / 1000).toFixed(3);

worker.onmessage = ({ data }) => {
  if (data.type === 'error') {
    showError(data.message);
    return;
  }
  if (data.type === 'ready') {
    sourceVolume = data.sourceVolume;
    find('source-volume').textContent = `${cubicCentimetres(sourceVolume)} cm³`;
    lockEdits(false);
    queueEdit();
    return;
  }

  if (data.type === 'progress') {
    status.textContent = `Evaluating design ${data.count} / ${data.total}`;
    return;
  }
  if (data.type === 'sweep') {
    sweeping = false;
    lockEdits(false);
    runSweep.disabled = false;
    find('stiffness-floor').disabled = false;
    status.textContent = 'WebGPU active';
    status.dataset.state = 'ready';
    sweepView.show(data);
    return;
  }

  busy = false;
  if (data.diameter !== requested.diameter || data.station !== requested.station) {
    queueEdit();
    return;
  }
  viewport.update(data);
  const removed = Math.max(0, sourceVolume - data.volume);
  find('volume').textContent = cubicCentimetres(data.volume);
  find('removed').textContent = `${cubicCentimetres(removed)} cm³ · ${(100 * removed / sourceVolume).toFixed(2)}%`;
  find('time').textContent = `${data.computeMs.toFixed(1)} ms`;
  find('mass').textContent = `${data.mass.toFixed(3)} g`;
  find('stiffness').textContent = `${data.stiffness.toFixed(5)} N/mm`;
  find('deflection').textContent = `${data.deflection.toFixed(4)} mm`;
  status.textContent = 'WebGPU active';
  status.dataset.state = 'ready';
  runSweep.disabled = false;
};

worker.onerror = ({ message }) => showError(message || 'The geometry worker failed.');
diameter.addEventListener('input', queueEdit);
station.addEventListener('change', queueEdit);
runSweep.addEventListener('click', () => {
  sweeping = true;
  lockEdits(true);
  runSweep.disabled = true;
  find('stiffness-floor').disabled = true;
  find('apply-design').disabled = true;
  status.textContent = 'Evaluating designs';
  status.dataset.state = 'working';
  worker.postMessage({ type: 'sweep' });
});
reset.addEventListener('click', () => {
  diameter.value = 0;
  queueEdit();
});

mountDesignPicker(find('studio-design'));
find('try-cut').hidden = location.search.length > 0;

try {
  const design = readGeneratedDesign(location.search) ?? readStudyDesign(location.search);
  viewport = await createViewport(find('viewport'));
  home.disabled = false;
  home.addEventListener('click', () => viewport.resetCamera(Boolean(design?.file)));
  if (design?.file || design?.path) {
    worker.terminate();
    const { showSavedDesign } = await import('./saved-design.js');
    await showSavedDesign(design, viewport, find);
  } else {
    if (design) {
      diameter.value = design.diameter;
      station.value = design.station;
    }
    worker.postMessage({ type: 'load', url: new URL(
      `${import.meta.env.BASE_URL}parts/lower-leg-v3.stl`, location.href,
    ).href });
  }
} catch (cause) {
  showError(cause.message);
}
