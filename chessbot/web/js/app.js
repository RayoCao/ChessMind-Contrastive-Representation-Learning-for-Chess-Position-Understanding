import { api, apiMode } from "./api.js?v=57";
import { resolveSquareClick } from "./click_priority.js?v=57";
import { ChessScene } from "./scene.js?v=57";
import { drawEvalChart, drawLossChart, drawBenchChart, drawG4Chart, drawLatencyChart } from "./charts.js?v=57";
import { createLab } from "./lab.js?v=57";

/* ========================================================================== */
/* Constants                                                                  */
/* ========================================================================== */
const LEVEL_META = {
  L1: { title: "Novice", code: "L1", badge: "BASIC", subtitle: "Minimax · depth 2", short: "depth 2",
        blurb: "Sees one move ahead. Takes free material, misses the recapture.", nodes: "2.5k",
        depth: "2", cap: "2.5k", time: "1.2 s", tags: ["Plain minimax", "No pruning"] },
  L2: { title: "Adept", code: "L2", badge: "CLUB", subtitle: "Alpha-beta · depth 3", short: "depth 3",
        blurb: "Prunes the tree and orders captures first. A fair club player.", nodes: "4k",
        depth: "3", cap: "4k", time: "1.2 s", tags: ["Alpha-beta", "MVV-LVA ordering"] },
  L3: { title: "Master", code: "L3", badge: "EXPERT", subtitle: "Negamax · TT · quiescence · depth 5", short: "depth 5",
        blurb: "Negamax search with transposition tables and quiescence search.", nodes: "10k",
        depth: "5", cap: "10k", time: "1.9 s", tags: ["Alpha-Beta", "TT + quiescence"] },
  // Metadata only: the UI does not expose L3D (8 s / 500k nodes). The current
  // backend does not offer it as a normal level. Kept for legacy session labels.
  L3D: { title: "Grandmaster", code: "L3D", badge: "DEEP", subtitle: "Deep selective · 8 s", short: "deep",
        blurb: "Eight-second search with check extensions and delta pruning. Built for the macOS Chess challenge.", nodes: "500k",
        depth: "12", cap: "500k", time: "8 s", tags: ["Check extension", "Delta pruning"] },
  CUSTOM: { title: "Custom", code: "CUSTOM", badge: "RESEARCH", subtitle: "Enhanced Alpha-Beta · iterative deepening", short: "v3 search",
        blurb: "Our final custom engine uses root Alpha-Beta search with iterative deepening; MCTS rollouts are disabled.", nodes: "adaptive",
        depth: "≤6", cap: "adaptive", time: "1.5 s", tags: ["Alpha-Beta", "Iterative deepening"] },
};
const LEVEL_KEYS = ["L1", "L2", "L3", "CUSTOM"];
const SPEED_DELAY = { 0.5: 1200, 1: 700, 2: 320, 4: 140 };
const GLYPH = {
  wp: "♙", wn: "♘", wb: "♗", wr: "♖", wq: "♕", wk: "♔",
  bp: "♟", bn: "♞", bb: "♝", br: "♜", bq: "♛", bk: "♚",
};
const PROMO_NAMES = { q: "Queen", r: "Rook", b: "Bishop", n: "Knight" };

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

/* ========================================================================== */
/* State                                                                      */
/* ========================================================================== */
const S = {
  game: null,
  mode: "h2m",
  panelMode: "h2m",
  view: "play",
  tab: "match",
  level: "L2",
  side: "white",
  orientation: "white",
  selected: null,
  busy: false,
  reviewPly: null,
  pendingPromotion: null,
  resignArmedAt: 0,
  resultShownFor: null,
  lastAnimated: null,
  sound: localStorage.getItem("chessmind.sound") !== "off",
  deep: false,
  arena: { running: false, speed: 1, timer: null, score: { w: 0, d: 0, b: 0 }, counted: null },
  dnaCache: new Map(),
  lab: null,
  scene: null,
  online: true,
};
window.ChessMind = { state: S };

