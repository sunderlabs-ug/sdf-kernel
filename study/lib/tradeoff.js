import { BORE_STATIONS, DEFAULT_STATION, MAX_DIAMETER, editBore } from './solid.js';
import { assessDesign } from './structure.js';

export const DIAMETER_STEP = 0.5;
export const DESIGN_COUNT = 1 + BORE_STATIONS.length * MAX_DIAMETER / DIAMETER_STEP;

export function tradeoffFront(designs) {
  // Numerical mass differences under one microgram do not break ties.
  const massTolerance = 0.000001;
  return designs.filter(candidate => !designs.some(other => {
    const lighter = other.mass < candidate.mass - massTolerance;
    const stiffer = other.stiffness > candidate.stiffness;
    return other.mass <= candidate.mass + massTolerance &&
      other.stiffness >= candidate.stiffness &&
      (lighter || stiffer);
  })).sort((left, right) => left.mass - right.mass);
}

export function evaluateSweep(Manifold, original, onProgress = () => {}) {
  const source = assessDesign(editBore(Manifold, original, 0, DEFAULT_STATION));
  const designs = [source];
  for (const station of BORE_STATIONS) {
    for (let diameter = DIAMETER_STEP; diameter <= MAX_DIAMETER; diameter += DIAMETER_STEP) {
      const mesh = editBore(Manifold, original, diameter, station);
      designs.push(assessDesign(mesh));
      onProgress(designs.length);
    }
  }
  return { source, designs };
}
