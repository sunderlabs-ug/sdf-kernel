const number = (value, unit, decimals = 2) => `${value.toFixed(decimals)}${unit === '%' ? '' : ' '}${unit}`;
const percentChange = value => (value > 0 ? '+' : '') + number(value, '%');

function element(tag, text) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  return node;
}

function metrics(rows) {
  const list = element('dl');
  for (const [label, value] of rows) {
    const row = element('div');
    row.append(element('dt', label), element('dd', value));
    list.append(row);
  }
  return list;
}

function beamResults({ screening }) {
  const section = element('section');
  section.className = 'result-section';
  section.append(element('h3', 'Linear beam screen'), metrics([
    ['Stiffness retained', number(screening.stiffnessRetainedPct, '%')],
    ['Bending stiffness', number(screening.stiffnessNPerMm, 'N/mm', 5)],
    ['Tip deflection', number(screening.tipDeflectionMm, 'mm', 3)],
  ]));
  const { fixture, modulusMPa } = screening;
  const note = element('p', `PA12 · ${modulusMPa} MPa modulus · fixed at CAD X = ${fixture.clampXmm} mm · ${fixture.forceN} N along +Z at X = ${fixture.loadXmm} mm.`);
  note.className = 'study-detail';
  section.append(note);
  return section;
}

function feaResults(fea) {
  const section = element('section');
  section.className = 'result-section';
  const meshes = [fea.meshes.coarse, fea.meshes.fine];
  const table = element('table');
  table.setAttribute('aria-label', 'Gait FEA by mesh resolution');
  const header = table.createTHead().insertRow();
  header.append(element('th', 'Measure'));
  for (const mesh of meshes) {
    const cell = element('th', number(mesh.voxelSizeMm, 'mm'));
    cell.scope = 'col';
    header.append(cell);
  }
  const rows = [
    ['Lateral stiffness retained', mesh => number(mesh.lateralStiffnessRetainedPct, '%')],
    ['Mean gait work change', mesh => percentChange(mesh.meanGaitWorkChangePct)],
    ['Foot deflection¹', mesh => number(mesh.result.cases.peak_out_of_plane_bending.foot_displacement_mm, 'mm')],
    ['Bore stress P99¹', mesh => number(mesh.result.cases.peak_out_of_plane_bending.bore_region_stress_p99_mpa, 'MPa')],
  ];
  const body = table.createTBody();
  for (const [label, value] of rows) {
    const row = body.insertRow();
    const heading = element('th', label);
    heading.scope = 'row';
    row.append(heading, ...meshes.map(mesh => element('td', value(mesh))));
  }
  const note = element('p', '¹ At peak out-of-plane bending. P99 is the 99th percentile of stress around the bore.');
  note.className = 'study-detail';
  const assumptions = element('p', 'Linear elasticity under the fixed simulated Solo12 trot. Stiffness and work are compared with the original leg.');
  assumptions.className = 'study-detail';
  section.append(element('h3', '3D gait analysis'), table, assumptions, note);
  return section;
}

export async function loadResults(design, find) {
  const status = find('results-status');
  find('job-results').hidden = false;

  try {
    const response = await fetch(design.report);
    if (!response.ok) throw new Error(`Analysis unavailable (HTTP ${response.status}).`);
    const report = await response.json();
    if (!report.input || !report.screening) throw new Error('Analysis report is incomplete.');
    const { input, screening, fea } = report;
    find('results-parameter').textContent = `${input.diameterMm} mm bore · CAD X = ${input.stationMm} mm`;
    const data = find('results-data');
    const geometry = metrics([
      ['Material volume', number(report.volumeMm3 / 1000, 'cm³', 3)],
      ['Mass saved', number(screening.massSavedG, 'g', 3)],
    ]);
    if (fea) {
      const beam = element('details');
      beam.append(element('summary', 'Linear beam screen'), beamResults(report));
      data.replaceChildren(feaResults(fea), geometry, beam);
    } else {
      data.replaceChildren(geometry, beamResults(report));
    }
    find('generated-report').href = design.report;
    find('generated-report').hidden = false;
    status.hidden = true;
  } catch (error) {
    status.textContent = error.message;
    status.classList.add('result-error');
  }
}
