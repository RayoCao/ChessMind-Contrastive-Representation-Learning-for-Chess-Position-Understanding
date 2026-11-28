/**
 * Thin JSON API client for the local ChessMind server.
 *
 * 双模式：
 *   · server  —— 本机跑着 `python main.py` 时，走真实引擎
 *   · offline —— 服务器不可达（静态托管 / 直接双击 html）时，自动切到
 *                纯浏览器端引擎（js/local_engine.js），功能不减
 *
 * 探测规则：启动时请求 /api/ping（1.2s 超时）；URL 加 ?engine=offline
 * 或 ?engine=server 可以强制指定。
 */
import { offlineApi } from "./local_engine.js?v=52";

async function request(path, options = {}) {
  const init = {
    method: options.method || "GET",
    headers: { "Content-Type": "application/json" },
    ...options,
  };
  let response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    throw new Error("Cannot reach the local engine. Is the server still running?");
  }
  let payload = null;
  try {
    payload = await response.json();
  } catch (error) {
    throw new Error(`Unexpected server response (${response.status})`);
  }
  if (!response.ok || payload?.ok === false) {
    throw new Error(payload?.error || `Request failed (${response.status})`);
  }
  return payload;
}

const post = (path, body) => request(path, { method: "POST", body: JSON.stringify(body || {}) });

const serverApi = {
  mode: "server",
  state: () => request("/api/state"),
  newGame: (payload) => post("/api/game/new", payload),
  move: (uci) => post("/api/game/move", { uci }),
  ai: (movetimeMs) => post("/api/game/ai", movetimeMs ? { movetime_ms: movetimeMs } : {}),
  undo: (plies) => post("/api/game/undo", { plies }),
  resign: (side) => post("/api/game/resign", { side }),
  hint: (level) => post("/api/game/hint", level ? { level } : {}),
  dna: (fen) => request(`/api/dna${fen ? `?fen=${encodeURIComponent(fen)}` : ""}`),
  lab: () => request("/api/lab/data"),
  quickmatch: (payload) => post("/api/lab/quickmatch", payload),
  job: (id) => request(`/api/lab/job?id=${encodeURIComponent(id)}`),
  ping: () => request("/api/ping"),
};

let mode = null;
let readyPromise = null;

function detect() {
  const forced = new URLSearchParams(location.search).get("engine");
  if (forced === "offline") return Promise.resolve("offline");
  if (forced === "server") return Promise.resolve("server");
  try {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 1200);
    return fetch("/api/ping", { signal: controller.signal })
      .then((response) => response.json())
      .then((payload) => (payload?.ok ? "server" : (location.hostname === "localhost" || location.hostname === "127.0.0.1" ? "server" : "offline")))
      .catch(() => (location.hostname === "localhost" || location.hostname === "127.0.0.1" ? "server" : "offline"))
      .finally(() => window.clearTimeout(timer));
  } catch (error) {
    return Promise.resolve("offline");
  }
}

function backend() {
  if (!readyPromise) {
    readyPromise = detect().then((detected) => {
      mode = detected;
      return mode === "offline" ? offlineApi : serverApi;
    });
  }
  return readyPromise;
}

function dispatch(method, ...args) {
  return backend().then((impl) => impl[method](...args));
}

export const api = {
  state: () => dispatch("state"),
  newGame: (payload) => dispatch("newGame", payload),
  move: (uci) => dispatch("move", uci),
  ai: (movetimeMs) => dispatch("ai", movetimeMs),
  undo: (plies) => dispatch("undo", plies),
  resign: (side) => dispatch("resign", side),
  hint: (level) => dispatch("hint", level),
  dna: (fen) => dispatch("dna", fen),
  lab: () => dispatch("lab"),
  quickmatch: (payload) => dispatch("quickmatch", payload),
  job: (id) => dispatch("job", id),
  ping: () => dispatch("ping"),
};

/** 当前引擎模式："server" | "offline"（在第一次调用后才有值） */
export function apiMode() {
  return backend().then(() => mode);
}
