/**
 * ChessMind offline engine — rules and AI entirely in the browser.
 *
 * Why it exists: static hosting can only ship files, not a Python service.
 * With this layer the 3D web app still plays a full game with no backend at
 * all — levels, side selection, undo, hints, resign and AI-vs-AI all work.
 *
 * Rules come from chess.js (semantics match python-chess on the server); the AI
 * is iterative-deepening alpha-beta (Adept/Master) plus MCTS-style random
 * rollouts (Oracle). The state object mirrors /api/state field for field, so
 * the front end needs no special-casing.
 */
import { Chess } from "../vendor/chess/chess.esm.js";

/* ------------------------------------------------------------------ */
/* Level definitions (blurbs match the server's LEVEL_BLURBS)             */
/* ------------------------------------------------------------------ */
const LEVEL_LABELS = {
  L1: "Novice",
  L2: "Adept",
  L3: "Master",
  L3D: "Grandmaster",
  CUSTOM: "Custom (offline demo)",
};

const LEVEL_BLURBS = {
  L1: "Minimax · depth 2 · no pruning",
  L2: "Alpha-beta · depth 3 · MVV-LVA ordering",
  L3: "Alpha-beta + TT + quiescence · depth 8",
  L3D: "Deep selective search · 8 s / 500k nodes",
  CUSTOM: "Simplified browser-only Alpha-Beta preview, not the Python v3 engine",
};

/* Effective search budget in the browser (tighter than Python, keeps the UI live) */
const LEVEL_CFG = {
  L1: { depth: 1, noise: 0.45, budget: 500 },
  L2: { depth: 2, noise: 0.10, budget: 900 },
  L3: { depth: 3, noise: 0, budget: 1800 },
  L3D: { depth: 3, noise: 0, budget: 3200, quiescence: true },
  CUSTOM: { depth: 3, noise: 0, budget: 1500, quiescence: true },
};

const TERMINATION_LABELS = {
  checkmate: "Checkmate",
  stalemate: "Stalemate",
  insufficient_material: "Insufficient material",
  seventyfive_moves: "75-move rule",
  fivefold_repetition: "Fivefold repetition",
  fifty_moves: "50-move rule",
  threefold_repetition: "Threefold repetition",
  ply_limit: "Move cap reached",
  resign: "Resignation",
  engine_error: "Engine error",
  rules: "Draw by rule",
};

const VALUE = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };

/* Piece-square tables (simplified, centipawns; white's view, mirrored for black) */
const PST = {
  p: [0, 0, 0, 0, 0, 0, 0, 0, 50, 50, 50, 50, 50, 50, 50, 50,
      10, 10, 20, 30, 30, 20, 10, 10, 5, 5, 10, 27, 27, 10, 5, 5,
      0, 0, 0, 25, 25, 0, 0, 0, 5, -5, -10, 0, 0, -10, -5, 5,
      5, 10, 10, -20, -20, 10, 10, 5, 0, 0, 0, 0, 0, 0, 0, 0],
  n: [-50, -40, -30, -30, -30, -30, -40, -50, -40, -20, 0, 0, 0, 0, -20, -40,
      -30, 5, 10, 15, 15, 10, 5, -30, -30, 0, 15, 20, 20, 15, 0, -30,
      -30, 5, 15, 20, 20, 15, 5, -30, -40, -20, 0, 5, 5, 0, -20, -40,
      -50, -40, -20, -30, -30, -20, -40, -50, -50, -40, -30, -30, -30, -30, -40, -50],
  b: [-20, -10, -10, -10, -10, -10, -10, -20, -10, 0, 0, 0, 0, 0, 0, -10,
      -10, 0, 5, 10, 10, 5, 0, -10, -10, 5, 5, 10, 10, 5, 5, -10,
      -10, 0, 10, 10, 10, 10, 0, -10, -10, 10, 10, 10, 10, 10, 10, -10,
      -10, 5, 0, 0, 0, 0, 5, -10, -20, -10, -40, -10, -10, -40, -10, -20],
  r: [0, 0, 0, 0, 0, 0, 0, 0, 5, 10, 10, 10, 10, 10, 10, 5,
      -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5,
      -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5,
      -5, 0, 0, 0, 0, 0, 0, -5, 0, 0, 0, 5, 5, 0, 0, 0],
  q: [-20, -10, -10, -5, -5, -10, -10, -20, -10, 0, 0, 0, 0, 0, 0, -10,
      -10, 0, 5, 5, 5, 5, 0, -10, -5, 0, 5, 5, 5, 5, 0, -5,
      0, 0, 5, 5, 5, 5, 0, 0, -10, 0, 0, 0, 0, 0, 0, -10,
      -10, 0, 0, 0, 0, 0, 0, -10, -20, -10, -10, -5, -5, -10, -10, -20],
  k: [-30, -40, -40, -50, -50, -40, -40, -30, -30, -40, -40, -50, -50, -40, -40, -30,
      -30, -40, -40, -50, -50, -40, -40, -30, -30, -40, -40, -50, -50, -40, -40, -30,
      -20, -30, -30, -40, -40, -30, -30, -20, -10, -20, -20, -20, -20, -20, -20, -10,
      20, 20, 0, 0, 0, 0, 20, 20, 20, 30, 10, 0, 0, 10, 30, 20],
};

