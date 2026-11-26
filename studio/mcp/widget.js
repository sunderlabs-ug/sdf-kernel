import { App, applyDocumentTheme, applyHostStyleVariables } from '@modelcontextprotocol/ext-apps';
import { mountGeneration } from './widget-generation.js';

const app = new App({ name: 'Sunderlabs Part Studio', version: '0.1.0' });
const choice = document.querySelector('#design-choice');
const status = document.querySelector('#status');
const studio = document.querySelector('#open-studio');
let selected;
const generation = mountGeneration(app);

function show(result) {
  const review = result.structuredContent;
  const design = review?.designs?.find(item => item.id === review.selected);
  if (result.isError || !design) throw new Error(result.content?.[0]?.text ?? 'The study result is invalid.');
  if (!choice.options.length) {
    for (const item of review.designs) choice.add(new Option(item.label, item.id));
  }
  document.querySelector('#review-controls').hidden = false;
  selected = design;
  choice.value = design.id;
  const openings = design.openingCount === undefined ? '' :
    `${design.openingCount} ${design.openingCount === 1 ? 'opening' : 'openings'}. `;
  document.querySelector('#design-goal').textContent = (design.cavityCount === undefined ? openings : `${design.cavityCount} enclosed cavities. `) + design.goal;
  const torsion = design.fineTorsionRetainedPct;
  document.querySelector('#torsion-row').hidden = torsion === undefined;
  if (torsion !== undefined) document.querySelector('#torsion').textContent = torsion.toFixed(2) + '%';
  document.querySelector('#mass').textContent = design.massSavedG.toFixed(3) + ' g';
  const decimals = design.id.startsWith('topology-volumetric-boundary-') ? 4 : 2;
  document.querySelector('#coarse').textContent = design.coarseRetainedPct.toFixed(decimals) + '%';
  document.querySelector('#fine').textContent = design.fineRetainedPct.toFixed(decimals) + '%';
  const compliance = design.heldOutComplianceChangePct;
  document.querySelector('#holdout').textContent = (compliance > 0 ? '+' : '') + compliance.toFixed(2) + '%';
  const passes = Math.min(design.coarseRetainedPct, design.fineRetainedPct) >= review.floorPct;
  document.querySelector('#floor').textContent = passes
    ? `Meets the ${review.floorPct}% stiffness floor at both mesh sizes.`
    : `Falls below the ${review.floorPct}% stiffness floor on at least one mesh.`;
  document.querySelector('#provenance').textContent =
    `Linear 3D FEA with simulated loads. Compared with the original leg. Held-out gait block starts at ${review.holdoutStartMs} ms. Study ${review.revision}.`;
  document.querySelector('#measurements').hidden = false;
  status.textContent = '';
}

function showError(error) {
  status.textContent = error.message;
}

function applyContext(context) {
  if (context?.theme) applyDocumentTheme(context.theme);
  if (context?.styles?.variables) applyHostStyleVariables(context.styles.variables);
}

app.onhostcontextchanged = applyContext;
app.ontoolresult = result => {
  try {
    if (result.structuredContent?.generation) {
      generation.show(result.structuredContent.generation);
      status.textContent = '';
    } else {
      show(result);
      choice.disabled = false;
    }
  } catch (error) {
    showError(error);
  }
};

choice.addEventListener('change', async () => {
  choice.disabled = studio.disabled = true;
  status.textContent = 'Loading design…';
  try {
    show(await app.callServerTool({
      name: 'select_solo12_design',
      arguments: { variant: choice.value },
    }));
  } catch (error) {
    choice.value = selected.id;
    showError(error);
  } finally {
    choice.disabled = studio.disabled = false;
  }
});

studio.addEventListener('click', async () => {
  try {
    const result = await app.openLink({ url: selected.studioURL });
    if (result.isError) throw new Error('The host could not open Part Studio.');
  } catch (error) {
    status.textContent = error.message + ' Open ' + selected.studioURL;
  }
});

try {
  await app.connect();
  generation.enable();
  applyContext(app.getHostContext());
} catch (error) {
  showError(error);
}
