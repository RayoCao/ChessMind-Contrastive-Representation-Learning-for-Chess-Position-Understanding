/**
 * Procedural Staunton chess set for ChessMind.
 *
 * Every piece is generated from a lathe profile (plus small primitives for the
 * crowns, crenellations and the knight's head), so the whole set ships without
 * a single binary model. Geometries are built once and shared by all instances.
 */
import * as THREE from "three";

/* -------------------------------------------------------------------------- */
/* Materials                                                                  */
/* -------------------------------------------------------------------------- */
export function createMaterials() {
  // Ivory pieces: warm polished bone china. The old roughness 0.42 + sheen 0.35
  // put a powdery film over the surface; lower roughness and a stronger clearcoat
  // give the soft glaze instead.
  const ivory = new THREE.MeshPhysicalMaterial({
    color: 0xe7d5b4,
    roughness: 0.26,
    metalness: 0.02,
    clearcoat: 0.72,
    clearcoatRoughness: 0.18,
    sheen: 0.18,
    sheenColor: new THREE.Color(0xfff3d8),
    sheenRoughness: 0.8,
    envMapIntensity: 0.7,
  });

  // Black pieces: obsidian. Deep, wet, with a sharp highlight.
  const obsidian = new THREE.MeshPhysicalMaterial({
    color: 0x121820,
    roughness: 0.24,
    metalness: 0.28,
    clearcoat: 1.0,
    clearcoatRoughness: 0.1,
    sheen: 0.14,
    sheenColor: new THREE.Color(0x8ea6c6),
    envMapIntensity: 0.95,
  });

  const gold = new THREE.MeshStandardMaterial({
    color: 0xbf9552,
    roughness: 0.22,
    metalness: 1.0,
    envMapIntensity: 1.6,
  });

  const eye = new THREE.MeshStandardMaterial({
    color: 0x11151c,
    roughness: 0.2,
    metalness: 0.6,
  });

  return { ivory, obsidian, gold, eye, contact: contactShadowMaterial() };
}

function contactShadowMaterial() {
  const size = 128;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  const gradient = ctx.createRadialGradient(size / 2, size / 2, 4, size / 2, size / 2, size / 2);
  gradient.addColorStop(0, "rgba(0,0,0,0.74)");
  gradient.addColorStop(0.42, "rgba(0,0,0,0.42)");
  gradient.addColorStop(0.75, "rgba(0,0,0,0.1)");
  gradient.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, size, size);
  const texture = new THREE.CanvasTexture(canvas);
  return new THREE.MeshBasicMaterial({
    map: texture,
    transparent: true,
    depthWrite: false,
    polygonOffset: true,
    polygonOffsetFactor: -2,
  });
}

/* -------------------------------------------------------------------------- */
/* Lathe profiles (radius, height in square units)                            */
/* -------------------------------------------------------------------------- */
const PAWN = [
  [0, 0], [0.3, 0], [0.305, 0.022], [0.288, 0.046], [0.24, 0.066],
  [0.19, 0.082], [0.152, 0.104], [0.132, 0.142], [0.118, 0.192],
  [0.118, 0.242], [0.15, 0.266], [0.176, 0.28], [0.176, 0.298],
  [0.132, 0.314], [0.112, 0.332], [0.118, 0.362], [0.15, 0.4],
  [0.161, 0.44], [0.14, 0.482], [0.09, 0.516], [0.036, 0.531], [0, 0.536],
];

const ROOK = [
  [0, 0], [0.32, 0], [0.325, 0.024], [0.306, 0.05], [0.252, 0.074],
  [0.212, 0.09], [0.19, 0.128], [0.185, 0.32], [0.2, 0.358], [0.242, 0.39],
  [0.236, 0.418], [0.192, 0.44], [0.172, 0.468], [0.172, 0.522],
  [0.238, 0.55], [0.246, 0.578], [0.222, 0.6], [0.152, 0.606], [0, 0.61],
];

