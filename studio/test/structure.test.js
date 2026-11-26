import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import Module from 'manifold-3d';
import { BORE_STATIONS, editBore, readSourceSTL } from '../src/solid.js';
import { sectionMoments } from '../src/sections.js';
import { assessDesign, bendingResponse } from '../src/structure.js';
import { DESIGN_COUNT, evaluateSweep, tradeoffFront } from '../src/tradeoff.js';

const engine = await Module();
engine.setup();

test('translated rectangular cantilever matches exact section properties and deflection', () => {
  const prism = engine.Manifold.cube([120, 8, 4]);
  const moved = prism.translate([0, -3, 7]);
  try {
    const mesh = moved.getMesh();
    const surface = { positions: mesh.vertProperties, indices: mesh.triVerts };
    const [section] = sectionMoments(surface, [51.7]);
    const inertia = 8 * 4 ** 3 / 12;
    assert.ok(Math.abs(section.area - 32) < 1e-12);
    assert.ok(Math.abs(section.iyy - inertia) < 1e-11);
    assert.ok(Math.abs(section.iyz) < 1e-11);
    const elasticModulus = 2000;
    const fixture = { clampX: 0, loadX: 120, force: 2 };
    const analytical = fixture.force * 120 ** 3 / (3 * elasticModulus * inertia);
    const model = bendingResponse(surface, fixture, elasticModulus);
    assert.ok(Math.abs(model.deflection / analytical - 1) < 1e-12);
    assert.ok(Math.abs(model.stiffness * analytical / fixture.force - 1) < 1e-12);
  } finally {
    moved.delete();
    prism.delete();
  }
});

test('the Solo sweep keeps its 99.5% stiffness choice with finer section integration', async (t) => {
  const bytes = await readFile(new URL('../public/parts/lower-leg-v3.stl', import.meta.url));
  const part = new engine.Manifold(new engine.Mesh(readSourceSTL(new Uint8Array(bytes).buffer)));
  try {
    const { source, designs } = evaluateSweep(engine.Manifold, part);
    assert.equal(designs.length, DESIGN_COUNT);
    assert.equal(DESIGN_COUNT, 61);
    assert.deepEqual([...new Set(designs.map(design => design.station))].sort(), BORE_STATIONS);
    assert.ok(designs.every(design => design.mass <= source.mass && design.stiffness <= source.stiffness));
    const fine = designs.map(({ station, diameter }) => {
      return assessDesign(editBore(engine.Manifold, part, diameter, station), 0.125);
    });
    const maxChange = Math.max(...designs.map(({ stiffness }, i) => Math.abs(stiffness / fine[i].stiffness - 1)));
    assert.ok(maxChange < 0.00002, `Refinement changed stiffness by ${(100 * maxChange).toFixed(5)}%`);

    const front = tradeoffFront(designs);
    assert.ok(front.length > 1 && front.length < designs.length);
    assert.ok(front.every((design, i) => !i || design.stiffness > front[i - 1].stiffness));
    const choose = results => tradeoffFront(results).find(design => design.stiffness >= 0.995 * results[0].stiffness);
    const coarseChoice = choose(designs);
    const fineChoice = choose(fine);
    assert.equal(coarseChoice.station, 44);
    assert.equal(coarseChoice.station, fineChoice.station);
    assert.equal(coarseChoice.diameter, fineChoice.diameter);
    t.diagnostic(JSON.stringify({ source, frontier: front.length, lightest: front[0], coarseChoice, maxChange }));
  } finally {
    part.delete();
  }
});