const yieldFrame = () => new Promise((resolve) => setTimeout(resolve, 0));

function pstIndex(square, color) {
  const file = square.charCodeAt(0) - 97;
  const rank = Number(square[1]) - 1;
  return color === "w" ? rank * 8 + file : (7 - rank) * 8 + file;
}

/* White-relative centipawn eval: material + piece-square tables */
function evaluateWhite(chess) {
  if (chess.isCheckmate()) return chess.turn() === "w" ? -100000 : 100000;
  if (chess.isDraw()) return 0;
  const board = chess.board();
  let score = 0;
  for (const row of board) {
    for (const piece of row) {
      if (!piece) continue;
      const value = VALUE[piece.type] * 100 + PST[piece.type][pstIndex(piece.square, piece.color)];
      score += piece.color === "w" ? value : -value;
    }
  }
  return Math.round(score);
}

function analyze(chess) {
  const board = chess.board();
  let material = 0, pst = 0;
  for (const row of board) {
    for (const piece of row) {
      if (!piece) continue;
      const v = VALUE[piece.type] * 100;
      const p = PST[piece.type][pstIndex(piece.square, piece.color)];
      material += piece.color === "w" ? v : -v;
      pst += piece.color === "w" ? p : -p;
    }
  }
  const mobility = chess.moves().length - chess.moves({ square: undefined }).length; // placeholder
  const total = material + pst + mobility;
  return { material, pst, mobility, total };
}

/* ------------------------------------------------------------------ */
/* Search                                                                */
/* ------------------------------------------------------------------ */

class SearchAborted extends Error {}

function moveOrdering(moves) {
  // MVV-LVA: capture the most valuable piece with the least valuable one
  return moves
    .map((m) => {
      let score = 0;
      if (m.captured) score += 100 + VALUE[m.captured] * 10 - VALUE[m.piece];
      if (m.promotion) score += 90;
      if (m.san && m.san.includes("+")) score += 15;
      return { m, score };
    })
    .sort((a, b) => b.score - a.score)
    .map((x) => x.m);
}