const BISHOP = [
  [0, 0], [0.315, 0], [0.32, 0.024], [0.3, 0.05], [0.242, 0.074],
  [0.194, 0.094], [0.158, 0.14], [0.138, 0.24], [0.132, 0.34],
  [0.158, 0.38], [0.188, 0.4], [0.182, 0.424], [0.142, 0.44],
  [0.126, 0.48], [0.15, 0.52], [0.186, 0.55], [0.19, 0.58],
  [0.16, 0.602], [0.1, 0.622], [0.056, 0.65], [0.042, 0.68],
  [0.058, 0.71], [0.09, 0.734], [0.062, 0.758], [0, 0.772],
];

const QUEEN = [
  [0, 0], [0.33, 0], [0.335, 0.024], [0.315, 0.05], [0.258, 0.078],
  [0.212, 0.098], [0.176, 0.148], [0.156, 0.258], [0.164, 0.4],
  [0.192, 0.462], [0.22, 0.49], [0.214, 0.518], [0.17, 0.544],
  [0.152, 0.58], [0.17, 0.62], [0.2, 0.66], [0.206, 0.7],
  [0.172, 0.73], [0.104, 0.75], [0.052, 0.77], [0.03, 0.8],
  [0.046, 0.83], [0.072, 0.85], [0.036, 0.87], [0, 0.876],
];

const KING = [
  [0, 0], [0.335, 0], [0.34, 0.024], [0.32, 0.05], [0.264, 0.078],
  [0.216, 0.098], [0.18, 0.148], [0.16, 0.268], [0.168, 0.418],
  [0.196, 0.47], [0.224, 0.498], [0.218, 0.526], [0.176, 0.552],
  [0.156, 0.588], [0.176, 0.628], [0.206, 0.668], [0.212, 0.708],
  [0.176, 0.738], [0.12, 0.758], [0.082, 0.778], [0.082, 0.818],
  [0.1, 0.838], [0.06, 0.858], [0, 0.862],
];

const PROFILES = { p: PAWN, r: ROOK, b: BISHOP, q: QUEEN, k: KING };

/* -------------------------------------------------------------------------- */
/* Geometry cache                                                             */
/* -------------------------------------------------------------------------- */
const LATHE_SEGMENTS = 56;
const cache = new Map();

function lathe(points) {
  return new THREE.LatheGeometry(
    points.map(([r, y]) => new THREE.Vector2(r, y)),
    LATHE_SEGMENTS
  );
}

function baseRingGeometry() {
  return new THREE.TorusGeometry(0.298, 0.007, 8, 56);
}

function geometryFor(type) {
  if (cache.has(type)) return cache.get(type);
  let parts;
  if (type === "n") {
    parts = { base: lathe(PAWN.slice(0, 7)), ring: baseRingGeometry(), ...knightParts() };
  } else {
    parts = { body: lathe(PROFILES[type]), ring: baseRingGeometry() };
    if (type === "r") parts.crenels = rookCrenels();
    if (type === "b") parts.finial = new THREE.SphereGeometry(0.052, 20, 16);
    if (type === "q") {
      parts.crown = queenCrown();
      parts.band = new THREE.TorusGeometry(0.168, 0.009, 8, 48);
    }
    if (type === "k") {
      parts.crossV = new THREE.BoxGeometry(0.058, 0.19, 0.058);
      parts.crossH = new THREE.BoxGeometry(0.185, 0.054, 0.058);
      parts.band = new THREE.TorusGeometry(0.163, 0.009, 8, 48);
    }
  }
  cache.set(type, parts);
  return parts;
}

/* Knight ------------------------------------------------------------------
   A Staunton knight is recognizable from its side profile: a thick neck,
   broader head angled forward, and a narrow muzzle curving down.

   A variable-radius TubeGeometry builds the neck, head and muzzle as one
   continuous surface instead of overlapping primitive shapes.
   ---------------------------------------------------------------------- */
const KNIGHT_SPINE = [
  // [x, y, z, radius]
  [0, 0.020, -0.004, 0.160],
  [0, 0.230, 0.022, 0.140],
  [0, 0.350, 0.050, 0.120],
  [0, 0.455, 0.082, 0.114],
  [0, 0.548, 0.122, 0.130],
  [0, 0.610, 0.180, 0.146],  // widest part of the head (cheek)
  [0, 0.622, 0.250, 0.128],
  [0, 0.596, 0.315, 0.100],  // bridge of the nose
  [0, 0.552, 0.376, 0.086],
  [0, 0.512, 0.430, 0.072],  // tip of the muzzle
];

