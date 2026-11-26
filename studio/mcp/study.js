import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { z } from 'zod';
import { designs } from '../src/study-designs.js';

export const variants = Object.keys(designs);
const measurements = z.object({
  cavity_count: z.number().int().positive().optional(),
  minimum_nominal_skin_mm: z.number().positive().optional(),
  new_openings: z.number().int().positive().optional(),
  removed_g: z.number().nonnegative(),
  fine_torsion_retained: z.number().positive().optional(),
  holdout_mean_nmm: z.number().positive(),
  static: z.object({
    coarse: z.object({ lateral_stiffness_retained: z.number().positive() }),
    fine: z.object({ lateral_stiffness_retained: z.number().positive() }),
  }),
});

export async function loadStudy() {
  const directory = new URL('../../out/gait-fea/', import.meta.url);
  const reports = await Promise.all([
    'topology-comparison.json', 'topology-advanced.json', 'topology-volumetric-report.json', 'topology-cavity-search.json', 'topology-cavity-boundary.json',
  ].map(name => readFile(new URL(name, directory))));
  const saved = reports.map(bytes => JSON.parse(bytes));
  const cavitySearch = saved[3];
  const holdoutStartMs = z.number().int().positive().parse(saved[0].held_out_block_start_ms);
  if (saved.some(report => report.held_out_block_start_ms !== holdoutStartMs)) {
    throw new Error('Topology reports use different held-out gait blocks.');
  }
  const records = Object.assign({}, ...saved.map(report => report.models));
  const models = Object.fromEntries(variants.map(id => [id, measurements.parse(records[id])]));
  const assets = new Map();
  const hash = createHash('sha256');
  for (const bytes of reports) hash.update(bytes);
  for (const file of Object.values(designs).flatMap(design => [design.file, design.cavitiesFile]).filter(Boolean)) {
    const bytes = await readFile(new URL(file, directory));
    if (bytes.length < 84 || bytes.length !== 84 + bytes.readUInt32LE(80) * 50) {
      throw new Error(`Invalid saved STL ${file}.`);
    }
    const id = variants.find(name => designs[name].file === file);
    const expectedHash = id === 'topology-volumetric-optimized'
      ? cavitySearch.selection.cutStlSha256 : records[id]?.stl_sha256;
    if (expectedHash && createHash('sha256').update(bytes).digest('hex') !== expectedHash) {
      throw new Error('The selected cavity STL differs from the analyzed solid.');
    }
    assets.set(`/study/${file}`, bytes);
    hash.update(bytes);
  }
  return {
    assets,
    revision: hash.digest('hex').slice(0, 12),
    models,
    holdoutStartMs,
  };
}

export function review(study, variant, studioURL) {
  const models = variants.map(id => {
    const model = study.models[id];
    return {
      id,
      label: designs[id].label,
      goal: designs[id].goal,
      ...(model.cavity_count !== undefined && {
        cavityCount: model.cavity_count, minimumNominalSkinMm: model.minimum_nominal_skin_mm,
      }),
      ...(model.new_openings !== undefined && { openingCount: model.new_openings }),
      ...(model.fine_torsion_retained !== undefined && {
        fineTorsionRetainedPct: 100 * model.fine_torsion_retained,
      }),
      massSavedG: model.removed_g,
      coarseRetainedPct: 100 * model.static.coarse.lateral_stiffness_retained,
      fineRetainedPct: 100 * model.static.fine.lateral_stiffness_retained,
      heldOutComplianceChangePct: 100 * (model.holdout_mean_nmm / study.models.source.holdout_mean_nmm - 1),
      studioURL: new URL(`?design=${id}`, studioURL).href,
    };
  });
  return {
    revision: study.revision,
    selected: variant,
    floorPct: 99.5,
    holdoutStartMs: study.holdoutStartMs,
    studyType: 'Linear 3D FEA using simulated Solo12 gait loads',
    designs: models,
  };
}