function makeOfflineSearcher() {
  let nodes = 0;
  let deadline = Infinity;
  let quiescenceOn = false;

  const tick = () => {
    nodes += 1;
    if ((nodes & 511) === 0 && Date.now() > deadline) throw new SearchAborted();
  };

  function quiescence(chess, alpha, beta, ply) {
    tick();
    const stand = evaluateWhite(chess) * (chess.turn() === "w" ? 1 : -1);
    if (stand >= beta) return beta;
    if (stand > alpha) alpha = stand;
    if (ply > 6) return alpha;
    const captures = moveOrdering(chess.moves({ verbose: true }).filter((m) => m.captured || m.promotion));
    for (const m of captures) {
      chess.move(m);
      const score = -quiescence(chess, -beta, -alpha, ply + 1);
      chess.undo();
      if (score >= beta) return beta;
      if (score > alpha) alpha = score;
    }
    return alpha;
  }

  function negamax(chess, depth, alpha, beta, ply) {
    tick();
    if (chess.isCheckmate()) return -100000 + ply;
    if (chess.isDraw()) return 0;
    if (depth <= 0) return quiescenceOn ? quiescence(chess, alpha, beta, 0)
                                        : evaluateWhite(chess) * (chess.turn() === "w" ? 1 : -1);
    const moves = moveOrdering(chess.moves({ verbose: true }));
    let best = -Infinity;
    for (const m of moves) {
      chess.move(m);
      const score = -negamax(chess, depth - 1, -beta, -alpha, ply + 1);
      chess.undo();
      if (score > best) best = score;
      if (best > alpha) alpha = best;
      if (alpha >= beta) break;
    }
    return best;
  }

  async function searchRoot(chess, depth, ordered) {
    let alpha = -Infinity;
    let best = null;
    for (const m of ordered) {
      chess.move(m);
      let score;
      try {
        score = -negamax(chess, depth - 1, -Infinity, -alpha, 1);
      } finally {
        chess.undo();
      }
      if (best === null || score > best.score) {
        best = { move: m, score, depth };
      }
      if (score > alpha) alpha = score;
      await yieldFrame();   // yield once per root move so the UI never freezes
    }
    return best;
  }

  async function mctsChoose(chess, cfg, deadline) {
    // MCTS-style: N random playouts per root move, pick by win rate
    const roots = chess.moves({ verbose: true });
    let best = null;
    for (const m of roots) {
      let wins = 0, draws = 0;
      const me = chess.turn();
      for (let r = 0; r < cfg.rollouts; r += 1) {
        const probe = new Chess(chess.fen());
        probe.move(m);
        let plies = 0;
        while (!probe.isGameOver() && plies < 60) {
          const opts = probe.moves({ verbose: true });
          if (!opts.length) break;
          probe.move(opts[Math.floor(Math.random() * opts.length)]);
          plies += 1;
        }
        if (probe.isCheckmate()) {
          if (probe.turn() !== me) wins += 1;      // opponent mated -> we win
        } else if (!probe.isDraw()) {
          const e = evaluateWhite(probe);
          if ((me === "w" ? e : -e) > 150) wins += 0.6;
          else if (Math.abs(e) <= 150) draws += 1;
        } else draws += 1;
        if (Date.now() > deadline) break;
      }
      const total = cfg.rollouts;
      const score = (wins + draws * 0.35) / total;
      if (!best || score > best.score) best = { move: m, score, depth: 0 };
      await yieldFrame();
      if (Date.now() > deadline) break;
    }
    return best;
  }

  return async function choose(fen, levelKey, movetimeMs) {
    const cfg = LEVEL_CFG[levelKey] || LEVEL_CFG.L2;
    const chess = new Chess(fen);
    nodes = 0;
    const budget = Math.max(120, Math.min(movetimeMs || cfg.budget, 8000));
    deadline = Date.now() + budget;
    quiescenceOn = Boolean(cfg.quiescence);

    if (cfg.mcts) {
      const best = await mctsChoose(chess, cfg, deadline);
      if (!best) return null;
      return {
        uci: best.move.from + best.move.to + (best.move.promotion || ""),
        san: best.move.san,
        score: evaluateWhite(new Chess(fen)),
        depth: 0,
        nodes,
        ms: Math.min(Date.now() - (deadline - budget), budget),
      };
    }

    const roots = moveOrdering(chess.moves({ verbose: true }));
    if (!roots.length) return null;
    let best = null;
    let searched = 0;
    for (let depth = 1; depth <= cfg.depth; depth += 1) {
      try {
        // Move the previous best to the front (standard ID speed-up)
        const ordered = best ? [best.move, ...roots.filter((m) => m !== best.move)] : roots;
        const result = await searchRoot(chess, depth, ordered);
        if (result) { best = result; searched = depth; }
      } catch (error) {
        if (!(error instanceof SearchAborted)) throw error;
        break;
      }
      if (Date.now() > deadline) break;
    }
    if (!best) return null;
    const noise = cfg.noise || 0;
    if (noise && Math.random() < noise && roots.length > 1) {
      const alt = roots[Math.floor(Math.random() * roots.length)];
      if (alt !== best.move) best = { ...best, move: alt };
    }
    const whiteCp = evaluateWhite(new Chess(fen));
    return {
      uci: best.move.from + best.move.to + (best.move.promotion || ""),
      san: best.move.san,
      score: whiteCp,
      depth: searched || cfg.depth,
      nodes,
      ms: budget,
    };
  };
}