/* ========================================================================== */
/* Tiny utilities                                                             */
/* ========================================================================== */
const fmtNodes = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1000 ? `${(n / 1000).toFixed(1)}k` : `${n || 0}`);
const fmtMs = (ms) => (ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms || 0)} ms`);
const titleCase = (text) => String(text || "").replace(/(^|\s)\S/g, (c) => c.toUpperCase());
const cleanName = (name) => String(name || "").replace(/_/g, " ");

function fenToMatrix(fen) {
  const placement = String(fen || "").split(" ")[0];
  const rows = placement.split("/");
  return rows.map((row) => {
    const cells = [];
    for (const char of row) {
      if (/\d/.test(char)) {
        for (let i = 0; i < Number(char); i += 1) cells.push(null);
      } else {
        const color = char === char.toUpperCase() ? "w" : "b";
        cells.push(color + char.toUpperCase());
      }
    }
    while (cells.length < 8) cells.push(null);
    return cells.slice(0, 8);
  });
}

function pieceAt(matrix, square) {
  if (!matrix) return null;
  const file = square.charCodeAt(0) - 97;
  const rank = Number(square[1]);
  return matrix[8 - rank]?.[file] ?? null;
}

function toast(message, tone = "info") {
  const el = $("#toast");
  if (!el) return;
  el.textContent = message;
  el.classList.add("is-on");
  el.dataset.tone = tone;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.classList.remove("is-on"), 2800);
}

/* ========================================================================== */
/* Sound                                                                      */
/* ========================================================================== */
const Sound = {
  ctx: null,
  ensure() {
    if (!S.sound) return null;
    if (!this.ctx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return null;
      this.ctx = new AudioCtx();
    }
    if (this.ctx.state === "suspended") this.ctx.resume();
    return this.ctx;
  },
  play(kind) {
    const ctx = this.ensure();
    if (!ctx) return;
    const now = ctx.currentTime;
    const master = ctx.createGain();
    master.gain.value = 0.16;   // was 0.045 — inaudible on real speakers
    master.connect(ctx.destination);
    const tone = (freq, start, duration, type = "sine", volume = 1) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, now + start);
      gain.gain.setValueAtTime(0, now + start);
      gain.gain.linearRampToValueAtTime(volume, now + start + 0.008);
      gain.gain.exponentialRampToValueAtTime(0.001, now + start + duration);
      osc.connect(gain).connect(master);
      osc.start(now + start);
      osc.stop(now + start + duration + 0.02);
    };
    if (kind === "move") {
      tone(190, 0, 0.09, "triangle", 0.6);
      tone(320, 0.01, 0.05, "sine", 0.25);
    } else if (kind === "capture") {
      tone(110, 0, 0.16, "sawtooth", 0.35);
      tone(70, 0.02, 0.22, "sine", 0.5);
    } else if (kind === "check") {
      tone(660, 0, 0.12, "sine", 0.35);
      tone(880, 0.1, 0.18, "sine", 0.3);
    } else if (kind === "select") {
      tone(520, 0, 0.035, "sine", 0.15);
    } else if (kind === "end") {
      [392, 493.9, 587.3].forEach((freq, i) => tone(freq, i * 0.09, 0.55, "sine", 0.28));
    } else if (kind === "error") {
      tone(160, 0, 0.18, "square", 0.2);
    }
  },
};

/* ========================================================================== */
/* Boot                                                                       */
/* ========================================================================== */
document.addEventListener("DOMContentLoaded", () => { boot().catch((error) => { console.error("BOOT FAILED", error && error.stack || error); window.__errors.push(String(error && error.stack || error)); }); });

async function boot() {
  bindNavigation();
  bindPanel();
  bindDock();
  bindKeyboard();
  bindDialogs();
  bindChrome();
  bindHome();

  const canvas = $("#board3d");
  const scene = new ChessScene(canvas, { onSquareClick: handleSquareClick });
  S.scene = scene;
  scene.init();
  // Test hook: the probe in tools/test_web3d.py reads internal state here
  window.__cm = { S, scene, api, handleSquareClick, attemptMove, startH2M };

  try {
    const state = await api.state();
    S.game = state.game;
    S.mode = state.game.mode;
    S.panelMode = state.game.mode;
    S.orientation = state.game.mode === "h2m" && state.game.human_side === "black" ? "black" : "white";
    applyGame(state, { animate: false, initial: true });
    apiMode().then((m) => { S.apiMode = m; setOnline(true); });
  } catch (error) {
    setOnline(false);
    const small = $(".loader-inner small");
    if (small) small.textContent = error.message;
    const inner = $(".loader-inner");
    if (inner && !inner.querySelector(".loader-retry")) {
      const retry = document.createElement("button");
      retry.className = "btn-ghost loader-retry";
      retry.textContent = "Retry connection";
      retry.addEventListener("click", () => window.location.reload());
      inner.appendChild(retry);
    }
    toast(error.message, "error");
    return;
  }

  buildLevels();
  renderSetupState();
  buildArenaSelects();
  buildSideSegment();
  updatePanelMode();
  // Landing page is the dashboard, not the board
  setView("home");
  window.setTimeout(() => $("#loader")?.classList.add("is-done"), 380);
  window.setTimeout(() => $("#loader")?.remove(), 1500);
}

/* ========================================================================== */
/* Game state application                                                     */
/* ========================================================================== */
function applyGame(state, options = {}) {
  const { animate = true, initial = false } = options;
  if (!state?.game) return;
  const game = state.game;
  const previousBoard = S.game?.board;
  const isNewGame = !S.game || S.game.id !== game.id || initial;

  S.game = game;
  S.mode = game.mode;

  if (isNewGame) {
    S.selected = null;
    S.reviewPly = null;
    S.resultShownFor = null;
    S.lastAnimated = null;
    S.arena.counted = null;
    S.orientation = game.mode === "h2m" && game.human_side === "black" ? "black" : "white";
    if (game.mode === "h2m") {
      const engineSpec = game.players.white.kind === "engine" ? game.players.white : game.players.black;
      if (engineSpec?.level === "L3D") {
        S.level = "L3";
        S.deep = true;
      } else if (engineSpec && LEVEL_META[engineSpec.level]) {
        S.level = engineSpec.level;
        S.deep = false;
      }
    }
  }

  const last = game.last_move;
  const lastKey = last ? `${last.uci}-${game.ply}` : null;
  const shouldAnimate = animate && !initial && lastKey && S.lastAnimated !== lastKey && !S.reviewPly;

  let lastMove = null;
  if (shouldAnimate && last) {
    const movedPiece = pieceAt(game.board, last.to);
    lastMove = {
      from: last.from,
      to: last.to,
      piece: movedPiece ? movedPiece[1].toLowerCase() : null,
    };
    S.lastAnimated = lastKey;
  } else if (lastKey) {
    S.lastAnimated = lastKey;
  }

  S.scene.setPosition(game.board, {
    lastMove,
    checkSquare: game.check_square,
    animate: Boolean(lastMove),
    orientation: S.orientation,
    interactive: false,
  });

  if (S.selected && game.legal?.[S.selected]) {
    S.scene.select(S.selected, game.legal[S.selected]);
  } else {
    S.selected = null;
  }

  renderAll();

  if (lastMove) {
    let capture = false;
    if (previousBoard) {
      const target = pieceAt(previousBoard, lastMove.to);
      const mover = pieceAt(previousBoard, lastMove.from);
      capture = Boolean(target) || Boolean(mover && mover[1] === "P" && lastMove.from[0] !== lastMove.to[0]);
    }
    Sound.play(capture ? "capture" : "move");
    if (game.check) window.setTimeout(() => Sound.play("check"), 120);
  }

  updateInteractive();
  if (game.status === "finished") handleFinished(game);
}

function canHumanMove() {
  const game = S.game;
  if (!game || S.busy || S.reviewPly != null) return false;
  if (game.mode !== "h2m" || game.status !== "playing") return false;
  return game.players[game.side_to_move]?.kind === "human";
}

function updateInteractive() {
  S.scene?.setInteractive(canHumanMove());
}

function renderAll() {
  renderModeChip();
  renderPlayers();
  renderEval();
  renderMoves();
  renderInsight();
  renderControls();
  renderArena();
  renderSetupState();
}

function playerSpec(side) {
  return S.game?.players?.[side] || { kind: "human", level: null };
}

function playerName(side) {
  const spec = playerSpec(side);
  if (spec.kind === "human") return "You";
  return `ChessMind ${LEVEL_META[spec.level]?.title || spec.level}`;
}

function sideLabel(side) {
  return side === "white" ? "White" : "Black";
}

/* -------------------------------------------------------------------------- */
/* Rendering: header, players, eval                                           */
/* -------------------------------------------------------------------------- */
function renderModeChip() {
  const chip = $("#mode-chip span");
  if (!chip || !S.game) return;
  const { mode, players } = S.game;
  if (mode === "m2m") {
    chip.textContent = `Arena · ${players.white.level} vs ${players.black.level}`;
  } else {
    const bot = players.white.kind === "engine" ? players.white.level : players.black.level;
    chip.textContent = `Human vs ${bot === "L3D" ? "Deep" : bot}`;
  }
}

function renderPlayers() {
  const game = S.game;
  if (!game) return;
  const bottomSide = S.orientation === "black" ? "black" : "white";
  const topSide = bottomSide === "white" ? "black" : "white";

  const update = (side, prefix) => {
    const spec = playerSpec(side);
    const name = $("#name-" + prefix);
    const sub = $("#sub-" + prefix);
    const disc = $("#disc-" + prefix);
    const captured = $("#cap-" + prefix);
    const adv = $("#adv-" + prefix);
    const card = $("#player-" + prefix);
    if (!name) return;
    name.textContent = playerName(side).replace("ChessMind ", "");
    sub.textContent = spec.kind === "human"
      ? `Human · ${sideLabel(side)}`
      : `${spec.level} · ${LEVEL_META[spec.level]?.short || "engine"}`;
    disc.textContent = side === "white" ? "♔" : "♚";
    disc.className = `player-disc ${side}`;

    const taken = side === "white" ? game.captured.white : game.captured.black;
    const glyphColor = side === "white" ? "b" : "w";
    captured.textContent = taken.map((piece) => GLYPH[glyphColor + piece] || "").join("");

    const diff = game.material.diff;
    const advantage = side === "white" ? diff : -diff;
    adv.textContent = advantage > 0 ? `+${advantage}` : "";

    const active = game.status === "playing" && game.side_to_move === side;
    card.classList.toggle("is-active", active);
    card.dataset.side = side;
  };

  update(topSide, "top");
  update(bottomSide, "bottom");

  const turnDot = $("#turn-dot");
  const turnText = $("#turn-text");
  if (turnDot && turnText) {
    turnDot.className = `turn-dot ${game.side_to_move}`;
    if (game.status === "finished") {
      turnText.textContent = game.termination_label || "Game over";
    } else {
      turnText.textContent = `${sideLabel(game.side_to_move)} to move${game.check ? " · check" : ""}`;
    }
  }
}

function renderEval() {
  const game = S.game;
  if (!game) return;
  const { cp, mate } = game.eval;
  const fill = $("#eval-fill");
  const num = $("#eval-num");
  const track = $("#eval-track");
  if (!fill) return;
  let percent;
  if (mate) {
    percent = cp > 0 ? 99 : 1;
    num.textContent = cp > 0 ? "MATE" : "-MATE";
  } else {
    percent = 50 + 50 * Math.tanh(cp / 520);
    percent = Math.max(2, Math.min(98, percent));
    num.textContent = `${cp >= 0 ? "+" : ""}${(cp / 100).toFixed(2)}`;
  }
  fill.style.transform = `scaleY(${percent / 100})`;
  track.classList.toggle("is-black", percent < 50);
  fill.style.background = percent < 50
    ? "linear-gradient(180deg,#2b3444,#11151d)"
    : "linear-gradient(180deg,#f4ecdb,#c9d4df)";
  track.setAttribute("aria-label", `Evaluation ${num.textContent}`);
}

/* -------------------------------------------------------------------------- */
/* Rendering: moves                                                           */
/* -------------------------------------------------------------------------- */
function moveEvalWhite(record) {
  const spec = S.game?.players?.[record.color];
  if (spec?.level === "CUSTOM") return null;
  const score = Number(record.score);
  if (!Number.isFinite(score)) return null;
  return record.color === "white" ? score : -score;
}

function renderMoves() {
  const game = S.game;
  if (!game) return;
  const body = $("#move-body");
  const empty = $("#moves-empty");
  if (!body) return;
  const count = game.history.length;
  $("#move-count").textContent = String(count);
  if (!count) {
    body.innerHTML = "";
    empty.hidden = false;
    return;
  }
  empty.hidden = true;
  let html = "";
  for (let i = 0; i < count; i += 2) {
    const white = game.history[i];
    const black = game.history[i + 1];
    const lastOfRow = black || white;
    const rawCp = moveEvalWhite(lastOfRow);
    const cp = rawCp == null ? null : (Math.abs(rawCp) < 5 ? 0 : rawCp);
    const value = black
      ? (cp == null ? "—" : `${cp > 0 ? "+" : ""}${(cp / 100).toFixed(1)}`)
      : "";
    const rowClass = game.ply === lastOfRow.ply ? "is-current" : "";
    html += `<tr class="${rowClass}" data-ply="${lastOfRow.ply}">
      <td>${i / 2 + 1}</td>
      <td class="mv-white" data-ply="${white.ply}">${white.san}</td>
      <td class="mv-black" data-ply="${black ? black.ply : ""}">${black ? black.san : ""}</td>
      <td class="num">${black ? value : ""}</td>
    </tr>`;
  }
  body.innerHTML = html;
  const scroller = body.closest(".moves-scroll");
  if (scroller) scroller.scrollTop = scroller.scrollHeight;
}

/* -------------------------------------------------------------------------- */
/* Rendering: insight                                                         */
/* -------------------------------------------------------------------------- */
function renderInsight() {
  const game = S.game;
  if (!game) return;
  const series = [];
  for (const record of game.history) {
    const cp = moveEvalWhite(record);
    if (cp != null) series.push(cp);
  }
  series.push(game.eval.mate ? (game.eval.cp > 0 ? 800 : -800) : game.eval.cp);
  drawEvalChart($("#eval-chart"), series, 96);
  $("#eval-chart-last").textContent = game.eval.mate ? "MATE" : `${game.eval.cp >= 0 ? "+" : ""}${(game.eval.cp / 100).toFixed(2)}`;

  const lastEngine = [...game.history].reverse().find((record) => record.depth > 0);
  let scoreText = lastEngine ? moveEvalWhite(lastEngine) : null;
  if (scoreText != null && Math.abs(scoreText) < 5) scoreText = 0;
  $("#m-score").textContent = scoreText == null ? "—" : `${scoreText > 0 ? "+" : ""}${(scoreText / 100).toFixed(2)}`;
  $("#m-depth").textContent = lastEngine ? String(lastEngine.depth) : "—";
  $("#m-nodes").textContent = lastEngine ? fmtNodes(lastEngine.nodes) : "—";
  $("#m-time").textContent = lastEngine ? fmtMs(lastEngine.ms) : "—";

  const analysis = game.analysis || { material: 0, pst: 0, mobility: 0 };
  const setBar = (id, value, scale) => {
    const fill = $("#bar-" + id + "-fill");
    const label = $("#bar-" + id);
    if (!fill) return;
    const pct = Math.max(6, Math.min(94, 50 + (value / scale) * 50));
    fill.style.width = `${pct}%`;
    label.textContent = `${value > 0 ? "+" : ""}${value}`;
  };
  setBar("material", analysis.material, 900);
  setBar("pst", analysis.pst, 260);
  setBar("mobility", analysis.mobility, 30);

  const phase = game.ply < 12 ? "opening" : game.ply > 40 || (analysis.material === 0 && game.ply > 30) ? "endgame" : "middlegame";
  $("#insight-phase").textContent = phase;

  if (S.tab === "insight" && !S.reviewPly) {
    loadDNA({ silent: true });
  }
}

/* -------------------------------------------------------------------------- */
/* Rendering: controls / setup / arena                                        */
/* -------------------------------------------------------------------------- */
function renderControls() {
  const game = S.game;
  const undo = $('[data-action="undo"]');
  const hint = $('[data-action="hint"]');
  const resign = $('[data-action="resign"]');
  const pgn = $('[data-action="pgn"]');
  if (undo) undo.disabled = !game || !game.history.length || S.busy;
  if (hint) hint.disabled = !game || game.status !== "playing" || S.busy || game.mode !== "h2m";
  if (resign) resign.disabled = !game || game.status !== "playing" || game.mode !== "h2m";
  if (pgn) pgn.disabled = !game || !game.history.length;
  $$(".dock-btn").forEach((button) => {
    button.style.opacity = button.disabled ? "0.4" : "";
    button.style.pointerEvents = button.disabled ? "none" : "";
  });
}

function buildLevels() {
  const grid = $("#level-grid");
  if (!grid || grid.childElementCount) return;
  grid.innerHTML = LEVEL_KEYS.map((key) => {
    const meta = LEVEL_META[key];
    return `<button class="level-card${key === S.level ? " is-active" : ""}" data-level="${key}">
      <div class="lvl-top"><span class="lvl-code">${meta.code}</span><span class="lvl-badge">${meta.badge}</span></div>
      <strong>${meta.title}</strong>
      <p>${meta.blurb}</p>
      <div class="lvl-stats"><span>${meta.subtitle}</span></div>
    </button>`;
  }).join("");
  grid.addEventListener("click", (event) => {
    const card = event.target.closest("[data-level]");
    if (!card) return;
    S.level = card.dataset.level;
    if (S.level !== "L3") S.deep = false;
    renderSetupState();
  });
}

function buildSideSegment() {
  const segment = $("#side-segment");
  if (!segment) return;
  segment.addEventListener("click", (event) => {
    const button = event.target.closest("[data-side]");
    if (!button) return;
    S.side = button.dataset.side;
    $$("button", segment).forEach((item) => item.classList.toggle("is-active", item === button));
  });
}

function renderSetupState() {
  $$("#level-grid .level-card").forEach((card) => {
    card.classList.toggle("is-active", card.dataset.level === S.level);
  });
  const deepAvailable = S.level === "L3";
  const meta = deepAvailable && S.deep ? LEVEL_META.L3D : LEVEL_META[S.level];
  const profile = $("#engine-profile");
  const deepToggle = $("#deep-toggle");
  if (deepToggle) {
    deepToggle.checked = deepAvailable && S.deep;
    deepToggle.disabled = !deepAvailable;
    $("#deep-row")?.classList.toggle("is-disabled", !deepAvailable);
  }
  if (!profile || !meta) return;
  $("#profile-code").textContent = meta.code;
  $("#profile-name").textContent = meta.title;
  $("#profile-badge").textContent = meta.badge;
  $("#profile-depth").textContent = meta.depth;
  $("#profile-nodes").textContent = meta.cap;
  $("#profile-time").textContent = meta.time;
  $("#profile-tags").innerHTML = meta.tags.map((tag) => `<span>${tag}</span>`).join("");
  $("#profile-blurb").textContent = meta.blurb;
}

function buildArenaSelects() {
  const options = LEVEL_KEYS.map((key) => `<option value="${key}">${LEVEL_META[key].title} · ${key}</option>`).join("");
  const white = $("#arena-white");
  const black = $("#arena-black");
  if (!white || !black) return;
  white.innerHTML = options;
  black.innerHTML = options;
  white.value = "L2";
  black.value = "L1";
  white.addEventListener("change", () => {
    S.arena.running = false;
    renderArena();
  });
  black.addEventListener("change", () => {
    S.arena.running = false;
    renderArena();
  });
}

function updatePanelMode() {
  const isArena = S.panelMode === "m2m";
  // The human page only offers Human vs AI, the arena page only AI vs AI — they
  // are separate product pages, so switching happens on the home screen only.
  $$(".mode-switch button").forEach((button) => {
    const isCurrent = button.dataset.mode === S.panelMode;
    button.hidden = !isCurrent;
    button.classList.toggle("is-active", isCurrent);
  });
  $("#setup-h2m").hidden = isArena;
  $("#setup-m2m").hidden = !isArena;
  renderArena();
}

function renderArena() {
  const button = $("#arena-start");
  if (!button) return;
  const label = $("#arena-start span");
  const icon = $("#arena-start use");
  const game = S.game;
  const isArena = game?.mode === "m2m";
  const running = S.arena.running && isArena && game?.status === "playing";
  // Button label: running -> Pause; paused after moves -> Resume; fresh -> Start match
  const played = (game?.history || []).length > 0;
  if (label) {
    label.textContent = running ? "Pause"
      : (isArena && game?.status === "playing" && played ? "Resume" : "Start match");
  }
  if (icon) icon.setAttribute("href", running ? "#i-pause" : "#i-play");

  const score = S.arena.score;
  $("#score-w").textContent = String(score.w);
  $("#score-d").textContent = String(score.d);
  $("#score-b").textContent = String(score.b);

  const lastOf = (color) => [...(game?.history || [])].reverse().find((record) => record.color === color);
  const fill = (color, prefix) => {
    const record = lastOf(color);
    const depth = $("#tel-" + prefix + "-depth");
    const nodes = $("#tel-" + prefix + "-nodes");
    const time = $("#tel-" + prefix + "-time");
    if (depth) depth.textContent = record && record.depth ? String(record.depth) : "—";
    if (nodes) nodes.textContent = record ? fmtNodes(record.nodes || 0) : "—";
    if (time) time.textContent = record ? fmtMs(record.ms || 0) : "—";
  };
  fill("white", "w");
  fill("black", "b");

  const log = $("#arena-log-moves");
  if (log) {
    const recent = (game?.history || []).slice(-14);
    log.innerHTML = recent.length
      ? recent.map((record, index) =>
          `<span class="${index === recent.length - 1 ? "is-last" : ""}">${record.san}</span>`
        ).join("")
      : '<span class="muted">Waiting for the first move…</span>';
  }
  const turn = $("#arena-turn");
  if (turn && game) {
    turn.textContent = game.status === "finished"
      ? (game.result || "finished")
      : `${sideLabel(game.side_to_move)} to move`;
  }
  const series = [];
  for (const record of game?.history || []) {
    const value = moveEvalWhite(record);
    if (value != null) series.push(value);
  }
  if (game?.eval && !game.eval.mate) series.push(game.eval.cp);
  drawEvalChart($("#arena-eval"), series.length ? series : [0], 64);
}

/* -------------------------------------------------------------------------- */
/* Interaction                                                                */
/* -------------------------------------------------------------------------- */
function handleSquareClick(square, info = {}) {
  if (!canHumanMove()) {
    S.selected = null;
    S.scene.clearSelection();
    return;
  }
  // Hit priority: pieces stand well above the board, so the ray toward a target
  // square often passes through a neighbour first. The pure function
  // resolveSquareClick decides move / select / clear for every click.
  const decision = resolveSquareClick(square, info, S.selected, S.game?.legal || {});
  if (decision.kind === "move") {
    void attemptMove(decision.from, decision.to);
    return;
  }
  if (decision.kind === "select") {
    S.selected = decision.square;
    S.scene.select(decision.square, S.game.legal[decision.square]);
    Sound.play("select");
    return;
  }
  S.selected = null;
  S.scene.clearSelection();
}

async function attemptMove(from, to) {
  const game = S.game;
  const moving = pieceAt(game.board, from);
  if (!moving) return;
  const targetRank = to[1];
  if (moving[1] === "P" && (targetRank === "8" || targetRank === "1")) {
    S.pendingPromotion = { from, to };
    $("#promotion-dialog").showModal();
    return;
  }
  await playHuman(from + to);
}

async function playHuman(uci) {
  if (S.busy) return;
  const token = S.game?.id;
  S.busy = true;
  S.selected = null;
  S.scene.clearSelection();
  renderControls();
  updateInteractive();
  try {
    const state = await api.move(uci);
    if (S.game?.id !== token) return;
    applyGame(state);
    setOnline(true);
  } catch (error) {
    toast(error.message, "error");
    Sound.play("error");
    setOnline(false);
  } finally {
    S.busy = false;
    updateInteractive();
    renderControls();
  }
  if (S.game?.status === "playing" && playerSpec(S.game.side_to_move).kind === "engine") {
    window.setTimeout(() => void playAI(), 260);
  }
}

async function playAI() {
  if (S.busy || !S.game) return;
  if (S.game.status !== "playing") return;
  const side = S.game.side_to_move;
  if (playerSpec(side).kind !== "engine") return;
  const token = S.game.id;
  S.busy = true;
  showThinking(side);
  renderControls();
  updateInteractive();
  try {
    const movetime = S.arena.running && S.arena.speed === 4 ? 250 : undefined;
    const state = await api.ai(movetime);
    hideThinking();
    if (S.game?.id !== token) return;
    applyGame(state);
    setOnline(true);
  } catch (error) {
    hideThinking();
    toast(error.message, "error");
    setOnline(false);
  } finally {
    S.busy = false;
    hideThinking();
    updateInteractive();
    renderControls();
  }
}

function showThinking(side) {
  const el = $("#thinking");
  if (!el) return;
  $("#thinking-name").textContent = playerName(side);
  el.hidden = false;
}

function hideThinking() {
  const el = $("#thinking");
  if (el) el.hidden = true;
}

/* -------------------------------------------------------------------------- */
/* Game lifecycle                                                             */
/* -------------------------------------------------------------------------- */
async function startH2M() {
  const side = S.side === "random" ? (Math.random() < 0.5 ? "white" : "black") : S.side;
  const human = { kind: "human" };
  const level = S.level === "L3" && S.deep ? "L3D" : S.level;
  const engine = { kind: "engine", level };
  const white = side === "white" ? human : engine;
  const black = side === "white" ? engine : human;
  try {
    const state = await api.newGame({ mode: "h2m", white, black });
    S.mode = "h2m";
    S.panelMode = "h2m";
    S.arena.running = false;
    clearArenaTimer();
    S.orientation = side === "black" ? "black" : "white";
    applyGame(state, { animate: false });
    updatePanelMode();
    setView("play");
    toast(`New match · ${LEVEL_META[level].title} awaits`);
    if (side === "black") window.setTimeout(() => void playAI(), 500);
  } catch (error) {
    toast(error.message, "error");
  }
}

/* Prepare the position without starting: initial board, empty log, Start is live */
async function prepareArena() {
  const white = { kind: "engine", level: $("#arena-white")?.value || "L2" };
  const black = { kind: "engine", level: $("#arena-black")?.value || "L1" };
  try {
    const state = await api.newGame({ mode: "m2m", white, black });
    S.mode = "m2m";
    S.arena.running = false;
    S.arena.score = { w: 0, d: 0, b: 0 };
    applyGame(state, { animate: false });
    renderArena();
  } catch (error) {
    toast(error?.message || "Could not set up the exhibition", "error");
  }
}

async function startArena() {
  const white = { kind: "engine", level: $("#arena-white").value };
  const black = { kind: "engine", level: $("#arena-black").value };
  try {
    const state = await api.newGame({ mode: "m2m", white, black });
    S.mode = "m2m";
    S.arena.score = { w: 0, d: 0, b: 0 };
    S.arena.running = true;
    applyGame(state, { animate: false });
    renderArena();
    scheduleArena(300);
    toast(`Arena · ${LEVEL_META[white.level].title} vs ${LEVEL_META[black.level].title}`);
  } catch (error) {
    toast(error.message, "error");
  }
}

function clearArenaTimer() {
  if (S.arena.timer) window.clearTimeout(S.arena.timer);
  S.arena.timer = null;
}

function scheduleArena(delay) {
  clearArenaTimer();
  if (!S.arena.running) return;
  S.arena.timer = window.setTimeout(() => void arenaStep(), delay);
}

async function arenaStep() {
  if (!S.arena.running || S.busy) return;
  const game = S.game;
  if (!game || game.mode !== "m2m" || game.status !== "playing") {
    S.arena.running = false;
    renderArena();
    return;
  }
  if (playerSpec(game.side_to_move).kind !== "engine") return;
  await playAI();
  if (!S.arena.running) return;
  if (S.game.status !== "playing") {
    S.arena.running = false;
    renderArena();
    return;
  }
  scheduleArena(SPEED_DELAY[S.arena.speed] || 700);
}

async function arenaToggle() {
  const game = S.game;
  if (!game || game.mode !== "m2m" || game.status !== "playing") {
    await startArena();
    return;
  }
  if (S.arena.running) {
    S.arena.running = false;
    clearArenaTimer();
    toast("Arena paused");
  } else {
    S.arena.running = true;
    scheduleArena(180);
    toast("Arena resumed");
  }
  renderArena();
}

function handleFinished(game) {
  const key = `${game.id}-${game.plies}-${game.result}`;
  if (S.resultShownFor === key) return;
  S.resultShownFor = key;
  if (game.mode === "m2m" && S.arena.counted !== game.id) {
    S.arena.counted = game.id;
    S.arena.running = false;
    if (game.winner === "white") S.arena.score.w += 1;
    else if (game.winner === "black") S.arena.score.b += 1;
    else S.arena.score.d += 1;
    renderArena();
  }
  Sound.play("end");
  window.setTimeout(() => showResult(game), 650);
}

function showResult(game) {
  const human = game.human_side;
  let title = "Draw";
  let sub = game.termination_label || "Game drawn";
  let emblem = "½";
  if (game.winner) {
    if (human) {
      title = game.winner === human ? "Victory." : "Defeat.";
    } else {
      title = `${sideLabel(game.winner)} wins`;
    }
    sub = `${sideLabel(game.winner)} wins by ${String(game.termination_label || "").toLowerCase() || "a decisive line"}`;
    emblem = game.winner === "white" ? "♔" : "♚";
  } else if (game.termination === "resign") {
    title = human ? "Resigned." : "Resignation";
  }

  $("#result-title").textContent = title;
  $("#result-sub").textContent = sub;
  $("#result-emblem").textContent = emblem;
  const nodes = game.history.reduce((sum, record) => sum + (record.nodes || 0), 0);
  const ms = game.history.reduce((sum, record) => sum + (record.ms || 0), 0);
  $("#result-stats").innerHTML = `
    <div><span>Moves</span><b>${Math.ceil((game.ply || 0) / 2)}</b></div>
    <div><span>Nodes</span><b>${fmtNodes(nodes)}</b></div>
    <div><span>Think time</span><b>${fmtMs(ms)}</b></div>`;
  const dialog = $("#result-dialog");
  if (!dialog.open) dialog.showModal();
}

async function rematch() {
  $("#result-dialog").close();
  if (S.game?.mode === "m2m") await startArena();
  else await startH2M();
}

async function undoMove() {
  const game = S.game;
  if (!game || !game.history.length || S.busy) return;
  const last = game.history[game.history.length - 1];
  const human = game.human_side;
  let plies = 2;
  if (!human) plies = 1;
  else if (last.color === human) plies = 1;
  S.busy = true;
  try {
    const state = await api.undo(plies);
    applyGame(state, { animate: false });
    toast("Move taken back");
  } catch (error) {
    toast(error.message, "error");
  } finally {
    S.busy = false;
    updateInteractive();
    renderControls();
  }
}

async function requestHint() {
  const game = S.game;
  if (!game || game.status !== "playing" || S.busy || game.mode !== "h2m") return;
  if (playerSpec(game.side_to_move).kind === "human") {
    S.busy = true;
    showThinking(game.side_to_move);
    try {
      const response = await api.hint();
      const hint = response.hint;
      if (hint?.move) {
        S.scene.showHint(hint.move.slice(0, 2), hint.move.slice(2, 4));
        const cp = hint.score == null ? null : (game.side_to_move === "white" ? hint.score : -hint.score);
        const evalText = cp == null ? "" : ` · ${cp >= 0 ? "+" : ""}${(cp / 100).toFixed(2)}`;
        toast(`${LEVEL_META[hint.level]?.title || hint.level} suggests ${hint.san}${evalText}`);
      } else {
        toast("No move available");
      }
    } catch (error) {
      toast(error.message, "error");
    } finally {
      S.busy = false;
      hideThinking();
      updateInteractive();
      renderControls();
    }
  }
}

async function resignGame() {
  if (!S.game || S.game.status !== "playing" || S.game.mode !== "h2m") return;
  const now = Date.now();
  if (now - S.resignArmedAt > 3200) {
    S.resignArmedAt = now;
    toast("Tap resign again to confirm");
    return;
  }
  S.resignArmedAt = 0;
  try {
    const state = await api.resign();
    applyGame(state);
  } catch (error) {
    toast(error.message, "error");
  }
}

function flipBoard() {
  S.orientation = S.orientation === "white" ? "black" : "white";
  S.scene.setOrientation(S.orientation, true);
  renderPlayers();
  toast(`Viewing from ${S.orientation}`);
}

/* -------------------------------------------------------------------------- */
/* Position DNA                                                               */
/* -------------------------------------------------------------------------- */
async function loadDNA({ silent = false } = {}) {
  if (!S.game || S.reviewPly != null) return;
  const fen = S.game.fen;
  const body = $("#dna-body");
  if (!body) return;
  if (S.dnaCache.has(fen)) {
    renderDNA(S.dnaCache.get(fen));
    return;
  }
  if (!S.dnaPending) S.dnaPending = new Set();
  if (S.dnaPending.has(fen)) return;
  S.dnaPending.add(fen);
  if (!silent) body.innerHTML = '<p class="dna-placeholder">Encoding position…</p>';
  try {
    const data = await api.dna(fen);
    S.dnaCache.set(fen, data);
    if (S.game?.fen === fen) renderDNA(data);
  } catch (error) {
    body.innerHTML = `<p class="dna-placeholder">${error.message}</p>`;
  } finally {
    S.dnaPending.delete(fen);
  }
}

function renderDNA(data) {
  const body = $("#dna-body");
  if (!body) return;
  if (!data || data.available === false) {
    body.innerHTML = `<p class="dna-placeholder">${data?.error || "Contrastive module is not available."}</p>`;
    return;
  }
  if (data.ok === false) {
    body.innerHTML = `<p class="dna-placeholder">${data.error || "Could not encode this position."}</p>`;
    return;
  }
  const groups = Object.entries(data.features || {});
  const maxGroup = groups.filter(([name]) => name !== "tempo").reduce((peak, [, value]) => Math.max(peak, Math.abs(Number(value) || 0)), 0);
  const balanced = maxGroup < 0.06;
  const rows = groups.map(([name, value]) => {
    const v = Math.max(-1, Math.min(1, Number(value) || 0));
    const width = Math.abs(v) * 50;
    const left = v >= 0 ? 50 : 50 - width;
    return `<div class="dna-row">
      <span>${cleanName(name)}</span>
      <div class="track"><i style="left:${left}%;width:${Math.max(1, width)}%;"></i></div>
      <b>${v > 0 ? "+" : ""}${v.toFixed(2)}</b>
    </div>`;
  }).join("");
  const pills = (data.top || []).slice(0, 4).map((item) =>
    `<span class="dna-pill">${cleanName(item.name)} ${item.value > 0 ? "+" : ""}${Number(item.value).toFixed(2)}</span>`
  ).join("");
  let cluster = "";
  if (balanced) {
    cluster = '<div class="dna-cluster">Balanced position — the encoder sees no side with a strategic edge.</div>';
  } else if (data.cluster_label) {
    cluster = `<div class="dna-cluster">Nearest prototype <b>${data.cluster_label}</b> · ${Math.round((data.cluster_confidence || 0) * 100)}% fit</div>`;
  }
  body.innerHTML = `<div class="dna-bars">${rows}</div>${pills ? `<div class="dna-signature"><span>Signature</span>${pills}</div>` : ""}${cluster}`;
  if (data.phase) $("#insight-phase").textContent = data.phase;
}

/* -------------------------------------------------------------------------- */
/* Review mode                                                                */
/* -------------------------------------------------------------------------- */
function reviewPly(ply) {
  const game = S.game;
  if (!game || !ply) return;
  const record = game.history[Number(ply) - 1];
  if (!record) return;
  S.reviewPly = Number(ply);
  S.scene.clearSelection();
  S.selected = null;
  S.scene.setPosition(fenToMatrix(record.fen), {
    lastMove: { from: record.uci.slice(0, 2), to: record.uci.slice(2, 4), piece: null },
    checkSquare: null,
    animate: false,
    orientation: S.orientation,
    interactive: false,
  });
  $("#review-chip").hidden = false;
  $$("#move-body tr").forEach((row) => row.classList.toggle("is-current", Number(row.dataset.ply) === S.reviewPly));
  toast(`Move ${Math.ceil(S.reviewPly / 2)} · ${record.san}`);
}

function exitReview() {
  if (S.reviewPly == null) return;
  S.reviewPly = null;
  $("#review-chip").hidden = true;
  applyGame({ game: S.game }, { animate: false });
}

/* ========================================================================== */
/* Event bindings                                                             */
/* ========================================================================== */
function bindNavigation() {
  $$("[data-nav]").forEach((element) => {
    element.addEventListener("click", (event) => {
      event.preventDefault();
      setView(element.dataset.nav);
    });
  });
  $("#btn-cam-left")?.addEventListener("click", () => S.scene.orbit(0.42));
  $("#btn-cam-right")?.addEventListener("click", () => S.scene.orbit(-0.42));
  $("#btn-cam-reset")?.addEventListener("click", () => S.scene.resetCamera());
  $("#exit-review")?.addEventListener("click", exitReview);
}

function markNav(view) {
  $$(".nav-link").forEach((link) => {
    link.classList.toggle("is-active", link.dataset.nav === view);
  });
}

/* -------------------------------------------------------------------------- */
/* Home dashboard                                                             */
/* -------------------------------------------------------------------------- */
const HOME_LEVEL_EN = { L1: "Novice", L2: "Adept", L3: "Master", CUSTOM: "Custom" };

/* Home summary of the current settings; live-updates with the dropdowns */
function renderHomeBrief() {
  const el = $("#home-brief");
  if (!el) return;
  const level = $("#home-level")?.value || "L2";
  const side = $("#home-side")?.value || "white";
  const meta = LEVEL_META[level] || {};
  const sideText = side === "black" ? "You play Black" : side === "random" ? "Random side" : "You play White";
  const parts = [
    `<span class="hb-label">CURRENT</span>`,
    `<b>${HOME_LEVEL_EN[level] || level}</b>`,
    `<span class="hb-dot"></span><span>depth ${meta.depth || "—"}</span>`,
    `<span class="hb-dot"></span><span>${meta.cap || "—"} nodes</span>`,
    `<span class="hb-dot"></span><span>${meta.time || "—"} / move</span>`,
    `<span class="hb-dot"></span><span class="hb-side">${sideText}</span>`,
  ];
  el.innerHTML = parts.join("");
}

function bindHome() {
  const start = $("#home-start");
  if (start) {
    start.addEventListener("click", () => {
      S.level = $("#home-level")?.value || "L2";
      S.deep = false;
      S.side = $("#home-side")?.value || "white";
      renderSetupState?.();
      void startH2M();
    });
  }
  $$("[data-home-nav]").forEach((button) => {
    button.addEventListener("click", () => setView(button.dataset.homeNav));
  });

  $("#home-level")?.addEventListener("change", renderHomeBrief);
  $("#home-side")?.addEventListener("change", renderHomeBrief);
  renderHomeBrief();

  // Thumbnail board: plain CSS squares plus piece glyphs, no image request
  const board = $("#home-board");
  if (!board || board.childElementCount) return;
  const LIGHT = "#f2e9d6";
  const DARK = "#1f3a3f";
  const back = ["♜", "♞", "♝", "♛", "♚", "♝", "♞", "♜"];
  const pawn = "♟";
  const cells = [];
  for (let row = 0; row < 8; row += 1) {
    for (let col = 0; col < 8; col += 1) {
      const isDark = (row + col) % 2 === 1;
      const bg = isDark ? DARK : LIGHT;
      const fg = isDark ? LIGHT : DARK;
      let glyph = "";
      if (row === 0) glyph = back[col];
      else if (row === 1) glyph = pawn;
      else if (row === 6) glyph = "♙";
      else if (row === 7) glyph = ["♖", "♘", "♗", "♕", "♔", "♗", "♘", "♖"][col];
      cells.push(`<i style="background:${bg};color:${fg}">${glyph}</i>`);
    }
  }
  board.innerHTML = cells.join("");
}

function setView(view) {
  S.view = view;
  const isHome = view === "home";
  const isArena = view === "arena";
  const isLab = view === "lab";
  const isAbout = view === "about";
  document.body.dataset.view = isHome ? "home" : isLab ? "lab" : isAbout ? "about" : "play";
  $("#app").hidden = isHome || isLab || isAbout;
  $("#view-home").hidden = !isHome;
  $("#view-lab").hidden = !isLab;
  $("#view-about").hidden = !isAbout;
  markNav(view);
  if (isHome) return;

  if (view === "arena") {
    S.panelMode = "m2m";
    updatePanelMode();
    setTab("match");
  } else if (view === "play") {
    S.panelMode = "h2m";
    updatePanelMode();
  } else if (view === "lab") {
    ensureLab();
  }
  if (view === "play" || view === "arena") {
    S.scene.resume();
    window.setTimeout(() => S.scene.resize(), 60);
  } else {
    S.scene.pause();
  }

  // Entering via "AI vs AI" only prepares a clean initial position; the user
  // presses Start to run it. It used to auto-run, and the offline engine played
  // dozens of moves in seconds, which looked like the previous game was reloaded.
  if (isArena && (!S.game || S.game.mode !== "m2m")) {
    void prepareArena();
  }
}

function bindPanel() {
  $$(".mode-switch button").forEach((button) => {
    button.addEventListener("click", () => {
      S.panelMode = button.dataset.mode;
      setView(S.panelMode === "m2m" ? "arena" : "play");
    });
  });
  $$(".panel-tab").forEach((button) => {
    button.addEventListener("click", () => setTab(button.dataset.tab));
  });
  $("#start-h2m")?.addEventListener("click", () => void startH2M());
  $("#arena-start")?.addEventListener("click", () => void arenaToggle());
  $("#arena-step")?.addEventListener("click", () => {
    if (S.busy) return;
    if (S.game?.mode !== "m2m" || S.game.status !== "playing") {
      void startArena().then(() => scheduleArena(50));
      return;
    }
    S.arena.running = false;
    clearArenaTimer();
    void arenaStep();
  });
  $("#speed-segment")?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-speed]");
    if (!button) return;
    S.arena.speed = Number(button.dataset.speed);
    $$("#speed-segment button").forEach((item) => item.classList.toggle("is-active", item === button));
  });
  $("#side-segment")?.addEventListener("click", () => {});
  $("#deep-toggle")?.addEventListener("change", (event) => {
    S.deep = event.target.checked;
    renderSetupState();
  });
  $("#btn-copy-pgn")?.addEventListener("click", copyPgn);
  $("#btn-dna")?.addEventListener("click", () => loadDNA());
  $("#btn-hint-insight")?.addEventListener("click", () => void requestHint());
  $("#move-body")?.addEventListener("click", (event) => {
    const cell = event.target.closest("[data-ply]");
    if (!cell) return;
    const row = cell.closest("tr");
    const ply = cell.dataset.ply || row?.dataset.ply;
    if (ply) reviewPly(ply);
  });
}

function setTab(tab) {
  S.tab = tab;
  $$(".panel-tab").forEach((button) => button.classList.toggle("is-active", button.dataset.tab === tab));
  $$("[data-pane]").forEach((pane) => pane.classList.toggle("is-active", pane.dataset.pane === tab));
  if (tab === "insight") {
    window.requestAnimationFrame(() => renderInsight());
  }
}

function bindDock() {
  $$(".dock-btn").forEach((button) => {
    button.addEventListener("click", () => {
      const action = button.dataset.action;
      if (action === "new") void rematch();
      else if (action === "undo") void undoMove();
      else if (action === "hint") void requestHint();
      else if (action === "flip") flipBoard();
      else if (action === "resign") void resignGame();
      else if (action === "pgn") copyPgn();
    });
  });
}

function bindKeyboard() {
  document.addEventListener("keydown", (event) => {
    const tag = document.activeElement?.tagName;
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
    const dialogOpen = $$("dialog[open]").length > 0;
    if (event.key === "Escape") {
      if (dialogOpen) return;
      if (S.reviewPly != null) exitReview();
      else {
        S.selected = null;
        S.scene.clearSelection();
      }
      return;
    }
    if (dialogOpen) return;
    const key = event.key.toLowerCase();
    if (key === "n") { event.preventDefault(); void rematch(); }
    else if (key === "u") { event.preventDefault(); void undoMove(); }
    else if (key === "h") { event.preventDefault(); void requestHint(); }
    else if (key === "f") { event.preventDefault(); flipBoard(); }
  });
}

function bindDialogs() {
  $("#promo-grid")?.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-promo]");
    if (!button || !S.pendingPromotion) return;
    const { from, to } = S.pendingPromotion;
    S.pendingPromotion = null;
    $("#promotion-dialog").close();
    await playHuman(from + to + button.dataset.promo);
  });
  $("#result-rematch")?.addEventListener("click", () => void rematch());
  $("#result-review")?.addEventListener("click", () => {
    $("#result-dialog").close();
    setTab("moves");
  });
  $("#result-dialog")?.addEventListener("close", () => {});
  ["result-dialog", "promotion-dialog", "help-dialog"].forEach((id) => {
    const dialog = document.getElementById(id);
    dialog?.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
  });
  $$("[data-close]").forEach((button) => {
    button.addEventListener("click", () => document.getElementById(button.dataset.close)?.close());
  });
}

function bindChrome() {
  $("#btn-sound")?.addEventListener("click", () => {
    S.sound = !S.sound;
    localStorage.setItem("chessmind.sound", S.sound ? "on" : "off");
    updateSoundIcon();
    if (S.sound) Sound.play("select");
    toast(S.sound ? "Sound on" : "Sound off");
  });
  $("#btn-full")?.addEventListener("click", () => void toggleFullscreen());
  document.addEventListener("fullscreenchange", syncFullscreenIcon);
  document.addEventListener("webkitfullscreenchange", syncFullscreenIcon);
  $("#btn-help")?.addEventListener("click", () => $("#help-dialog").showModal());
  updateSoundIcon();

  window.addEventListener("resize", () => {
    if (S.view === "play" || S.view === "arena") S.scene.resize();
    if (S.view === "lab") window.clearTimeout(bindChrome.resizeTimer), bindChrome.resizeTimer = window.setTimeout(() => redrawLabCharts(), 180);
  });
}

/* Fullscreen: Safari may need webkit prefixes; embedded frames may reject
   the request. Check vendor-prefixed states before toggling again. */
function fsElement() {
  return document.fullscreenElement
    || document.webkitFullscreenElement
    || document.msFullscreenElement
    || null;
}

async function toggleFullscreen() {
  const el = document.documentElement;
  try {
    if (!fsElement()) {
      const request = el.requestFullscreen || el.webkitRequestFullscreen || el.msRequestFullscreen;
      if (!request) {
        toast("This browser has no fullscreen API");
        return;
      }
      await request.call(el);
    } else {
      const exit = document.exitFullscreen || document.webkitExitFullscreen || document.msExitFullscreen;
      if (!exit) {
        toast("Press Esc to leave fullscreen");
        return;
      }
      await exit.call(document);
    }
  } catch (error) {
    // Browsers usually refuse inside an iframe (preview panels), so give a usable hint
    toast("Fullscreen blocked here — open the page in its own tab");
  }
}

function syncFullscreenIcon() {
  const use = $("#btn-full use");
  const button = $("#btn-full");
  const on = Boolean(fsElement());
  if (use) use.setAttribute("href", on ? "#i-exit-full" : "#i-full");
  if (button) {
    button.title = on ? "Exit fullscreen" : "Fullscreen";
    button.setAttribute("aria-label", on ? "Exit fullscreen" : "Toggle fullscreen");
    button.classList.toggle("is-active", on);
  }
}

function updateSoundIcon() {
  const use = $("#btn-sound use");
  if (use) use.setAttribute("href", S.sound ? "#i-sound" : "#i-mute");
  const button = $("#btn-sound");
  if (button) button.classList.toggle("is-muted", !S.sound);
}

async function copyPgn() {
  const pgn = S.game?.pgn;
  if (!pgn) return;
  try {
    await navigator.clipboard.writeText(pgn);
    toast("PGN copied to clipboard");
  } catch (error) {
    const area = document.createElement("textarea");
    area.value = pgn;
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    area.remove();
    toast("PGN copied to clipboard");
  }
}

function setOnline(online) {
  const changed = online !== S.online || S.apiMode !== S.labelledMode;
  if (!changed) return;
  S.online = online;
  S.labelledMode = S.apiMode;
  const conn = $("#conn");
  if (!conn) return;
  conn.classList.toggle("is-off", !online);
  // Static hosting can only serve files, so the in-browser engine
  // (js/local_engine.js) is used instead of the Python service. Say so, otherwise
  // it looks like the real engine is playing.
  conn.querySelector("span").textContent = online
    ? (S.apiMode === "offline" ? "Built-in engine · offline" : "Engine online")
    : "Engine offline";
}

/* ========================================================================== */
/* Laboratory                                                                 */
/* ========================================================================== */
function ensureLab() {
  if (!S.lab) {
    S.lab = createLab({
      api,
      toast,
      fmtNodes,
      fmtMs,
      levelMeta: LEVEL_META,
      levelKeys: LEVEL_KEYS,
      drawBenchChart,
      drawG4Chart,
      drawLatencyChart,
      drawLossChart,
    });
  }
  S.lab.load();
  window.setTimeout(() => redrawLabCharts(), 80);
}

function redrawLabCharts() {
  S.lab?.redraw();
}
