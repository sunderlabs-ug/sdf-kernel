import { sectionMoments } from './sections.js';

// Screening fixture in CAD coordinates, independent of the installed robot.
export const FIXTURE = Object.freeze({ clampX: 0, loadX: 160, force: 1 });
export const PA12 = Object.freeze({ modulus: 1650, gramsPerCubicMm: 0.00093 });
export const SECTION_STEP = 0.5;

export function bendingResponse(mesh, fixture = FIXTURE, modulus = PA12.modulus, step = SECTION_STEP) {
  const { clampX, loadX, force } = fixture;
  const length = loadX - clampX;
  if (![clampX, loadX, force, modulus, step].every(Number.isFinite) ||
      !(length > 0 && force > 0 && modulus > 0 && step > 0)) {
    throw new Error('The bending fixture requires a positive span, load, modulus and integration step.');
  }
  const elements = Math.ceil(length / step);
  const width = length / elements;
  const offset = width / (2 * Math.sqrt(3));
  const planes = new Float64Array(2 * elements);
  for (let i = 0; i < elements; i++) {
    const midpoint = clampX + (i + 0.5) * width;
    planes[2 * i] = midpoint - offset;
    planes[2 * i + 1] = midpoint + offset;
  }

  // Unit-load flexibility ∫ m(x)² / (E I_eff(x)) dx. I_eff includes
  // coupling between the two bending axes for a non-principal section.
  let flexibility = 0;
  for (const { x, iyy, izz, iyz } of sectionMoments(mesh, planes)) {
    const effectiveIyy = iyy - iyz ** 2 / izz;
    flexibility += (loadX - x) ** 2 / (modulus * effectiveIyy);
  }
  flexibility *= width / 2;
  return { stiffness: 1 / flexibility, deflection: force * flexibility };
}

export function assessDesign(mesh, step = SECTION_STEP) {
  return {
    diameter: mesh.diameter,
    station: mesh.station,
    mass: mesh.volume * PA12.gramsPerCubicMm,
    ...bendingResponse(mesh, FIXTURE, PA12.modulus, step),
  };
}
