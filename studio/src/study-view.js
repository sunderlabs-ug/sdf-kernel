import { designs } from './study-designs.js';

export function mountDesignPicker(choice) {
  const selected = new URLSearchParams(location.search).get('design');
  for (const [id, design] of Object.entries(designs)) choice.add(new Option(design.label, id));
  choice.value = selected && Object.hasOwn(designs, selected) ? selected : '';
  choice.addEventListener('change', () => {
    const url = new URL(location.pathname, location.href);
    if (choice.value) url.searchParams.set('design', choice.value);
    location.assign(url);
  });
}

export async function showStudyMetrics(id, find) {
  const status = find('saved-status');
  try {
    const response = await fetch('/api/study?design=' + encodeURIComponent(id));
    if (!response.ok) throw new Error(`Study results unavailable (HTTP ${response.status}).`);
    const review = await response.json();
    const design = review.designs.find(item => item.id === id);
    if (design.openingCount !== undefined) {
      find('saved-description').textContent = `${design.openingCount} ${design.openingCount === 1 ? 'opening' : 'openings'}. ${design.goal}`;
    }
    if (design.cavityCount !== undefined) {
      find('saved-description').textContent = `${design.cavityCount} enclosed cavities. ${design.goal}`;
      find('saved-skin').textContent = design.minimumNominalSkinMm.toFixed(2) + ' mm';
      find('saved-skin-row').hidden = false;
    }
    find('saved-mass').textContent = design.massSavedG.toFixed(3) + ' g';
    const decimals = id.startsWith('topology-volumetric-boundary-') ? 4 : 2;
    find('saved-coarse').textContent = design.coarseRetainedPct.toFixed(decimals) + '%';
    find('saved-fine').textContent = design.fineRetainedPct.toFixed(decimals) + '%';
    if (design.fineTorsionRetainedPct !== undefined) {
      find('saved-torsion').textContent = design.fineTorsionRetainedPct.toFixed(2) + '%';
      find('saved-torsion-row').hidden = false;
    }
    const flex = design.heldOutComplianceChangePct;
    find('saved-compliance').textContent = (flex > 0 ? '+' : '') + flex.toFixed(2) + '%';
    const passes = Math.min(design.coarseRetainedPct, design.fineRetainedPct) >= review.floorPct;
    find('saved-decision').textContent = (passes
      ? `Meets the ${review.floorPct}% lateral stiffness target on both meshes.`
      : `Falls below the ${review.floorPct}% lateral stiffness target on at least one mesh.`) +
      ' Compared with the original leg in linear 3D FEA. Flexibility is measured as elastic work under the same simulated loads.';
    find('saved-metrics').hidden = false;
    status.hidden = true;
  } catch (error) {
    status.textContent = error.message;
    status.classList.add('result-error');
  }
}
