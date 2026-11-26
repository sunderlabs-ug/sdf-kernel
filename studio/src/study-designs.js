export const designs = Object.freeze({
  source: { label: 'Original leg', diameter: 0, station: 36, goal: 'Reference geometry for mass and stiffness.' },
  candidate: { label: 'Round bore', diameter: 8.5, station: 44, goal: 'A single round hole gives the topology search a simple benchmark.' },
  topology: { label: 'Two openings', file: 'solo12-gait-topology.stl', goal: 'Remove material where it contributes least to stiffness under the simulated trot.' },
  'topology-matched': { label: 'Mass-matched slot', file: 'solo12-gait-topology-matched.stl', goal: 'Save about as much mass as the round bore while keeping the leg stiffer under the simulated trot.' },
  'topology-trimmed': { label: 'Keep 99.5% stiffness', file: 'solo12-gait-topology-trimmed.stl', goal: 'Save mass while retaining at least 99.5% of the original lateral stiffness on both meshes.' },
  'topology-gait': {
    label: 'Budget cut · less flex in a trot', file: 'solo12-gait-topology-gait.stl',
    goal: 'Target 0.32 g of removal and keep the leg as stiff as possible across the simulated trot.',
  },
  'topology-torsion': {
    label: 'Budget cut · resist twisting', file: 'solo12-gait-topology-torsion.stl',
    goal: 'Target the same 0.32 g removal and favor cuts that preserve resistance to twisting.',
  },
  'topology-organic': {
    label: 'Rounded web · diagonal ribs', file: 'solo12-gait-topology-organic.stl',
    goal: 'Keep diagonal ribs, then remove low-contribution web material and round the cutouts.',
  },
  'topology-volumetric': {
    label: '3D organic cavities', file: 'solo12-gait-topology-volumetric.stl',
    cavitiesFile: 'solo12-gait-topology-volumetric-cavities.stl',
    goal: 'Remove low-contribution material from inside the web. Smooth branches vary in depth, and both faces stay intact.',
  },
  'topology-volumetric-optimized': {
    label: 'Larger 3D organic cavities', file: 'solo12-gait-topology-volumetric-optimized.stl',
    cavitiesFile: 'solo12-gait-topology-volumetric-optimized-cavities.stl',
    goal: 'Widen and deepen the enclosed cavities while keeping at least 99.5% lateral stiffness on both meshes.',
  },
  'topology-volumetric-boundary-pass': {
    label: '99.5% limit · passing cavity', file: 'solo12-gait-topology-volumetric-boundary-pass.stl',
    cavitiesFile: 'solo12-gait-topology-volumetric-boundary-pass-cavities.stl',
    goal: 'Lightest measured cavity in this width sweep that clears the 99.5% target on both meshes.',
  },
  'topology-volumetric-boundary-fail': {
    label: '99.5% limit · wider cavity', file: 'solo12-gait-topology-volumetric-boundary-fail.stl',
    cavitiesFile: 'solo12-gait-topology-volumetric-boundary-fail-cavities.stl',
    goal: 'The next wider cavity saves more mass and falls below the target on at least one mesh.',
  },
});

export function readStudyDesign(search) {
  const id = new URLSearchParams(search).get('design');
  if (id === null) return undefined;
  if (!Object.hasOwn(designs, id)) throw new Error('Unknown saved Solo12 design.');
  return { id, ...designs[id] };
}

export const jobIdPattern = '[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}';
const jobId = new RegExp('^' + jobIdPattern + '$');

export function readGeneratedDesign(search) {
  const id = new URLSearchParams(search).get('job');
  if (id === null) return;
  if (!jobId.test(id)) throw new Error('Invalid generation ID.');
  return {
    label: 'Generated Solo12 bore',
    path: '/api/generations/' + id + '/part.stl',
    report: '/api/generations/' + id,
  };
}
