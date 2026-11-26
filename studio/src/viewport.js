import {
  AmbientLight, BufferAttribute, BufferGeometry, Color, DirectionalLight, GridHelper,
  Group, Mesh, MeshBasicMaterial, MeshStandardMaterial, PerspectiveCamera, Scene, Vector3, WebGPURenderer,
} from 'three/webgpu';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

export async function createViewport(container) {
  if (!navigator.gpu) throw new Error('This prototype requires a browser with WebGPU enabled.');
  const renderer = new WebGPURenderer({ antialias: true, alpha: true });
  await renderer.init();
  if (!renderer.backend.isWebGPUBackend) {
    renderer.dispose();
    throw new Error('The browser could not initialize a WebGPU device.');
  }
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setClearColor(0x000000, 0);
  renderer.domElement.setAttribute('aria-label', 'Interactive 3D model of the Solo lower leg');
  renderer.domElement.setAttribute('role', 'img');
  container.append(renderer.domElement);

  const scene = new Scene();
  const camera = new PerspectiveCamera(37, 1, 0.5, 2000);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.minDistance = 95;
  controls.maxDistance = 590;

  const grid = new GridHelper(760, 38, 0x888888, 0x888888);
  grid.position.y = -21;
  grid.material.transparent = true;
  grid.material.opacity = 0.25;
  scene.add(grid);

  scene.add(new AmbientLight(0xffffff, 2.1));
  for (const [color, intensity, position] of [
    [0xffffff, 3.0, [-95, 150, 85]],
    [0xffffff, 1.2, [100, 60, -100]],
  ]) {
    const light = new DirectionalLight(color, intensity);
    light.position.set(...position);
    scene.add(light);
  }

  const basis = new Group();
  basis.rotation.y = -0.37;
  scene.add(basis);
  const materials = [
    new MeshStandardMaterial({ color: new Color('#9d9da4'), roughness: 0.42, metalness: 0.47 }),
    new MeshStandardMaterial({ color: new Color('#67d4e8'), roughness: 0.58, metalness: 0.15 }),
  ];
  const part = new Mesh(new BufferGeometry(), materials);
  part.rotation.x = -Math.PI / 2;
  part.position.set(-80, 3, 0);
  basis.add(part);

  const ghost = new MeshBasicMaterial({ color: '#71717a', transparent: true, opacity: 0.23, depthWrite: false });
  const removed = new Mesh(new BufferGeometry(), materials[1]);
  removed.rotation.copy(part.rotation);
  removed.position.copy(part.position);
  removed.visible = false;
  basis.add(removed);

  function updateMesh(target, { positions, indices, groups, normals }) {
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new BufferAttribute(positions, 3));
    if (indices) geometry.setIndex(new BufferAttribute(indices, 1));
    if (normals) geometry.setAttribute('normal', new BufferAttribute(normals, 3));
    else geometry.computeVertexNormals();
    for (const { start, count, material } of groups) geometry.addGroup(start, count, material);
    target.geometry.dispose();
    target.geometry = geometry;
  }

  function draw() {
    renderer.render(scene, camera);
  }
  controls.addEventListener('change', draw);

  function resetCamera(showWeb = false) {
    const direction = (showWeb ? new Vector3(0, 1, 0.15) : new Vector3(-0.14, 0.73, 0.66)).normalize();
    camera.position.copy(direction.multiplyScalar(280));
    controls.target.set(0, 0, 0);
    controls.update();
    draw();
  }

  function resize() {
    const { clientWidth: width, clientHeight: height } = container;
    if (!width || !height) return;
    camera.aspect = width / height;
    const halfFov = Math.tan(37 * Math.PI / 360) * Math.max(1, 1.2 / camera.aspect);
    camera.fov = Math.atan(halfFov) * 360 / Math.PI;
    camera.updateProjectionMatrix();
    renderer.setSize(width, height);
    draw();
  }

  new ResizeObserver(resize).observe(container);
  resize();
  resetCamera();

  return {
    resetCamera,
    update(mesh, cavities) {
      updateMesh(part, mesh);
      removed.visible = Boolean(cavities);
      part.material = cavities ? ghost : materials;
      if (cavities) updateMesh(removed, cavities);
      draw();
    },
  };
}
