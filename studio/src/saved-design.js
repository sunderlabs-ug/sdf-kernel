import Module from 'manifold-3d';
import { loadResults } from './results.js';
import { checkedVolume, editBore, readSourceSTL } from './solid.js';
import { showStudyMetrics } from './study-view.js';

async function loadMesh(engine, path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`Geometry unavailable (HTTP ${response.status}).`);
  const bytes = await response.arrayBuffer();
  const solid = new engine.Manifold(new engine.Mesh(readSourceSTL(bytes)));
  try {
    checkedVolume(solid);
    return editBore(engine.Manifold, solid, 0);
  } finally {
    solid.delete();
  }
}

async function mountComparison(viewport, optimized, engine, design, find) {
  const originalButton = find('compare-original');
  const cavityButton = find('show-cavities');
  const title = find('part-title');
  const error = find('error');
  const cavities = design.cavitiesFile ? await loadMesh(engine, '/study/' + design.cavitiesFile) : undefined;
  let original;
  let mode = 'cut';

  function setMode(next) {
    viewport.update(next === 'original' ? original : optimized, next === 'cavities' ? cavities : undefined);
    title.textContent = next === 'original' ? 'Original leg' : design.label;
    originalButton.textContent = next === 'original' ? 'Show cut design' : 'Show original';
    originalButton.setAttribute('aria-pressed', String(next === 'original'));
    cavityButton.textContent = next === 'cavities' ? 'Show solid' : 'Show cavities';
    find('cavities-legend').hidden = next !== 'cavities';
    mode = next;
  }

  originalButton.hidden = false;
  cavityButton.hidden = !cavities;
  if (cavities) setMode('cavities');
  originalButton.addEventListener('click', async () => {
    originalButton.disabled = cavityButton.disabled = true;
    try {
      if (!original) original = await loadMesh(engine, '/parts/lower-leg-v3.stl');
      setMode(mode === 'original' ? 'cut' : 'original');
      error.hidden = true;
    } catch (cause) {
      error.textContent = cause.message;
      error.hidden = false;
    } finally {
      originalButton.disabled = cavityButton.disabled = false;
    }
  });
  cavityButton.addEventListener('click', () => setMode(mode === 'cavities' ? 'cut' : 'cavities'));
}

export async function showSavedDesign(design, viewport, find) {
  find('bore-controls').hidden = true;
  find('volume-measurements').hidden = true;
  find('beam-study').hidden = true;
  find('bore-legend').hidden = true;
  find('saved-design').hidden = Boolean(design.report);
  find('part-title').textContent = design.label;
  find('saved-heading').textContent = 'What this cut changes';
  find('saved-description').textContent = design.goal ?? '';
  const results = design.report ? loadResults(design, find) : showStudyMetrics(design.id, find);
  const path = design.path ?? `/study/${design.file}`;
  const engine = await Module();
  engine.setup();
  const mesh = await loadMesh(engine, path);
  viewport.update(mesh);
  if (design.file) viewport.resetCamera(true);
  const link = find(design.report ? 'download-stl' : 'download-saved');
  link.href = path;
  link.hidden = false;
  if (!design.report) {
    find('saved-volume').textContent = `${(mesh.volume / 1000).toFixed(3)} cm³`;
  }
  await mountComparison(viewport, mesh, engine, design, find);
  find('status').textContent = 'WebGPU active';
  find('status').dataset.state = 'ready';
  await results;
}
