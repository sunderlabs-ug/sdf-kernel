import { randomUUID } from 'node:crypto';
import { mkdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { generateGeometry } from './geometry.js';
import { analyzeJob } from './fea.js';

const out = fileURLToPath(new URL('../../out/generations/', import.meta.url));

export async function prepareJob(input, { directory = out, id = randomUUID(), withFea = false, store } = {}) {
  await mkdir(directory, { recursive: true });
  const staging = join(directory, '.pending-' + id);
  if (store) await store.claim(id, input);
  let created = false;
  let written = false;
  try {
    await mkdir(staging);
    created = true;
    const generated = await generateGeometry(input);
    const report = { id, ...generated.report };
    await writeFile(join(staging, 'part.stl'), generated.stl);
    if (withFea) report.fea = await analyzeJob(staging, input.stationMm, generated.stl);
    if (store) await store.stage(id, report, generated.stl);
    else await writeFile(join(staging, 'report.json'), JSON.stringify(report, null, 2));
    written = true;
    return {
      report,
      async publish(payment) {
        if (store) return store.publish(id, payment);
        if (payment) await writeFile(join(staging, 'payment.json'), JSON.stringify(payment, null, 2));
        await rename(staging, join(directory, id));
      },
    };
  } catch (error) {
    if (store) await store.release(id);
    throw error;
  } finally {
    if (created && (store || !written)) await rm(staging, { recursive: true, force: true });
  }
}

export function describeJob(report, origin) {
  const jobURL = new URL('/api/generations/' + report.id, origin);
  return {
    ...report,
    reportURL: jobURL.href,
    stlURL: jobURL.href + '/part.stl',
    studioURL: new URL('/?job=' + report.id, origin).href,
  };
}

export function readJob(id, file, directory = out) {
  return readFile(join(directory, id, file));
}