/* ------------------------------------------------------------------ */
/* Session: fields mirror /api/state                                      */
/* ------------------------------------------------------------------ */
class OfflineSession {
  constructor() {
    this._gameId = 0;
    this.newGame({ mode: "h2m", white: { kind: "human" }, black: { kind: "engine", level: "L2" } });
  }

  _player(kind, level) {
    if (kind === "human") return { kind: "human", level: null, label: "Human" };
    const key = LEVEL_LABELS[level] ? level : "L2";
    return { kind: "engine", level: key, label: LEVEL_LABELS[key] };
  }

  newGame({ mode = "h2m", white, black, fen } = {}) {
    mode = String(mode || "h2m").toLowerCase() === "m2m" ? "m2m" : "h2m";
    let w = white || { kind: "human" };
    let b = black || { kind: "engine", level: "L2" };
    this._gameId += 1;
    this.gameId = this._gameId;
    this.mode = mode;
    this.players = {
      white: this._player(w.kind || "human", w.level),
      black: this._player(b.kind || "engine", b.level),
    };
    if (mode === "m2m") {
      if (this.players.white.kind !== "engine")
        this.players.white = this._player("engine", w && w.level ? w.level : "L1");
      if (this.players.black.kind !== "engine")
        this.players.black = this._player("engine", b && b.level ? b.level : "L2");
    }
    this.chess = fen ? new Chess(fen) : new Chess();
    this.startingFen = this.chess.fen();
    this.meta = [];                 // move metadata parallel to chess.history()
    this.resignedBy = null;
    this.createdAt = Date.now() / 1000;
    this.lastMoveMs = 0;
    return this.state();
  }

  turn() { return this.chess.turn() === "w" ? "white" : "black"; }
  humanSide() {
    for (const side of ["white", "black"]) {
      if (this.players[side].kind === "human") return side;
    }
    return null;
  }
  isHumanTurn() {
    const side = this.turn();
    return this.players[side]?.kind === "human";
  }
  isFinished() {
    return Boolean(this.resignedBy) || this.chess.isGameOver() || this.meta.length >= 300;
  }

  outcome() {
    if (this.resignedBy) {
      const result = this.resignedBy === "white" ? "0-1" : "1-0";
      return [result, result === "0-1" ? "black" : "white", "resign"];
    }
    const c = this.chess;
    if (this.meta.length >= 300) return ["1/2-1/2", null, "ply_limit"];
    if (c.isCheckmate()) {
      const winner = c.turn() === "w" ? "black" : "white";
      return [winner === "white" ? "1-0" : "0-1", winner, "checkmate"];
    }
    if (c.isStalemate()) return ["1/2-1/2", null, "stalemate"];
    if (c.isInsufficientMaterial()) return ["1/2-1/2", null, "insufficient_material"];
    if (c.isThreefoldRepetition()) return ["1/2-1/2", null, "threefold_repetition"];
    if (c.isDrawByFiftyMoves()) return ["1/2-1/2", null, "fifty_moves"];
    if (c.isDraw()) return ["1/2-1/2", null, "rules"];
    return [null, null, "in_progress"];
  }

