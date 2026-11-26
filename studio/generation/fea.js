import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

const run = promisify(execFile);
const python = fileURLToPath(new URL('../../.venv-gait/bin/python', import.meta.url));
const script = fileURLToPath(new URL('../../study/job_fea.py', import.meta.url));
const solverTimeoutMs = 220_000;
export const paymentTimeoutSeconds = 300;

export async function analyzeJob(directory, station, stl) {
  const output = join(directory, 'fea.json');
  await run(python, [script, join(directory, 'part.stl'), output, '--station', String(station)], {
    timeout: solverTimeoutMs,
    env: { ...process.env, OPENBLAS_NUM_THREADS: '1', VECLIB_MAXIMUM_THREADS: '1' },
  });
  const report = JSON.parse(await readFile(output, 'utf8'));
  if (report.stlSha256 !== createHash('sha256').update(stl).digest('hex')) {
    throw new Error('FEA report does not match the generated STL.');
  }
  return report;
}
