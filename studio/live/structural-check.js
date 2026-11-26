import { execFile } from 'node:child_process';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { promisify } from 'node:util';

const run = promisify(execFile);

export async function structuralCheck(root, source, candidate) {
  const directory = await mkdtemp(join(tmpdir(), 'sunderlabs-live-'));
  try {
    const originalPath = join(directory, 'source.stl');
    const editedPath = join(directory, 'candidate.stl');
    await Promise.all([writeFile(originalPath, source), writeFile(editedPath, candidate)]);
    const { stdout } = await run(join(root, '.venv-gait/bin/python'), [
      join(root, 'study/solve_live.py'), originalPath, editedPath,
    ], {
      env: { ...process.env, OPENBLAS_NUM_THREADS: '1', OMP_NUM_THREADS: '1', VECLIB_MAXIMUM_THREADS: '1' },
      timeout: 120_000,
    });
    return JSON.parse(stdout);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
}