/* Build a variable-radius tube along a centerline, starting from a radius-1
   TubeGeometry and scaling each vertex toward its target local radius. */
function taperedTube(spine, { tubular = 48, radial = 18, scaleX = 1, scaleY = 1 } = {}) {
  const pts = spine.map(([x, y, z]) => new THREE.Vector3(x, y, z));
  const radii = spine.map((v) => v[3]);
  const curve = new THREE.CatmullRomCurve3(pts, false, "centripetal", 0.5);

  // arc-length parameter of each control point, used to align the radii
  const SAMPLES = 200;
  const us = pts.map((target) => {
    let best = 0;
    let bestD = Infinity;
    for (let i = 0; i <= SAMPLES; i += 1) {
      const d = curve.getPointAt(i / SAMPLES).distanceToSquared(target);
      if (d < bestD) { bestD = d; best = i / SAMPLES; }
    }
    return best;
  });
  const radiusAt = (t) => {
    if (t <= us[0]) return radii[0];
    for (let i = 0; i < us.length - 1; i += 1) {
      if (t <= us[i + 1]) {
        const k = (t - us[i]) / Math.max(1e-6, us[i + 1] - us[i]);
        return radii[i] * (1 - k) + radii[i + 1] * k;
      }
    }
    return radii[radii.length - 1];
  };

  const geo = new THREE.TubeGeometry(curve, tubular, 1, radial, false);
  const pos = geo.attributes.position;
  const uvAttr = geo.attributes.uv;
  const v = new THREE.Vector3();
  const center = new THREE.Vector3();
  for (let i = 0; i < pos.count; i += 1) {
    const t = uvAttr.getX(i);
    center.copy(curve.getPointAt(Math.min(1, Math.max(0, t))));
    v.fromBufferAttribute(pos, i).sub(center).multiplyScalar(radiusAt(t));
    v.x *= scaleX;
    v.y *= scaleY;
    v.add(center);
    pos.setXYZ(i, v.x, v.y, v.z);
  }
  pos.needsUpdate = true;
  geo.computeVertexNormals();
  return geo;
}

/* One ridge of the mane: hugs the back of the neck, from poll to base */
const KNIGHT_MANE_SPINE = [
  [0, 0.698, 0.094, 0.026],
  [0, 0.598, 0.050, 0.038],
  [0, 0.478, 0.002, 0.038],
  [0, 0.358, -0.046, 0.032],
  [0, 0.248, -0.086, 0.022],
];

function knightParts() {
  const sphere = (r, w = 20, h = 14) => new THREE.SphereGeometry(r, w, h);
  return {
    body: taperedTube(KNIGHT_SPINE, { tubular: 64, radial: 22, scaleX: 0.86 }),
    capNose: sphere(0.064),
    jaw: sphere(0.060, 18, 14),
    mane: taperedTube(KNIGHT_MANE_SPINE, { tubular: 28, radial: 12, scaleX: 0.44 }),
    ear: new THREE.ConeGeometry(0.037, 0.188, 14),
    eye: sphere(0.0175, 12, 10),
  };
}

function rookCrenels() {
  const items = [];
  const count = 6;
  for (let i = 0; i < count; i += 1) {
    const angle = (i / count) * Math.PI * 2;
    items.push({
      geometry: new THREE.BoxGeometry(0.105, 0.105, 0.095),
      position: [Math.cos(angle) * 0.19, 0.645, Math.sin(angle) * 0.19],
      rotation: [0, -angle, 0],
    });
  }
  return items;
}

function queenCrown() {
  const items = [];
  const count = 9;
  for (let i = 0; i < count; i += 1) {
    const angle = (i / count) * Math.PI * 2;
    items.push({
      geometry: new THREE.SphereGeometry(0.036, 16, 12),
      position: [Math.cos(angle) * 0.176, 0.742, Math.sin(angle) * 0.176],
      rotation: [0, 0, 0],
    });
  }
  return items;
}

/* -------------------------------------------------------------------------- */
/* Piece factory                                                              */
/* -------------------------------------------------------------------------- */
const HEIGHTS = { p: 0.54, r: 0.66, b: 0.78, q: 0.88, k: 0.9, n: 0.88 };

export function pieceHeight(type) {
  return HEIGHTS[type] ?? 0.6;
}

