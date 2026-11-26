import { spawn } from 'node:child_process';

export async function openMetal(root) {
  const child = spawn(`${root}/out/live-engine`, [`${root}/metal/sdf.metal`, `${root}/out`], {
    stdio: ['pipe', 'pipe', 'inherit'],
  });
  child.stdin.on('error', () => {});
  const stream = child.stdout[Symbol.asyncIterator]();
  let pending = Buffer.alloc(0);
  async function next() {
    const result = await stream.next();
    if (result.done) throw new Error('Metal process stopped.');
    return result.value;
  }
  async function line() {
    const chunks = [];
    for (;;) {
      const end = pending.indexOf(10);
      if (end >= 0) {
        chunks.push(pending.subarray(0, end));
        pending = pending.subarray(end + 1);
        return Buffer.concat(chunks).toString('utf8');
      }
      chunks.push(pending);
      pending = await next();
    }
  }
  async function bytes(size) {
    const chunks = [];
    let remaining = size;
    while (remaining > 0) {
      if (!pending.length) pending = await next();
      const count = Math.min(remaining, pending.length);
      chunks.push(pending.subarray(0, count));
      pending = pending.subarray(count);
      remaining -= count;
    }
    return Buffer.concat(chunks, size);
  }
  const failed = new Promise((_, reject) => child.once('error', reject));
  if (await Promise.race([line(), failed]) !== 'ready') throw new Error('Metal startup failed.');
  let tail = Promise.resolve();
  return {
    close: () => child.kill(),
    edit(step, mode) {
      const result = tail.then(async () => {
        child.stdin.write(`${step} ${mode}\n`);
        const metrics = JSON.parse(await line());
        if (metrics.error) throw new Error(metrics.error);
        return { metrics, stl: await bytes(metrics.bytes) };
      });
      tail = result.catch(() => {});
      return result;
    },
  };
}