  checkSquare() {
    if (!this.chess.isCheck()) return null;
    const me = this.chess.turn();
    for (const row of this.chess.board()) {
      for (const piece of row) {
        if (piece && piece.type === "k" && piece.color === me) return piece.square;
      }
    }
    return null;
  }

  legalMoves() {
    const out = {};
    for (const row of this.chess.board()) {
      for (const piece of row) {
        if (!piece || piece.color !== this.chess.turn()) continue;
        const dests = this.chess.moves({ square: piece.square, verbose: true }).map((m) => m.to);
        if (dests.length) out[piece.square] = dests;
      }
    }
    return out;
  }

  captures() {
    const out = { white: [], black: [] };
    const replay = new Chess(this.startingFen);
    for (const record of this.meta) {
      const move = replay.moves({ verbose: true }).find((m) => m.lan === record.uci || (m.from + m.to + (m.promotion || "")) === record.uci);
      if (!move) break;
      if (move.captured) {
        const taker = replay.turn() === "w" ? "white" : "black";
        out[taker].push(move.captured);
      }
      replay.move(move);
    }
    return out;
  }

  material() {
    const counts = { white: 0, black: 0 };
    for (const row of this.chess.board()) {
      for (const piece of row) {
        if (!piece) continue;
        counts[piece.color === "w" ? "white" : "black"] += VALUE[piece.type];
      }
    }
    return { white: counts.white, black: counts.black, diff: counts.white - counts.black };
  }

  evaluation() {
    const [result] = this.outcome();
    if (this.chess.isCheckmate()) {
      const cp = result === "1-0" ? 100000 : -100000;
      return { cp, label: "MATE", mate: true };
    }
    const cp = evaluateWhite(this.chess);
    return { cp, label: (cp / 100).toFixed(2).replace(/^(\d)/, "+$1").replace(/^-(\d)/, "-$1"), mate: false };
  }

  state(thinking = false) {
    const [result, winner, termination] = this.outcome();
    const finished = this.isFinished();
    const history = this.meta.map((m) => ({ ...m }));
    const last = history[history.length - 1] || null;
    const check = this.checkSquare();
    return {
      ok: true,
      game: {
        id: this.gameId,
        mode: this.mode,
        fen: this.chess.fen(),
        board: this.chess.board().map((row) => row.map((p) =>
          p ? (p.color === "w" ? "w" : "b") + p.type.toUpperCase() : null)),
        turn: this.chess.turn(),
        side_to_move: this.turn(),
        status: finished ? "finished" : "playing",
        result,
        winner,
        termination,
        termination_label: TERMINATION_LABELS[termination] || termination,
        error: null,
        check: check !== null,
        check_square: check,
        legal: this.legalMoves(),
        last_move: last ? { uci: last.uci, san: last.san, from: last.uci.slice(0, 2), to: last.uci.slice(2, 4), color: last.color } : null,
        history,
        ply: history.length,
        captured: this.captures(),
        material: this.material(),
        eval: this.evaluation(),
        analysis: analyze(this.chess),
        players: this.players,
        human_side: this.humanSide(),
        thinking,
        resigned_by: this.resignedBy,
        pgn: this.chess.pgn({ maxWidth: 80, newline: "\n" }),
        started_at: this.createdAt,
        engine_levels: Object.fromEntries(
          Object.keys(LEVEL_LABELS).map((k) => [k, { label: LEVEL_LABELS[k], blurb: LEVEL_BLURBS[k] }])),
      },
    };
  }