/**
 * Build one piece.
 * @param {"p"|"r"|"b"|"q"|"k"|"n"} type
 * @param {"w"|"b"} color
 * @param {ReturnType<typeof createMaterials>} materials
 * @param {{ghost?: boolean}} options
 */
export function buildPiece(type, color, materials, options = {}) {
  const group = new THREE.Group();
  const bodyMat = options.ghost
    ? (color === "w" ? materials.ivory.clone() : materials.obsidian.clone())
    : (color === "w" ? materials.ivory : materials.obsidian);

  if (bodyMat !== materials.ivory && bodyMat !== materials.obsidian) {
    bodyMat.transparent = true;
    bodyMat.opacity = 0.9;
  }

  const parts = geometryFor(type);
  const meshes = [];
  const add = (geometry, material, position = [0, 0, 0], rotation = [0, 0, 0]) => {
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(...position);
    mesh.rotation.set(...rotation);
    mesh.castShadow = true;
    mesh.receiveShadow = false;
    group.add(mesh);
    meshes.push(mesh);
    return mesh;
  };

  if (type === "n") {
    add(parts.base, bodyMat, [0, 0, 0]);

    // neck -> head -> muzzle: one variable-radius tube
    // squeeze sideways: a horse head is narrow left-to-right, tall top-to-bottom
    add(parts.body, bodyMat, [0, 0, 0]).scale.set(0.86, 1.0, 1.02);
    add(parts.capNose, bodyMat, [0, 0.512, 0.420]).scale.set(0.94, 1.0, 0.8);

    // jaw: pull the muzzle down to a taper
    add(parts.jaw, bodyMat, [0, 0.470, 0.340]).scale.set(0.80, 0.46, 1.05);

    // mane: a thin ridge along the back of the neck
    add(parts.mane, bodyMat, [0, 0, 0]);

    for (const side of [1, -1]) {
      add(parts.ear, bodyMat, [side * 0.046, 0.752, 0.138], [0.26, 0, side * -0.20]);
      add(parts.eye, materials.eye, [side * 0.104, 0.646, 0.262]);
    }
    add(parts.ring, materials.gold, [0, 0.012, 0], [Math.PI / 2, 0, 0]);
  } else {
    add(parts.body, bodyMat);
    add(parts.ring, materials.gold, [0, 0.012, 0], [Math.PI / 2, 0, 0]);
    if (parts.crenels) {
      for (const item of parts.crenels) {
        add(item.geometry, bodyMat, item.position, item.rotation);
      }
    }
    if (parts.finial) add(parts.finial, bodyMat, [0, 0.79, 0]);
    if (parts.crown) {
      for (const item of parts.crown) add(item.geometry, materials.gold, item.position);
    }
    if (parts.band) add(parts.band, materials.gold, [0, type === "q" ? 0.6 : 0.56, 0], [Math.PI / 2, 0, 0]);
    if (parts.crossV) {
      add(parts.crossV, materials.gold, [0, 0.95, 0]);
      add(parts.crossH, materials.gold, [0, 0.955, 0]);
    }
  }

  if (!options.ghost) {
    const shadow = new THREE.Mesh(new THREE.PlaneGeometry(0.82, 0.82), materials.contact);
    shadow.rotation.x = -Math.PI / 2;
    shadow.position.y = 0.002;
    shadow.renderOrder = 1;
    group.add(shadow);
  }

  // A very subtle turn keeps the set from looking mechanically perfect.
  const facing = type === "n" ? (color === "w" ? -0.42 : Math.PI - 0.42) : (color === "w" ? 0 : Math.PI);
  group.rotation.y = facing;
  group.userData.pieceType = type;
  group.userData.pieceColor = color;
  group.userData.meshes = meshes;
  return group;
}

/* -------------------------------------------------------------------------- */
/* Text textures for board coordinates                                        */
/* -------------------------------------------------------------------------- */
export function makeTextTexture(text, color = "#c9a15c") {
  const size = 128;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, size, size);
  ctx.fillStyle = color;
  ctx.font = "600 74px Manrope, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(text, size / 2, size / 2 + 4);
  const texture = new THREE.CanvasTexture(canvas);
  texture.anisotropy = 4;
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

export { geometryFor };
