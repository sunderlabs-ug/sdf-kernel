import { STLLoader } from 'three/addons/loaders/STLLoader.js';
import { createViewport } from '../src/viewport.js';

const byId = id => document.getElementById(id);
const slider = byId('opening');
const status = byId('status');
const download = byId('download');
const solve = byId('solve');
const result = byId('result');
const loader = new STLLoader();
let viewport, displayedStep, objectURL, selectedBytes;
let checking = false;
const frame = () => new Promise(resolve => requestAnimationFrame(resolve));

function report(message, state) {
  status.textContent = message;
  status.dataset.state = state;
}

async function edit(step, mode = 'sparse', capture = false) {
  const start = performance.now();
  const response = await fetch(`/api/live/edit?step=${step}&mode=${mode}`);
  if (!response.ok) throw new Error(await response.text());
  const metrics = JSON.parse(response.headers.get('X-Metal-Metrics'));
  const bytes = await response.arrayBuffer();
  const arrived = performance.now();
  const geometry = loader.parse(bytes);
  geometry.translate(80, 0, 0);
  viewport.update({
    positions: geometry.attributes.position.array,
    normals: geometry.attributes.normal.array,
    groups: [{ start: 0, count: geometry.attributes.position.count, material: 0 }],
  });
  geometry.dispose();
  if (objectURL) URL.revokeObjectURL(objectURL);
  objectURL = URL.createObjectURL(new Blob([bytes], { type: 'model/stl' }));
  download.href = objectURL;
  download.download = `curved-rib-${step}.stl`;
  download.setAttribute('aria-disabled', 'false');
  for (const [id, label] of Object.entries({
    mass: `${(metrics.volumeMM3 * .00093).toFixed(2)} g`,
    gap: `${metrics.ribGapMM.toFixed(2)} mm`,
    clearance: `${metrics.mountClearanceMM.toFixed(2)} mm`,
    native: `${metrics.nativeMS.toFixed(1)} ms`,
  })) byId(id).textContent = label;
  if (displayedStep !== step) result.textContent = '';
  displayedStep = step;
  selectedBytes = bytes;
  solve.disabled = checking;
  report('Geometry ready', 'ready');
  if (!capture) return;
  const submitted = performance.now();
  await frame();
  await frame();
  const painted = performance.now();
  return { ...metrics, mode, step, responseMS: arrived - start, submittedMS: submitted - start, frameMS: painted - start };
}

let requested = null;
let processing = false;
async function queue(step) {
  requested = step;
  if (processing) return;
  processing = true;
  while (requested !== null) {
    const next = requested;
    requested = null;
    report('Updating geometry…', 'running');
    solve.disabled = true;
    try { await edit(next); } catch (error) { report(error.message, 'error'); }
  }
  processing = false;
}

solve.addEventListener('click', async () => {
  const step = displayedStep;
  const bytes = selectedBytes;
  checking = true;
  solve.disabled = true;
  result.textContent = 'Checking the baseline and this edit on two meshes…';
  try {
    const response = await fetch(`/api/live/check?step=${step}`, { method: 'POST' });
    if (!response.ok) throw new Error(await response.text());
    const data = await response.json();
    const digest = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)),
      value => value.toString(16).padStart(2, '0')).join('');
    if (data.meshes.some(mesh => mesh.edited.stl_sha256 !== digest)) throw new Error('The FEA input differs from the preview STL.');
    if (displayedStep === step) {
      const values = data.meshes.map(mesh => `${mesh.pitch_mm} mm: ${(100 * mesh.retained).toFixed(2)}%`).join(', ');
      const passed = data.meshes.every(mesh => mesh.retained >= data.target);
      const verdict = passed ? 'Meets 99.5% on both meshes.' : 'Below the 99.5% target.';
      result.textContent = `Lateral stiffness vs. smallest opening. ${values}. ${verdict} Exact STL verified.`;
    }
  } catch (error) {
    if (displayedStep === step) result.textContent = error.message;
  } finally {
    checking = false;
    if (!processing) solve.disabled = false;
  }
});

try {
  viewport = await createViewport(byId('viewport'));
  await queue(Number(slider.value));
  slider.disabled = false;
  slider.addEventListener('input', () => queue(Number(slider.value)));
  window.benchMetal = async () => {
    if (processing) throw new Error('Wait for the current edit.');
    slider.disabled = true;
    const rows = [];
    try {
      for (const step of [0, 8, 16]) for (const mode of ['dense', 'sparse']) await edit(step, mode, true);
      for (let repeat = 0; repeat < 4; repeat++) {
        for (const step of Array.from({ length: 17 }, (_, i) => (i * 7 + repeat) % 17)) {
          for (const mode of (repeat % 2 ? ['sparse', 'dense'] : ['dense', 'sparse'])) {
            rows.push(await edit(step, mode, true));
          }
        }
      }
      await edit(Number(slider.value));
      return rows;
    } finally {
      slider.disabled = false;
    }
  };
} catch (error) {
  report(error.message, 'error');
}