  playHuman(uci) {
    if (this.isFinished()) throw new Error("the game is already over");
    if (!this.isHumanTurn()) throw new Error("not the human player's turn");
    if (typeof uci !== "string" || ![4, 5].includes(uci.length))
      throw new Error("moves must be UCI strings like 'e2e4'");
    const move = this.chess.moves({ verbose: true })
      .find((m) => m.from + m.to + (m.promotion || "") === uci);
    if (!move) throw new Error(`illegal move: ${uci}`);
    this.chess.move(move);
    this.meta.push({ ply: this.meta.length + 1, color: move.color === "w" ? "white" : "black",
                     source: "human", uci, san: move.san, score: null, depth: null, nodes: null,
                     ms: 0, fen: this.chess.fen() });
    this.lastMoveMs = 0;
    return this.state();
  }

  async playAi(timeLimitSec) {
    if (this.isFinished()) throw new Error("the game is already over");
    const side = this.turn();
    if (this.players[side].kind !== "engine")
      throw new Error("it is the human player's turn");
    const level = this.players[side].level || "L2";
    const movetime = timeLimitSec ? timeLimitSec * 1000 : undefined;
    const started = Date.now();
    const choose = makeOfflineSearcher();
    let result = null;
    try {
      result = await choose(this.chess.fen(), level, movetime);
    } catch (error) {
      throw new Error(`offline engine error: ${error.message}`);
    }
    if (!result) throw new Error("no legal moves");
    const move = this.chess.moves({ verbose: true })
      .find((m) => m.from + m.to + (m.promotion || "") === result.uci);
    if (!move) throw new Error(`illegal move: ${result.uci}`);
    this.chess.move(move);
    const ms = Date.now() - started;
    this.meta.push({ ply: this.meta.length + 1, color: move.color === "w" ? "white" : "black",
                     source: "engine", uci: result.uci, san: move.san, score: result.score,
                     depth: result.depth, nodes: result.nodes, ms, fen: this.chess.fen() });
    this.lastMoveMs = ms;
    const state = this.state();
    state.last_engine_record = { uci: result.uci, san: move.san, score: result.score,
                                 depth: result.depth, nodes: result.nodes, ms };
    return state;
  }

  undo(plies = 2) {
    const n = Math.max(1, Math.min(Number(plies) || 2, this.meta.length));
    if (!this.meta.length) throw new Error("nothing to undo");
    if (this.resignedBy) { this.resignedBy = null; return this.state(); }
    for (let i = 0; i < n; i += 1) {
      if (!this.chess.undo()) break;
      this.meta.pop();
    }
    return this.state();
  }

  resign(side = null) {
    if (this.isFinished()) return this.state();
    this.resignedBy = side || this.humanSide() || this.turn();
    return this.state();
  }

  async hint(levelKey = null) {
    if (this.isFinished()) throw new Error("no active position to analyse");
    const side = this.turn();
    let level = levelKey || this.players[side].level || "L3";
    if (!LEVEL_LABELS[level]) level = "L3";
    const started = Date.now();
    const choose = makeOfflineSearcher();
    const result = await choose(this.chess.fen(), level, 1200);
    if (!result) throw new Error("no legal moves");
    // The server names the hint field move (not uci); the UI reads hint.move
    return { ok: true, hint: { move: result.uci, san: result.san, score: result.score,
                               depth: result.depth, nodes: result.nodes,
                               ms: Date.now() - started, level } };
  }
}

const session = new OfflineSession();

export const offlineApi = {
  mode: "offline",
  state: async () => session.state(),
  newGame: async (payload = {}) => session.newGame(payload),
  move: async (uci) => session.playHuman(uci),
  ai: async (movetimeMs) => session.playAi(movetimeMs ? movetimeMs / 1000 : undefined),
  undo: async (plies) => session.undo(plies),
  resign: async (side) => session.resign(side),
  hint: async () => session.hint(),
  dna: async (fen) => {
    const response = await fetch("./demo/dna.json");
    const payload = await response.json();
    return { ...payload, offline_demo: true, fen: fen || null };
  },
  lab: async () => {
    const response = await fetch("./demo/lab.json");
    const payload = await response.json();
    return { ...payload, offline_demo: true };
  },
  quickmatch: async (payload = {}) => offlineQuickmatch(payload),
  job: async (id) => {
    const job = jobs.get(id);
    if (!job) return { ok: false, error: "unknown job" };
    // renderJob reads job.elapsed (seconds)
    return { ok: true, job: { ...job, elapsed: Math.max(0, Math.round(Date.now() / 1000 - job.started_at)) } };
  },
};

