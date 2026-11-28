/**
 * ChessMind 3D board.
 *
 * A self-contained Three.js scene: procedural Staunton pieces, a beveled board
 * with gold inlay, cinematic lighting, contact shadows, unreal bloom, orbit
 * controls and click-to-move raycasting.
 */
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { buildPiece, createMaterials, makeTextTexture, pieceHeight } from "./pieces.js?v=52";

window.__SCENE_VER = "build35-hint";
const FILES = "abcdefgh";
const BOARD_Y = 0.035;
const easeInOutCubic = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

function squareToWorld(square) {
  const file = square.charCodeAt(0) - 97;
  const rank = Number(square[1]) - 1;
  return new THREE.Vector3(file - 3.5, BOARD_Y, 3.5 - rank);
}

function worldToSquare(vector) {
  const file = Math.round(vector.x + 3.5);
  const rank = Math.round(3.5 - vector.z);
  if (file < 0 || file > 7 || rank < 0 || rank > 7) return null;
  return FILES[file] + (rank + 1);
}

function matrixToMap(matrix) {
  const map = new Map();
  for (let row = 0; row < 8; row += 1) {
    for (let file = 0; file < 8; file += 1) {
      const code = matrix[row][file];
      if (!code) continue;
      const color = code[0];
      const type = code[1].toLowerCase();
      const rank = 8 - row;
      map.set(FILES[file] + rank, { color, type });
    }
  }
  return map;
}

/**
 * 手绘影棚环境贴图（equirect，1024×512）。
 *
 * 为什么不用现成的 RoomEnvironment：那个棚四面都是白墙，环境没有暗部，
 * 反射到漆面上就是一片均匀的白 → 观感发灰、发糊、没有"光泽"。
 * 想要烤漆质感，环境里必须有明确的明暗结构：
 *   上半球暖白天光（漫射）、地平线一条暗带、下半球近黑（地面），
 * 再加两块柔光箱（左上暖、右上冷偏白）制造镜面高光。
 */
