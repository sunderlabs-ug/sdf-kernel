import { readFile } from 'node:fs/promises';
import Module from 'manifold-3d';
import { z } from 'zod';
import { BORE_STATIONS, MAX_DIAMETER, editBore, readSourceSTL } from '../src/solid.js';
import { assessDesign, FIXTURE, PA12, SECTION_STEP } from '../src/structure.js';
import { encodeSTL } from './stl.js';

export const inputSchema = z.strictObject({
  diameterMm: z.number().min(0.5).max(MAX_DIAMETER).multipleOf(0.5),
  stationMm: z.literal(BORE_STATIONS),
});

let sourcePromise;
async function loadSource() {
  const [engine, bytes] = await Promise.all([
    Module(), readFile(new URL('../public/parts/lower-leg-v3.stl', import.meta.url)),
  ]);
  engine.setup();
  const original = new engine.Manifold(new engine.Mesh(readSourceSTL(Uint8Array.from(bytes).buffer)));
  try {
    return {
      engine, original,
      reference: assessDesign(editBore(engine.Manifold, original, 0)),
    };
  } catch (error) {
    original.delete();
    throw error;
  }
}

export async function generateGeometry(input) {
  const start = performance.now();
  const { engine, original, reference } = await (sourcePromise ??= loadSource());
  const mesh = editBore(engine.Manifold, original, input.diameterMm, input.stationMm);
  const result = assessDesign(mesh);
  const stl = encodeSTL(mesh.positions, mesh.indices, 'Sunderlabs Solo12 bore, dimensions in mm');
  const report = {
    input,
    screening: {
      method: 'Linear PA12 section-beam bending',
      fixture: { clampXmm: FIXTURE.clampX, loadXmm: FIXTURE.loadX, loadDirection: 'CAD +Z', forceN: FIXTURE.force },
      modulusMPa: PA12.modulus,
      sectionStepMm: SECTION_STEP,
      massG: result.mass,
      massSavedG: reference.mass - result.mass,
      stiffnessNPerMm: result.stiffness,
      stiffnessRetainedPct: 100 * result.stiffness / reference.stiffness,
      tipDeflectionMm: result.deflection,
    },
    volumeMm3: mesh.volume,
    triangleCount: mesh.indices.length / 3,
    generationMs: performance.now() - start,
  };
  return { report, stl };
}
