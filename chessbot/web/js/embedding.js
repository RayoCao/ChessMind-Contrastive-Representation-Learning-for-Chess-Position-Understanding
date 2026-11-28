/** A small, self-contained 3D scatter plot for the contrastive embedding. */
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const LABEL_COLORS = {
  white_win: 0xefe7d6,
  black_win: 0x8b7dff,
  draw: 0x5a677c,
};

function makeDotTexture() {
  const size = 64;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  const gradient = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  gradient.addColorStop(0, "rgba(255,255,255,1)");
  gradient.addColorStop(0.55, "rgba(255,255,255,0.9)");
  gradient.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, size, size);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

function makeGlowTexture() {
  const size = 128;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  const gradient = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  gradient.addColorStop(0, "rgba(255,255,255,1)");
  gradient.addColorStop(0.25, "rgba(255,255,255,0.45)");
  gradient.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, size, size);
  return new THREE.CanvasTexture(canvas);
}

export class EmbeddingCloud {
  constructor(canvas, container) {
    this.canvas = canvas;
    this.container = container;
    this.points = [];
    this.ready = false;
  }

  setData(points, clusters = []) {
    this.points = Array.isArray(points) ? points : [];
    this.clusters = Array.isArray(clusters) ? clusters : [];
    if (!this.ready) this.init();
    this.rebuild();
  }

  init() {
    const renderer = new THREE.WebGLRenderer({
      canvas: this.canvas,
      antialias: true,
      alpha: true,
      powerPreference: "high-performance",
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setClearColor(0x000000, 0);
    this.renderer = renderer;

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x060a11, 0.16);
    this.scene = scene;

    const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 40);
    camera.position.set(2.3, 1.7, 2.7);
    this.camera = camera;

    const controls = new OrbitControls(camera, this.canvas);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.enablePan = false;
    controls.autoRotate = true;
    controls.autoRotateSpeed = 0.65;
    controls.minDistance = 2.2;
    controls.maxDistance = 7;
    controls.minPolarAngle = 0.35;
    controls.maxPolarAngle = Math.PI - 0.35;
    controls.update();
    this.controls = controls;

    scene.add(new THREE.AmbientLight(0xffffff, 0.6));
    const light = new THREE.PointLight(0x8fe6d8, 18, 12);
    light.position.set(2, 3, 2);
    scene.add(light);

    const grid = new THREE.GridHelper(2.8, 8, 0x1c2a38, 0x121b26);
    grid.position.y = -1.28;
    grid.material.transparent = true;
    grid.material.opacity = 0.6;
    scene.add(grid);

    const ring = new THREE.Mesh(
      new THREE.TorusGeometry(1.55, 0.004, 6, 120),
      new THREE.MeshBasicMaterial({ color: 0x37e0c8, transparent: true, opacity: 0.3 })
    );
    ring.rotation.x = Math.PI / 2;
    ring.position.y = -1.26;
    scene.add(ring);
    this.dotTexture = makeDotTexture();
    this.glowTexture = makeGlowTexture();

    this.pointGroup = new THREE.Group();
    scene.add(this.pointGroup);

    this.clock = new THREE.Clock();
    this.ready = true;
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(this.container);
    this.resize();
    this.animate();
  }

  resize() {
    if (!this.ready) return;
    const rect = this.container.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    this.renderer.setSize(rect.width, rect.height, false);
    this.camera.aspect = rect.width / rect.height;
    this.camera.updateProjectionMatrix();
  }

  rebuild() {
    if (!this.ready) return;
    this.pointGroup.clear();
    if (!this.points.length) return;

    const axes = ["x", "y", "z"];
    const stats = {};
    for (const axis of axes) {
      const values = this.points.map((point) => point[axis] || 0);
      const mean = values.reduce((sum, value) => sum + value, 0) / values.length;
      const variance = values.reduce((sum, value) => sum + (value - mean) ** 2, 0) / values.length;
      stats[axis] = { mean, std: Math.sqrt(variance) || 1 };
    }
    const scale = 1.45;
    const project = (point) => axes.map((axis) => {
      const value = (point[axis] - stats[axis].mean) / (2.2 * stats[axis].std);
      return Math.max(-1.15, Math.min(1.15, value)) * scale;
    });

    const positions = new Float32Array(this.points.length * 3);
    const colors = new Float32Array(this.points.length * 3);
    const color = new THREE.Color();
    this.points.forEach((point, index) => {
      const [x, y, z] = project(point);
      positions[index * 3] = x;
      positions[index * 3 + 1] = y;
      positions[index * 3 + 2] = z;
      color.setHex(LABEL_COLORS[point.label] ?? LABEL_COLORS.draw);
      colors[index * 3] = color.r;
      colors[index * 3 + 1] = color.g;
      colors[index * 3 + 2] = color.b;
    });

    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));

    const material = new THREE.PointsMaterial({
      size: 0.075,
      map: this.dotTexture,
      alphaTest: 0.02,
      vertexColors: true,
      transparent: true,
      opacity: 0.95,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      sizeAttenuation: true,
    });
    const cloud = new THREE.Points(geometry, material);
    this.pointGroup.add(cloud);

    const haloMaterial = new THREE.PointsMaterial({
      size: 0.24,
      map: this.glowTexture,
      vertexColors: true,
      transparent: true,
      opacity: 0.18,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      sizeAttenuation: true,
    });
    this.pointGroup.add(new THREE.Points(geometry.clone(), haloMaterial));

    // Halo around each cluster centroid.
    for (const cluster of this.clusters) {
      if (!cluster.centroid) continue;
      const centroid = {
        x: cluster.centroid[0],
        y: cluster.centroid[1],
        z: cluster.centroid[2],
      };
      const [x, y, z] = project(centroid);
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({
        map: this.glowTexture,
        color: 0xe8c98a,
        transparent: true,
        opacity: 0.55,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      }));
      sprite.position.set(x, y, z);
      sprite.scale.setScalar(0.32);
      this.pointGroup.add(sprite);
      const core = new THREE.Mesh(
        new THREE.SphereGeometry(0.028, 14, 10),
        new THREE.MeshBasicMaterial({ color: 0xf3dcae })
      );
      core.position.copy(sprite.position);
      this.pointGroup.add(core);
    }
  }

  animate = () => {
    if (!this.ready) return;
    this.frame = requestAnimationFrame(this.animate);
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  };

  dispose() {
    if (this.frame) cancelAnimationFrame(this.frame);
    this.resizeObserver?.disconnect();
    this.renderer?.dispose();
  }
}