function makeStudioEnvTexture() {
  const w = 1024;
  const h = 512;
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");

  // 关键：平放的棋盘法线处处相同，反射方向只随"看的角度"变化，
  // 所以环境里若是大片亮区，整块棋盘会被一起抬成灰板（这就是之前的毛病）。
  // 做法是只留一条很窄的亮带（对应 39°~46° 反射角），光带就会在棋盘
  // 中后段落成一条位置明确的高光，而不是一层均匀的白。
  const sky = ctx.createLinearGradient(0, 0, 0, h);
  sky.addColorStop(0.0, "#14110d");
  sky.addColorStop(0.1, "#2a241d");
  sky.addColorStop(0.17, "#54493a");
  sky.addColorStop(0.215, "#ded2ba");
  sky.addColorStop(0.255, "#f7ecd6");
  sky.addColorStop(0.3, "#cfc0a6");
  sky.addColorStop(0.36, "#7a6d5a");
  sky.addColorStop(0.44, "#302a22");
  sky.addColorStop(0.5, "#16130f");
  sky.addColorStop(1.0, "#080706");
  ctx.fillStyle = sky;
  ctx.fillRect(0, 0, w, h);

  // 两块柔光箱，落在棋盘的主要反射角上
  const softbox = (cx, cy, rx, ry, alpha, tint) => {
    const g = ctx.createRadialGradient(cx, cy, 1, cx, cy, Math.max(rx, ry));
    g.addColorStop(0, `rgba(${tint},${alpha})`);
    g.addColorStop(0.45, `rgba(${tint},${alpha * 0.42})`);
    g.addColorStop(1, `rgba(${tint},0)`);
    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(1, ry / Math.max(rx, ry));
    ctx.translate(-cx, -cy);
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(cx, cy, Math.max(rx, ry), 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  };
  softbox(w * 0.3, h * 0.235, 210, 52, 0.9, "255,250,236");
  softbox(w * 0.72, h * 0.26, 150, 44, 0.55, "236,243,255");
  // 侧后一束暖金，给金色镶边一点火气
  softbox(w * 0.95, h * 0.36, 90, 70, 0.45, "255,214,158");

  const texture = new THREE.CanvasTexture(canvas);
  texture.mapping = THREE.EquirectangularReflectionMapping;
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

export class ChessScene {
  constructor(canvas, callbacks = {}) {
    this.canvas = canvas;
    this.callbacks = callbacks;
    this.ready = false;
    this.interactive = false;
    this.selected = null;
    this.legalTargets = [];
    this.tweens = [];
    this.timers = [];
    this.prevMatrix = null;
    this.orientation = "white";
    this.checkActive = false;
    this.hintGroup = null;
    this.raycaster = new THREE.Raycaster();
    this.pointer = new THREE.Vector2();
    this.pointerDown = null;
    this.pieces = new Map();
    this.squareMeshes = new Map();
    this.lowPower = window.matchMedia("(max-width: 900px)").matches;
  }

  /* ---------------------------------------------------------------------- */
  /* Setup                                                                  */
  /* ---------------------------------------------------------------------- */
  init() {
    const renderer = new THREE.WebGLRenderer({
      canvas: this.canvas,
      antialias: true,
      powerPreference: "high-performance",
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, this.lowPower ? 1.5 : 2));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 0.9;   // 材质变深后回调一点，整体仍比 0.92 那版暗
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer = renderer;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0xf1ebdf);
    scene.fog = new THREE.FogExp2(0xf1ebdf, 0.006);
    this.scene = scene;

    const camera = new THREE.PerspectiveCamera(33, 1, 0.1, 120);
    camera.position.set(8.6, 15.0, 14.4);
    this.camera = camera;

    const controls = new OrbitControls(camera, this.canvas);
    controls.target.set(0, 0.5, 0);
    controls.enableDamping = true;
    controls.dampingFactor = 0.07;
    // 平移：右键拖动 / 双指。左键留给「选中棋子 / 走子」。
    controls.enablePan = true;
    controls.screenSpacePanning = true;
    controls.panSpeed = 0.7;
    controls.minDistance = 7.5;
    controls.maxDistance = 26;
    controls.minPolarAngle = 0.18;
    controls.maxPolarAngle = 1.4;
    controls.rotateSpeed = 0.55;
    controls.zoomSpeed = 0.75;
    controls.update();
    this.controls = controls;

    this.materials = createMaterials();
    // 棋盘追求的是「高级棋具」的观感：浅格是暖象牙色的大理石/树脂，
    // 深格是深青黑烤漆，边框是钢琴黑镜面。三者共同点是 —— 必须有清漆层
    // （clearcoat）和较低的面粗糙度，才会反射出影棚的高光；纯 roughness
    // 调到 0.5 左右就会变成"塑料块"。
    this.boardMaterials = {
      light: new THREE.MeshPhysicalMaterial({
        color: 0xdccba9,
        roughness: 0.42,
        metalness: 0.0,
        // 平放的格面法线处处一致，清漆一高，整块棋盘会被环境反射均匀抬亮成灰板。
        // 所以格子走"缎面漆"（低清漆 + 中等粗糙度），镜面高光交给边框倒角和棋子。
        clearcoat: 0.36,
        clearcoatRoughness: 0.32,
        envMapIntensity: 0.5,
        sheen: 0.2,
        sheenColor: new THREE.Color(0xfff6e2),
        sheenRoughness: 0.85,
      }),
      dark: new THREE.MeshPhysicalMaterial({
        color: 0x13222a,
        roughness: 0.4,
        metalness: 0.1,
        clearcoat: 0.42,
        clearcoatRoughness: 0.3,
        envMapIntensity: 0.55,
      }),
      frame: new THREE.MeshPhysicalMaterial({
        color: 0x070a0e,
        roughness: 0.18,
        metalness: 0.5,
        clearcoat: 1.0,
        clearcoatRoughness: 0.07,
        envMapIntensity: 1.15,
      }),
      gold: new THREE.MeshStandardMaterial({
        color: 0xc79a55,
        roughness: 0.18,
        metalness: 1.0,
        envMapIntensity: 2.0,
        emissive: 0x2a1b06,
        emissiveIntensity: 0.42,
      }),
    };

    this.boardRoot = new THREE.Group();
    scene.add(this.boardRoot);

    this.setupEnvironment();
    this.setupLights();
    this.buildBoard();
    this.buildFloor();
    this.setupOverlays();
    this.setupComposer();

    this.clock = new THREE.Clock();
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(this.canvas.parentElement);
    this.resize();

    this.bindEvents();
    this.ready = true;
    this.animate();
    this.intro();
  }

  setupEnvironment() {
    // 之前用 RoomEnvironment（四面白墙的室内棚），环境里几乎没有暗部，
    // 反射进漆面就是一层均匀的白，观感「雾蒙蒙、没光泽」。
    // 这里换成手绘的 equirect 影棚：上方暖白天光 + 一道暗地平线 + 两块柔光箱。
    // 漆面会反射出「上亮下暗」的渐变和两条高光，这才是烤漆/大理石的质感来源。
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    this.envTexture = pmrem.fromEquirectangular(makeStudioEnvTexture()).texture;
    this.scene.environment = this.envTexture;
    // 环境光只负责"填暗部 + 出高光"，别让它抢主光。
    this.scene.environmentIntensity = 0.62;
    pmrem.dispose();
  }

  setupLights() {
    const scene = this.scene;
    // 亮度总量保持克制，把「对比」交给材质：主光压低一点、补光更冷更弱，
    // 漆面才不会被环境填平（填平 = 没光泽 = 塑料感）。
    scene.add(new THREE.HemisphereLight(0xc6d8ef, 0x241a10, 0.22));

    const key = new THREE.DirectionalLight(0xfff3e2, 1.5);
    key.position.set(5.5, 12, 6.5);
    key.castShadow = true;
    key.shadow.mapSize.set(this.lowPower ? 1024 : 2048, this.lowPower ? 1024 : 2048);
    key.shadow.camera.left = -7.2;
    key.shadow.camera.right = 7.2;
    key.shadow.camera.top = 7.2;
    key.shadow.camera.bottom = -7.2;
    key.shadow.camera.near = 2;
    key.shadow.camera.far = 32;
    key.shadow.bias = -0.0006;
    key.shadow.normalBias = 0.025;
    key.shadow.radius = 5;
    scene.add(key);
    this.keyLight = key;

    const fill = new THREE.DirectionalLight(0x7f96c0, 0.24);
    fill.position.set(-9, 6, -5);
    scene.add(fill);

    const top = new THREE.DirectionalLight(0xcdd9ee, 0.18);
    top.position.set(0, 10, -9);
    scene.add(top);

    // 窄口高光：专门给清漆层做镜面反射点，位置偏离中轴，让高光落在边角上，
    // 棋盘中间就不会出现一整片死白。
    const spec = new THREE.PointLight(0xfff6e6, 6, 18, 2);
    spec.position.set(2.6, 6.4, 2.2);
    scene.add(spec);
    this.specLight = spec;

    // 品牌色（青/紫）只做"边缘一点点色温差"，强度必须小：
    // 之前 20 的青色点光会在棋盘左后打出一块青色光斑，看着像污渍。
    const rim = new THREE.PointLight(0x2fe0c8, 5, 26, 2);
    rim.position.set(-8.5, 6.5, -9.5);
    scene.add(rim);

    const violet = new THREE.PointLight(0x7c6bff, 3.5, 24, 2);
    violet.position.set(9, 5.2, -7.5);
    scene.add(violet);

    const warm = new THREE.PointLight(0xd8ae6b, 6, 16, 2);
    warm.position.set(0.5, 2.4, 7.5);
    scene.add(warm);

    this.checkLight = new THREE.PointLight(0xff4d5e, 0, 6, 2);
    this.checkLight.position.set(0, 0.8, 0);
    scene.add(this.checkLight);
  }

  buildBoard() {
    const root = this.boardRoot;

    const slab = new THREE.Mesh(
      new RoundedBoxGeometry(9.5, 0.55, 9.5, 6, 0.16),
      this.boardMaterials.frame
    );
    slab.position.y = -0.3;
    slab.receiveShadow = true;
    slab.castShadow = true;
    root.add(slab);

    // Beveled inlay trim around the playing surface.
    const trimGeoLong = new THREE.BoxGeometry(8.86, 0.03, 0.055);
    const trimGeoShort = new THREE.BoxGeometry(0.055, 0.03, 8.86);
    for (const z of [-4.1, 4.1]) {
      const trim = new THREE.Mesh(trimGeoLong, this.boardMaterials.gold);
      trim.position.set(0, 0.005, z);
      root.add(trim);
    }
    for (const x of [-4.1, 4.1]) {
      const trim = new THREE.Mesh(trimGeoShort, this.boardMaterials.gold);
      trim.position.set(x, 0.005, 0);
      root.add(trim);
    }

    // 格子之间留 0.018 的缝，倒角给到 0.018 —— 倒角是整个棋盘"有光泽"的关键：
    // 平的格面反射是均匀的（看起来必然发闷），是边缘那一圈圆角在挂高光。
    const squareGeometry = new RoundedBoxGeometry(0.982, 0.062, 0.982, 2, 0.018);
    for (let row = 0; row < 8; row += 1) {
      for (let file = 0; file < 8; file += 1) {
        const light = (row + file) % 2 === 0;
        const mesh = new THREE.Mesh(squareGeometry, light ? this.boardMaterials.light : this.boardMaterials.dark);
        mesh.position.set(file - 3.5, 0, 3.5 - (7 - row));
        mesh.receiveShadow = true;
        const square = FILES[file] + (8 - row);
        mesh.userData.square = square;
        mesh.userData.isSquare = true;
        this.squareMeshes.set(square, mesh);
        root.add(mesh);
      }
    }

    // Coordinates on the wooden frame.
    const labelGeo = new THREE.PlaneGeometry(0.4, 0.4);
    for (let file = 0; file < 8; file += 1) {
      const texture = makeTextTexture(FILES[file], "#b08d52");
      const mat = new THREE.MeshBasicMaterial({ map: texture, transparent: true, opacity: 0.85, depthWrite: false });
      const mesh = new THREE.Mesh(labelGeo, mat);
      mesh.rotation.x = -Math.PI / 2;
      mesh.position.set(file - 3.5, 0.012, 4.36);
      root.add(mesh);
    }
    for (let rank = 0; rank < 8; rank += 1) {
      const texture = makeTextTexture(String(rank + 1), "#b08d52");
      const mat = new THREE.MeshBasicMaterial({ map: texture, transparent: true, opacity: 0.85, depthWrite: false });
      const mesh = new THREE.Mesh(labelGeo, mat);
      mesh.rotation.x = -Math.PI / 2;
      mesh.position.set(-4.36, 0.012, 3.5 - rank);
      root.add(mesh);
    }

    this.pieceGroup = new THREE.Group();
    root.add(this.pieceGroup);
  }

  buildFloor() {
    const size = 512;
    const canvas = document.createElement("canvas");
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext("2d");
    const gradient = ctx.createRadialGradient(size / 2, size / 2, 10, size / 2, size / 2, size / 2);
    gradient.addColorStop(0, "rgba(52, 214, 194, 0.16)");
    gradient.addColorStop(0.45, "rgba(34, 120, 130, 0.05)");
    gradient.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, size, size);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;

    const glow = new THREE.Mesh(
      new THREE.PlaneGeometry(26, 26),
      new THREE.MeshBasicMaterial({
        map: texture,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        opacity: 0.10,
      })
    );
    glow.rotation.x = -Math.PI / 2;
    glow.position.y = -0.62;
    this.scene.add(glow);

    const floor = new THREE.Mesh(
      new THREE.CircleGeometry(30, 64),
      new THREE.MeshStandardMaterial({
        // 地面是画面里面积最大的"背景"，太暗会让整块舞台发闷，
        // 但也不能亮到抢棋盘。目标：接近页面本身的米白（#f6f2e9）略深一档。
        color: 0xf7f0e2,
        emissive: 0xe8dfcc,
        emissiveIntensity: 0.26,
        roughness: 0.9,
        metalness: 0.02,
        envMapIntensity: 0.2,
      })
    );
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -0.66;
    floor.receiveShadow = true;
    this.scene.add(floor);
    this.floor = floor;

    // Faint drifting dust for depth.
    const count = this.lowPower ? 70 : 150;
    const positions = new Float32Array(count * 3);
    for (let i = 0; i < count; i += 1) {
      positions[i * 3] = (Math.random() - 0.5) * 16;
      positions[i * 3 + 1] = Math.random() * 4.4 + 0.15;
      positions[i * 3 + 2] = (Math.random() - 0.5) * 16;
    }
    const particleGeo = new THREE.BufferGeometry();
    particleGeo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    const particles = new THREE.Points(
      particleGeo,
      new THREE.PointsMaterial({
        color: 0x8fe6d8,
        size: 0.026,
        transparent: true,
        opacity: 0.35,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      })
    );
    this.scene.add(particles);
    this.particles = particles;
  }

  setupOverlays() {
    this.overlayGroup = new THREE.Group();
    this.boardRoot.add(this.overlayGroup);

    this.selectionGroup = new THREE.Group();
    this.boardRoot.add(this.selectionGroup);

    const fillGeo = new THREE.PlaneGeometry(0.94, 0.94);
    this.hoverMesh = new THREE.Mesh(
      fillGeo,
      new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.055, depthWrite: false })
    );
    this.hoverMesh.rotation.x = -Math.PI / 2;
    this.hoverMesh.position.y = 0.037;
    this.hoverMesh.visible = false;
    this.boardRoot.add(this.hoverMesh);

    this.hintTimer = null;
  }

  setupComposer() {
    const composer = new EffectComposer(this.renderer);
    composer.addPass(new RenderPass(this.scene, this.camera));
    const bloom = new UnrealBloomPass(
      new THREE.Vector2(1, 1),
      this.lowPower ? 0.14 : 0.2,
      0.6,
      1.15
    );
    composer.addPass(bloom);
    composer.addPass(new OutputPass());
    this.composer = composer;
    this.bloomPass = bloom;
  }

  bindEvents() {
    this.canvas.addEventListener("pointerdown", (event) => {
      this.pointerDown = { x: event.clientX, y: event.clientY, at: performance.now() };
      this.canvas.style.cursor = "grabbing";
    });

    this.canvas.addEventListener("pointerup", (event) => {
      this.canvas.style.cursor = "";
      if (!this.interactive) return;
      const start = this.pointerDown;
      this.pointerDown = null;
      if (!start) return;
      const moved = Math.hypot(event.clientX - start.x, event.clientY - start.y);
      if (moved > 7 || performance.now() - start.at > 650) return;
      const rect = this.canvas.getBoundingClientRect();
      const x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
      const y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
      this.pointer.set(x, y);
      this.raycaster.setFromCamera(this.pointer, this.camera);
      const targets = [...this.squareMeshes.values(), ...this.pieceMeshes()];
      const hits = this.raycaster.intersectObjects(targets, false);
      if (!hits.length) {
        this.callbacks.onSquareClick?.(null);
        return;
      }
      let object = hits[0].object;
      while (object && !object.userData.square) object = object.parent;
      const hitSquare = object?.userData.square ?? null;
      // 关键修复：棋子是立体的、朝相机方向高出棋盘一大截，
      // 点「落点格」时视线经常先穿过旁边棋子的网格 —— 按距离排序会把
      // 命中判给那枚棋子，表现为"还没选就变成选棋子/点不动"。
      // 所以这里额外单独拾取一次棋盘格，把两个候选都交给上层，
      // 由上层按"是否是合法落点"来决定优先级。
      let boardSquare = null;
      const boardHits = this.raycaster.intersectObjects([...this.squareMeshes.values()], false);
      if (boardHits.length) {
        let b = boardHits[0].object;
        while (b && !b.userData.square) b = b.parent;
        boardSquare = b?.userData.square ?? null;
      }
      this.callbacks.onSquareClick?.(hitSquare, { boardSquare });
    });

    this.canvas.addEventListener("pointermove", (event) => {
      if (!this.interactive) return;
      const rect = this.canvas.getBoundingClientRect();
      const x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
      const y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
      this.pointer.set(x, y);
      this.raycaster.setFromCamera(this.pointer, this.camera);
      const hits = this.raycaster.intersectObjects(this.pieceMeshes(), false);
      let square = null;
      if (hits.length) {
        let object = hits[0].object;
        while (object && !object.userData.square) object = object.parent;
        square = object?.userData.square ?? null;
      }
      // 悬停同理：已选中棋子时，视线被棋子挡住的合法落点也应该显示手型
      if (!square && this.legalTargets && this.legalTargets.size) {
        const boardHits = this.raycaster.intersectObjects([...this.squareMeshes.values()], false);
        if (boardHits.length) {
          let b = boardHits[0].object;
          while (b && !b.userData.square) b = b.parent;
          const s = b?.userData.square ?? null;
          if (s && this.legalTargets.has(s)) square = s;
        }
      }
      this.setHover(square);
      this.canvas.style.cursor = square ? "pointer" : "";
    });

    this.canvas.addEventListener("pointerleave", () => this.setHover(null));
  }

  pieceMeshes() {
    const meshes = [];
    for (const group of this.pieces.values()) {
      group.traverse((child) => {
        if (child.isMesh) meshes.push(child);
      });
    }
    return meshes;
  }

  resize() {
    const parent = this.canvas.parentElement;
    if (!parent) return;
    const width = parent.clientWidth;
    const height = parent.clientHeight;
    if (!width || !height) return;
    this.renderer.setSize(width, height, false);
    this.composer.setSize(width, height);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.bloomPass.resolution.set(width, height);
    if (!this.hasSized) {
      this.hasSized = true;
      this.frameCamera(false);
    }
  }

  frameCamera(animate = true) {
    const aspect = this.camera.aspect || 1;
    // 按舞台宽高比分级取景：宽屏（舞台更扁）收近一点，让棋盘在面板里占得住；
    // 越接近竖屏越要往后退，否则前角会被工具条和面板边缘吃掉。
    const base = aspect >= 1.2 ? 21.6 : aspect >= 1.0 ? 22.2 : aspect >= 0.8 ? 23.0 : 23.8;
    const distance = base + (this.lowPower ? 1.2 : 0);
    // 抬高俯角（0.8 → 0.98，约 50°）：棋盘更接近"从上往下看"，
    // 后排棋子不再互相遮挡，也让棋盘投影更接近正方形。
    const direction = new THREE.Vector3(0.42, 0.98, 0.72).normalize();
    // 视点略微下移 → 棋盘在画面里上抬一点，给底部工具条留出空间。
    const target = new THREE.Vector3(0, -0.6, 0);
    const position = target.clone().add(direction.multiplyScalar(distance));
    if (!animate) {
      this.camera.position.copy(position);
      this.controls.target.copy(target);
      this.controls.update();
      return;
    }
    this.tweenCamera(position, target, 700);
  }

  tweenCamera(position, target, duration = 600) {
    const startPos = this.camera.position.clone();
    const startTarget = this.controls.target.clone();
    const start = performance.now();
    const tick = () => {
      const t = Math.min(1, (performance.now() - start) / duration);
      const e = easeInOutCubic(t);
      this.camera.position.lerpVectors(startPos, position, e);
      this.controls.target.lerpVectors(startTarget, target, e);
      this.controls.update();
      if (t < 1) requestAnimationFrame(tick);
    };
    tick();
  }

  orbit(delta) {
    const offset = this.camera.position.clone().sub(this.controls.target);
    const spherical = new THREE.Spherical().setFromVector3(offset);
    spherical.theta += delta;
    const target = new THREE.Vector3().setFromSpherical(spherical).add(this.controls.target);
    this.tweenCamera(target, this.controls.target.clone(), 420);
  }

  resetCamera() {
    this.frameCamera(true);
  }

  intro() {
    this.boardRoot.scale.setScalar(0.9);
    this.frameCamera(true);
    const start = performance.now();
    const tick = () => {
      const t = Math.min(1, (performance.now() - start) / 1400);
      this.boardRoot.scale.setScalar(0.9 + 0.1 * easeInOutCubic(t));
      if (t < 1) requestAnimationFrame(tick);
    };
    tick();
  }

  setInteractive(interactive) {
    this.interactive = Boolean(interactive);
    if (!this.interactive) this.setHover(null);
  }

  /* ---------------------------------------------------------------------- */
  /* Position rendering                                                     */
  /* ---------------------------------------------------------------------- */
  setPosition(matrix, options = {}) {
    if (!this.ready) return;
    const {
      lastMove = null,
      checkSquare = null,
      animate = true,
      orientation = null,
      interactive = false,
    } = options;

    if (orientation && orientation !== this.orientation) {
      this.setOrientation(orientation, animate);
    }
    this.interactive = interactive;
    this.clearSelection();

    const nextMap = matrixToMap(matrix);
    const previous = this.prevMatrix;

    // Remove the old set (geometries are shared, so this is cheap).
    this.pieceGroup.clear();
    this.pieces.clear();

    for (const [square, info] of nextMap) {
      const group = buildPiece(info.type, info.color, this.materials);
      const world = squareToWorld(square);
      group.position.copy(world);
      group.userData.square = square;
      group.userData.squareHeight = pieceHeight(info.type);
      this.pieces.set(square, group);
      this.pieceGroup.add(group);
    }

    if (animate && lastMove && previous) {
      const moved = this.pieces.get(lastMove.to);
      if (moved) {
        const fromWorld = squareToWorld(lastMove.from);
        const toWorld = squareToWorld(lastMove.to);
        moved.position.copy(fromWorld);
        const distance = fromWorld.distanceTo(toWorld);
        this.addTween({
          duration: 460,
          from: fromWorld,
          to: toWorld,
          arc: 0.28 + distance * 0.045,
          object: moved,
        });

        // Castling: animate the rook as well.
        if (lastMove.piece === "k") {
          const fromFile = lastMove.from.charCodeAt(0);
          const toFile = lastMove.to.charCodeAt(0);
          if (Math.abs(fromFile - toFile) === 2) {
            const rank = lastMove.from[1];
            const kingside = toFile > fromFile;
            const rookFrom = (kingside ? "h" : "a") + rank;
            const rookTo = (kingside ? "f" : "d") + rank;
            const rook = this.pieces.get(rookTo);
            if (rook) {
              const start = squareToWorld(rookFrom);
              const end = squareToWorld(rookTo);
              rook.position.copy(start);
              this.addTween({ duration: 460, from: start, to: end, arc: 0.18, object: rook });
            }
          }
        }

        // Capture: the victim is absent from the new matrix, so spawn a ghost.
        const captured = this.findCaptured(previous, lastMove);
        if (captured) {
          const ghost = buildPiece(captured.type, captured.color, this.materials, { ghost: true });
          ghost.position.copy(squareToWorld(captured.square));
          ghost.traverse((child) => {
            if (child.isMesh) {
              child.castShadow = false;
              child.material = child.material.clone();
              child.material.transparent = true;
            }
          });
          this.pieceGroup.add(ghost);
          this.addFade(ghost, 520);
        }
      }
    }

    this.prevMatrix = matrix.map((row) => row.slice());
    this.drawHighlights(lastMove, checkSquare);
    this.setCheck(checkSquare);
    this.hideHint();
  }

  findCaptured(previous, lastMove) {
    const target = previous[8 - Number(lastMove.to[1])]?.[lastMove.to.charCodeAt(0) - 97];
    if (target) return { type: target[1].toLowerCase(), color: target[0], square: lastMove.to };
    const from = previous[8 - Number(lastMove.from[1])]?.[lastMove.from.charCodeAt(0) - 97];
    if (from && from[1].toLowerCase() === "p" && lastMove.from[0] !== lastMove.to[0]) {
      return { type: "p", color: from[0] === "w" ? "b" : "w", square: lastMove.to[0] + lastMove.from[1] };
    }
    return null;
  }

  drawHighlights(lastMove, checkSquare) {
    this.overlayGroup.clear();
    if (lastMove) {
      const mat = new THREE.MeshBasicMaterial({
        color: 0xc9a15c,
        transparent: true,
        opacity: 0.16,
        depthWrite: false,
      });
      for (const square of [lastMove.from, lastMove.to]) {
        const mesh = new THREE.Mesh(new THREE.PlaneGeometry(0.94, 0.94), mat);
        mesh.rotation.x = -Math.PI / 2;
        const world = squareToWorld(square);
        mesh.position.set(world.x, 0.038, world.z);
        this.overlayGroup.add(mesh);
      }
    }
    if (checkSquare) {
      const world = squareToWorld(checkSquare);
      const glow = new THREE.Mesh(
        new THREE.PlaneGeometry(1.1, 1.1),
        new THREE.MeshBasicMaterial({ color: 0xff4d5e, transparent: true, opacity: 0.26, depthWrite: false })
      );
      glow.rotation.x = -Math.PI / 2;
      glow.position.set(world.x, 0.039, world.z);
      this.overlayGroup.add(glow);
    }
  }

  setCheck(square) {
    this.checkActive = Boolean(square);
    if (square) {
      const world = squareToWorld(square);
      this.checkLight.position.set(world.x, 0.9, world.z);
    } else {
      this.checkLight.intensity = 0;
    }
  }

  /* ---------------------------------------------------------------------- */
  /* Selection                                                              */
  /* ---------------------------------------------------------------------- */
  select(square, targets = []) {
    this.selected = square;
    this.legalTargets = new Set(targets);   // Set：悬停与命中判定要用 O(1) 查询
    this.selectionGroup.clear();
    if (!square) return;

    // 关键：所有高亮都关掉深度测试（depthTest=false）+ 高 renderOrder。
    // 之前 y=0.041 只是比棋盘面高 6 毫米，在斜视角下会被格子表面吃掉，
    // 表现就是"选中了但看不见、落点只有一颗极淡的小点"。
    const OVERLAY = {
      depthTest: false,
      depthWrite: false,
      transparent: true,
      // 必须双面：boardRoot 自身带旋转，PlaneGeometry 用默认 FrontSide 时
      // 法线会被转到背对相机的方向，整块高亮直接被背面剔除掉——
      // 这也是之前"选中了但屏幕上看不见"的真正原因。
      side: THREE.DoubleSide,
    };
    const addPlane = (geo, mat, x, z, y, order) => {
      const mesh = new THREE.Mesh(geo, mat);
      mesh.rotation.x = -Math.PI / 2;
      mesh.position.set(x, y, z);
      mesh.renderOrder = order;
      this.selectionGroup.add(mesh);
      return mesh;
    };

    const world = squareToWorld(square);

    // ① 选中格：深青色实底 + 白色粗边框
    addPlane(
      new THREE.PlaneGeometry(0.92, 0.92),
      new THREE.MeshBasicMaterial({ color: 0x0e9e8c, opacity: 0.58, ...OVERLAY }),
      world.x, world.z, 0.06, 100,
    );
    const edgeMat = new THREE.MeshBasicMaterial({ color: 0xffffff, opacity: 0.95, ...OVERLAY });
    for (const [dx, dz, w, h] of [
      [0, -0.448, 0.96, 0.072],
      [0, 0.448, 0.96, 0.072],
      [-0.448, 0, 0.072, 0.96],
      [0.448, 0, 0.072, 0.96],
    ]) {
      addPlane(new THREE.PlaneGeometry(w, h), edgeMat, world.x + dx, world.z + dz, 0.062, 101);
    }

    // ② 落点：深墨绿实心圆 + 白色外环，尺寸放大到格子的 1/3
    for (const target of targets) {
      const tw = squareToWorld(target);
      const occupied = this.pieces.has(target);

      if (occupied) {
        // 可吃子：粗空心环（深墨绿）+ 白色细外环
        addPlane(
          new THREE.RingGeometry(0.27, 0.42, 44),
          new THREE.MeshBasicMaterial({ color: 0xe09420, opacity: 1.0, ...OVERLAY }),
          tw.x, tw.z, 0.066, 102,
        );
        addPlane(
          new THREE.RingGeometry(0.42, 0.465, 44),
          new THREE.MeshBasicMaterial({ color: 0xffffff, opacity: 0.95, ...OVERLAY }),
          tw.x, tw.z, 0.068, 103,
        );
      } else {
        // 空档：实心圆 + 白色外环
        addPlane(
          new THREE.CircleGeometry(0.17, 40),
          new THREE.MeshBasicMaterial({ color: 0xe09420, opacity: 1.0, ...OVERLAY }),
          tw.x, tw.z, 0.066, 102,
        );
        addPlane(
          new THREE.RingGeometry(0.178, 0.214, 40),
          new THREE.MeshBasicMaterial({ color: 0xffffff, opacity: 0.95, ...OVERLAY }),
          tw.x, tw.z, 0.068, 103,
        );
      }
    }
  }

  clearSelection() {
    this.selected = null;
    this.legalTargets = new Set();
    this.selectionGroup.clear();
  }

  setHover(square) {
    if (!square || square === this.selected) {
      this.hoverMesh.visible = false;
      return;
    }
    const world = squareToWorld(square);
    this.hoverMesh.position.set(world.x, 0.037, world.z);
    this.hoverMesh.visible = true;
  }

  /* ---------------------------------------------------------------------- */
  /* Orientation                                                            */
  /* ---------------------------------------------------------------------- */
  setOrientation(color, animate = true) {
    this.orientation = color === "black" ? "black" : "white";
    const target = this.orientation === "black" ? Math.PI : 0;
    if (!animate) {
      this.boardRoot.rotation.y = target;
      return;
    }
    this.addRotation(this.boardRoot, target, 700);
  }

  /* ---------------------------------------------------------------------- */
  /* Hint                                                                   */
  /* ---------------------------------------------------------------------- */
  showHint(from, to) {
    this.hideHint();
    const start = squareToWorld(from).setY(0.14);
    const end = squareToWorld(to).setY(0.14);
    const mid = start.clone().lerp(end, 0.5);
    mid.y = 1.85;
    const curve = new THREE.QuadraticBezierCurve3(start, mid, end);
    const material = new THREE.MeshBasicMaterial({
      color: 0xf0d29a,
      transparent: true,
      opacity: 0.95,
      depthWrite: false,
    });
    const tube = new THREE.Mesh(new THREE.TubeGeometry(curve, 48, 0.045, 10, false), material);
    const cone = new THREE.Mesh(new THREE.ConeGeometry(0.15, 0.32, 22), material);
    const tangent = curve.getTangent(1);
    cone.position.copy(end).add(new THREE.Vector3(0, 0.12, 0));
    cone.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), tangent.normalize());

    const targetWorld = squareToWorld(to);
    const ring = new THREE.Mesh(
      new THREE.TorusGeometry(0.34, 0.035, 8, 48),
      material
    );
    ring.rotation.x = -Math.PI / 2;
    ring.position.set(targetWorld.x, 0.06, targetWorld.z);

    this.hintGroup = new THREE.Group();
    this.hintGroup.add(tube, cone, ring);
    this.boardRoot.add(this.hintGroup);
    this.hintTimer = setTimeout(() => this.hideHint(), 5200);
  }

  hideHint() {
    if (this.hintTimer) clearTimeout(this.hintTimer);
    this.hintTimer = null;
    if (this.hintGroup) {
      this.boardRoot.remove(this.hintGroup);
      this.hintGroup = null;
    }
  }

  /* ---------------------------------------------------------------------- */
  /* Animation helpers                                                      */
  /* ---------------------------------------------------------------------- */
  addTween({ object, from, to, arc = 0, duration = 450 }) {
    this.tweens.push({ kind: "move", object, from, to, arc, duration, elapsed: 0 });
  }

  addFade(object, duration) {
    this.tweens.push({ kind: "fade", object, duration, elapsed: 0 });
  }

  addRotation(object, target, duration) {
    let delta = target - object.rotation.y;
    while (delta > Math.PI) delta -= Math.PI * 2;
    while (delta < -Math.PI) delta += Math.PI * 2;
    this.tweens.push({
      kind: "rotate",
      object,
      from: object.rotation.y,
      to: object.rotation.y + delta,
      duration,
      elapsed: 0,
    });
  }

  updateTweens(delta) {
    if (!this.tweens.length) return;
    const remaining = [];
    for (const tween of this.tweens) {
      tween.elapsed += delta * 1000;
      const t = Math.min(1, tween.elapsed / tween.duration);
      const e = easeInOutCubic(t);
      if (tween.kind === "move") {
        const x = THREE.MathUtils.lerp(tween.from.x, tween.to.x, e);
        const z = THREE.MathUtils.lerp(tween.from.z, tween.to.z, e);
        const y = THREE.MathUtils.lerp(tween.from.y, tween.to.y, e) + Math.sin(Math.PI * e) * tween.arc;
        tween.object.position.set(x, y, z);
      } else if (tween.kind === "fade") {
        const scale = 1 - e;
        tween.object.scale.setScalar(Math.max(0.001, scale));
        tween.object.position.y += delta * 1.2;
        tween.object.traverse((child) => {
          if (child.isMesh && child.material?.transparent) {
            child.material.opacity = 0.85 * (1 - e);
          }
        });
      } else if (tween.kind === "rotate") {
        tween.object.rotation.y = THREE.MathUtils.lerp(tween.from, tween.to, e);
      }
      if (t < 1) remaining.push(tween);
      else if (tween.kind === "fade") tween.object.removeFromParent();
    }
    this.tweens = remaining;
  }

  /* ---------------------------------------------------------------------- */
  /* Render loop                                                            */
  /* ---------------------------------------------------------------------- */
  animate = () => {
    if (!this.ready) return;
    this.frame = requestAnimationFrame(this.animate);
    const delta = Math.min(0.05, this.clock.getDelta());
    const time = this.clock.elapsedTime;

    this.updateTweens(delta);
    this.controls.update();

    if (this.particles) {
      this.particles.rotation.y += delta * 0.012;
      this.particles.position.y = Math.sin(time * 0.2) * 0.08;
    }

    for (const child of this.selectionGroup.children) {
      if (child.userData.pulse != null) {
        const pulse = 1 + Math.sin(time * 3 + child.userData.pulse) * 0.12;
        child.scale.setScalar(pulse);
      }
    }

    if (this.checkActive) {
      this.checkLight.intensity = 6 + Math.sin(time * 5) * 3;
    }

    this.composer.render();
  };

  pause() {
    if (this.frame) {
      cancelAnimationFrame(this.frame);
      this.frame = null;
    }
  }

  resume() {
    if (this.ready && !this.frame) {
      this.clock.getDelta();
      this.animate();
    }
  }

  dispose() {
    if (this.frame) cancelAnimationFrame(this.frame);
    this.resizeObserver?.disconnect();
    this.renderer?.dispose();
  }
}
