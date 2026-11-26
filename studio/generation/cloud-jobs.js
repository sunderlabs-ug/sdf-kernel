import { Storage } from '@google-cloud/storage';

export function cloudJobs(bucketName) {
  const bucket = new Storage().bucket(bucketName);
  const file = (id, name) => bucket.file('jobs/' + id + '/' + name);
  async function download(id, name) {
    try {
      const [bytes] = await file(id, name).download();
      return bytes;
    } catch (error) {
      if (error.code === 404) error.code = 'ENOENT';
      throw error;
    }
  }
  function save(id, name, data, options) {
    return file(id, name).save(data, { resumable: false, ...options });
  }
  return {
    async claim(id, input) {
      try {
        await save(id, 'claim.json', JSON.stringify(input), { preconditionOpts: { ifGenerationMatch: 0 } });
      } catch (error) {
        if (error.code === 412) error.code = 'EEXIST';
        throw error;
      }
    },
    release: id => file(id, 'claim.json').delete(),
    async stage(id, report, stl) {
      const results = await Promise.allSettled([
        save(id, 'report.json', JSON.stringify(report)),
        save(id, 'part.stl', stl),
      ]);
      const failure = results.find(result => result.status === 'rejected');
      if (failure) throw failure.reason;
    },
    publish: (id, receipt) => save(id, 'payment.json', JSON.stringify(receipt),
      { preconditionOpts: { ifGenerationMatch: 0 } }),
    async read(id, name) {
      const receipt = await download(id, 'payment.json');
      return name === 'payment.json' ? receipt : download(id, name);
    },
  };
}