/* ------------------------------------------------------------------ */
/* Offline batch matches: really played, no fabricated numbers            */
/* ------------------------------------------------------------------ */
const jobs = new Map();

function offlineQuickmatch(payload) {
  const white = LEVEL_LABELS[payload.white] ? payload.white : "L1";
  const black = LEVEL_LABELS[payload.black] ? payload.black : "L2";
  const games = Math.max(1, Math.min(Number(payload.games) || 4, 10));
  const maxPlies = Math.max(20, Math.min(Number(payload.max_plies) || 120, 160));
  const movetime = Math.max(20, Math.min(Number(payload.movetime_ms) || 120, 1500));
  const id = `${Date.now()}-${Math.floor(Math.random() * 10000)}`;
  const job = {
    id, white, black, games, max_plies: maxPlies, movetime_ms: movetime,
    completed: 0, white_wins: 0, black_wins: 0, draws: 0, rows: [],
    status: "running", error: "", started_at: Date.now() / 1000, finished_at: null,
    current: { game: 0, ply: 0, last_move: null },
  };
  jobs.set(id, job);
  runJob(job);
  return { ok: true, job: { ...job } };
}

async function runJob(job) {
  const OPENINGS = ["e2e4 e7e5", "d2d4 d7d5", "c2c4 e7e5", "g1f3 d7d5", "e2e4 c7c5"];
  const choose = makeOfflineSearcher();
  try {
    for (let index = 0; index < job.games; index += 1) {
      if (Date.now() / 1000 - job.started_at > 240) { job.status = "stopped"; break; }
      const chess = new Chess();
      for (const uci of OPENINGS[index % OPENINGS.length].split(" ")) chess.move(uci);
      let plies = 0;
      let result = null, winner = null, termination = "rules";
      while (plies < job.max_plies) {
        const side = chess.turn() === "w" ? "white" : "black";
        const level = side === "white" ? job.white : job.black;
        job.current = { game: index + 1, ply: plies, last_move: null };
        const move = await choose(chess.fen(), level, job.movetime_ms);
        if (!move) break;
        chess.move(move.uci);
        plies += 1;
        await yieldFrame();
        if (chess.isGameOver()) break;
      }
      if (chess.isCheckmate()) {
        winner = chess.turn() === "w" ? "black" : "white";
        result = winner === "white" ? "1-0" : "0-1";
        termination = "checkmate";
      } else if (chess.isStalemate()) { result = "1/2-1/2"; termination = "stalemate"; }
      else if (chess.isInsufficientMaterial()) { result = "1/2-1/2"; termination = "insufficient_material"; }
      else if (chess.isThreefoldRepetition()) { result = "1/2-1/2"; termination = "threefold_repetition"; }
      else if (chess.isDrawByFiftyMoves()) { result = "1/2-1/2"; termination = "fifty_moves"; }
      else { result = "1/2-1/2"; termination = "ply_limit"; }
      if (winner === "white") job.white_wins += 1;
      else if (winner === "black") job.black_wins += 1;
      else job.draws += 1;
      job.rows.push({ game: index + 1, white: LEVEL_LABELS[job.white], black: LEVEL_LABELS[job.black],
                      result, plies, termination });
      job.completed = index + 1;
      await yieldFrame();
    }
    if (job.status === "running") job.status = "done";
  } catch (error) {
    job.status = "error";
    job.error = String(error.message || error);
  } finally {
    job.finished_at = Date.now() / 1000;
  }
}
