"""ChessMind local web application server.

A dependency-free HTTP server (Python standard library only) that serves the
3D front-end in ``web/`` and exposes the chess engine through a small JSON API.

Run it with::

    python main.py                 # opens http://127.0.0.1:8787 automatically
    python web_app.py --port 9000 --no-browser

The server binds to localhost only. It is a demo / coursework application, not
a public service: one interactive game is shared by all tabs.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import chess

from src.engine import LEVEL_LABELS, build_engine, normalize_level
from src.game import GameController
from src.web_session import LEVEL_BLURBS, WebSession, get_engine

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "web")
MODELS_DIR = os.path.join(BASE_DIR, "models")
RESULTS_DIR = os.path.join(BASE_DIR, "experiments", "results")
MAX_BODY_BYTES = 256 * 1024

START_TIME = time.time()
SESSION = WebSession()
SESSION_LOCK = threading.RLock()

OPENING_FENS = []
for _line in (("e2e4", "e7e5"), ("d2d4", "d7d5"), ("c2c4", "e7e5"),
              ("g1f3", "d7d5"), ("e2e4", "c7c5")):
    _board = chess.Board()
    for _move in _line:
        _board.push_uci(_move)
    OPENING_FENS.append(_board.fen())


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


# --------------------------------------------------------------------------- #
# Live match jobs (Lab page) — background AI-vs-AI batches
# --------------------------------------------------------------------------- #
class MatchJob:
    def __init__(self, white: str, black: str, games: int, max_plies: int,
                 movetime_ms: int) -> None:
        self.id = "%d-%d" % (int(time.time() * 1000), threading.get_ident() % 10000)
        self.white = normalize_level(white)
        self.black = normalize_level(black)
        self.games = max(1, min(int(games), 10))
        self.max_plies = max(20, min(int(max_plies), 160))
        self.movetime_ms = max(20, min(int(movetime_ms), 1500))
        self.completed = 0
        self.white_wins = 0
        self.black_wins = 0
        self.draws = 0
        self.rows: list[dict] = []
        self.status = "running"
        self.error = ""
        self.started_at = time.time()
        self.finished_at: float | None = None
        self.current = {"game": 0, "ply": 0, "last_move": None}
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> "MatchJob":
        self._thread.start()
        return self

    def _run(self) -> None:
        try:
            white_engine = build_engine(self.white)
            black_engine = build_engine(self.black)
            for index in range(self.games):
                if time.time() - self.started_at > 240:
                    self.status = "stopped"
                    break
                with self._lock:
                    self.current = {"game": index + 1, "ply": 0, "last_move": None}
                game = GameController(
                    white_engine, black_engine,
                    fen=OPENING_FENS[index % len(OPENING_FENS)],
                    max_plies=self.max_plies,
                )

                def on_move(record, _index=index):
                    with self._lock:
                        self.current = {"game": _index + 1,
                                        "ply": record["ply"],
                                        "last_move": record["san"]}

                summary = game.run_ai_vs_ai(
                    time_limit=self.movetime_ms / 1000.0, on_move=on_move)
                result = summary["result"]
                with self._lock:
                    self.completed += 1
                    if result == "1-0":
                        self.white_wins += 1
                    elif result == "0-1":
                        self.black_wins += 1
                    else:
                        self.draws += 1
                    self.rows.append({
                        "game": index + 1,
                        "result": result,
                        "plies": summary["plies"],
                        "termination": summary.get("termination", "rules"),
                        "white_nodes": summary["white_nodes"],
                        "black_nodes": summary["black_nodes"],
                        "white_ms": summary["white_ms"],
                        "black_ms": summary["black_ms"],
                        "error": summary.get("error", ""),
                    })
            else:
                self.status = "done"
        except Exception as exc:  # pragma: no cover - surfaced to the UI
            self.status = "error"
            self.error = "%s: %s" % (type(exc).__name__, exc)
        finally:
            self.finished_at = time.time()

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "id": self.id,
                "white": self.white,
                "black": self.black,
                "games": self.games,
                "max_plies": self.max_plies,
                "movetime_ms": self.movetime_ms,
                "completed": self.completed,
                "white_wins": self.white_wins,
                "black_wins": self.black_wins,
                "draws": self.draws,
                "rows": list(self.rows),
                "status": self.status,
                "error": self.error,
                "current": dict(self.current),
                "elapsed": round((self.finished_at or time.time()) - self.started_at, 1),
            }


JOBS: dict[str, MatchJob] = {}
JOBS_LOCK = threading.Lock()


def _prune_jobs() -> None:
    with JOBS_LOCK:
        if len(JOBS) <= 24:
            return
        stale = sorted(JOBS.values(), key=lambda job: job.started_at)[:len(JOBS) - 24]
        for job in stale:
            if job.status != "running":
                JOBS.pop(job.id, None)


# --------------------------------------------------------------------------- #
# Lab data
# --------------------------------------------------------------------------- #
def _read_csv(name: str) -> list[dict]:
    path = os.path.join(RESULTS_DIR, name)
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _num(value, default=0.0):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def _benchmark() -> dict:
    rows = [row for row in _read_csv("level_benchmark.csv")
            if (row.get("level") or "").strip() != "MCTS"]
    grouped: dict[str, dict] = {}
    for row in rows:
        level = (row.get("level") or "?").strip()
        entry = grouped.setdefault(level, {"level": level, "samples": 0,
                                           "nodes": 0.0, "ms": 0.0, "max_ms": 0.0,
                                           "depth": 0.0})
        entry["samples"] += 1
        entry["nodes"] += _num(row.get("nodes"))
        entry["ms"] += _num(row.get("ms_avg"))
        entry["max_ms"] = max(entry["max_ms"], _num(row.get("ms_max")))
        entry["depth"] += _num(row.get("depth"))
    table = []
    for entry in grouped.values():
        if entry["level"] == "MCTS":
            continue  # legacy G3 benchmark is not the current CUSTOM engine
        count = max(1, entry["samples"])
        table.append({
            "level": entry["level"],
            "samples": entry["samples"],
            "avg_nodes": round(entry["nodes"] / count),
            "avg_ms": round(entry["ms"] / count),
            "max_ms": round(entry["max_ms"]),
            "avg_depth": round(entry["depth"] / count, 1),
        })
    order = {"L1": 0, "L2": 1, "L3": 2, "CUSTOM": 3, "MCTS": 4}
    table.sort(key=lambda item: order.get(item["level"], 9))
    return {"rows": rows, "summary": table}


G4_POSITION_LABELS = {
    "开局": "Opening",
    "意大利": "Italian",
    "Kiwipete": "Kiwipete",
    "封闭兵型": "Closed pawns",
}


def _g4() -> list[dict]:
    rows = []
    for row in _read_csv("g4_ablation.csv"):
        raw_position = row.get("position", "")
        rows.append({
            "position": G4_POSITION_LABELS.get(raw_position, raw_position),
            "raw_position": raw_position,
            "depth": int(_num(row.get("depth"))),
            "no_pruning": int(_num(row.get("nodes_no_pruning"))),
            "pruning": int(_num(row.get("nodes_pruning"))),
            "saved_pct": _num(row.get("saved_pct")),
            "ms_no_pruning": int(_num(row.get("ms_no_pruning"))),
            "ms_pruning": int(_num(row.get("ms_pruning"))),
            "same_answer": row.get("same_answer", ""),
        })
    return rows


def _latency() -> list[dict]:
    rows = []
    for row in _read_csv("gui_latency.csv"):
        rows.append({
            "level": row.get("level", ""),
            "first_ms": int(_num(row.get("first_move_ms"))),
            "median_ms": int(_num(row.get("median_ms"))),
            "p95_ms": int(_num(row.get("p95_ms"))),
            "max_ms": int(_num(row.get("max_ms"))),
        })
    return rows


def _contrastive_report() -> dict | None:
    path = os.path.join(MODELS_DIR, "contrastive_report.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            report = json.load(handle)
        # PCA payload is large; the browser only needs the points + clusters.
        return report
    except Exception:
        return None


def _lab_payload() -> dict:
    config_path = os.path.join(BASE_DIR, "config.yaml")
    from src.config_loader import load_config
    cfg = load_config(config_path) if os.path.exists(config_path) else {}
    levels = []
    for key in ("L1", "L2", "L3"):
        section = (cfg.get("levels") or {}).get(key, {})
        levels.append({
            "key": key,
            "label": LEVEL_LABELS[key],
            "blurb": LEVEL_BLURBS[key],
            "depth": section.get("depth"),
            "pruning": bool(section.get("use_pruning")),
            "ordering": bool(section.get("use_ordering")),
            "tt": bool(section.get("use_cache")),
            "quiescence": bool(section.get("use_quiescence")),
            "node_limit": section.get("node_limit"),
            "time_limit_ms": section.get("time_limit_ms"),
        })
    custom_cfg = cfg.get("custom_v3") or {}
    levels.append({"key": "CUSTOM", "label": LEVEL_LABELS["CUSTOM"],
                   "blurb": LEVEL_BLURBS["CUSTOM"],
                   "depth": custom_cfg.get("max_root_depth"),
                   "root_depth": custom_cfg.get("root_depth"),
                   "selection": custom_cfg.get("selection"),
                   "use_mcts": custom_cfg.get("use_mcts", False),
                   "time_limit_ms": (cfg.get("mcts") or {}).get("time_limit_ms")})
    return {
        "ok": True,
        "benchmark": _benchmark(),
        "g4": _g4(),
        "latency": _latency(),
        "levels": levels,
        "contrastive": _contrastive_report(),
        "system": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "chess": getattr(chess, "__version__", "?"),
            "uptime": round(time.time() - START_TIME, 1),
        },
    }


# --------------------------------------------------------------------------- #
# Position DNA (contrastive module is optional)
# --------------------------------------------------------------------------- #
def _dna(fen: str | None) -> dict:
    try:
        from src import contrastive
    except Exception as exc:  # numpy missing or module absent
        return {"ok": False, "available": False,
                "error": "contrastive module unavailable: %s" % exc}
    try:
        board = chess.Board(fen) if fen else SESSION.controller.board.get_chess_board()
        if not board.is_valid():
            raise ValueError("invalid FEN")
        data = contrastive.describe(board)
        data.update({"ok": True, "available": True, "fen": board.fen()})
        return data
    except Exception as exc:
        return {"ok": False, "available": True, "error": "%s" % exc}


# --------------------------------------------------------------------------- #
# HTTP handler
# --------------------------------------------------------------------------- #
class Handler(BaseHTTPRequestHandler):
    server_version = "ChessMind/1.0"
    protocol_version = "HTTP/1.1"

    # -- plumbing -------------------------------------------------------- #
    def log_message(self, fmt, *args):  # noqa: A003 - silence per-request noise
        if os.environ.get("CHESSMIND_DEBUG"):
            sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    def _send(self, status: int, body: bytes, content_type: str,
              extra_headers: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json({"ok": False, "error": message}, status)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise ApiError(413, "request body too large")
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "invalid JSON body")
        if not isinstance(payload, dict):
            raise ApiError(400, "JSON body must be an object")
        return payload

    # -- routing --------------------------------------------------------- #
    def do_GET(self):  # noqa: N802 - stdlib naming
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        try:
            if path == "/api/state":
                with SESSION_LOCK:
                    return self._json(SESSION.state())
            if path == "/api/lab/data":
                return self._json(_lab_payload())
            if path == "/api/lab/job":
                job_id = (query.get("id") or [""])[0]
                with JOBS_LOCK:
                    job = JOBS.get(job_id)
                if job is None:
                    return self._error(404, "unknown job")
                return self._json({"ok": True, "job": job.snapshot()})
            if path == "/api/dna":
                fen = (query.get("fen") or [None])[0]
                with SESSION_LOCK:
                    return self._json(_dna(fen))
            if path == "/api/ping":
                return self._json({"ok": True, "app": "ChessMind",
                                   "version": "1.0", "time": time.time()})
            if path.startswith("/api/"):
                return self._error(404, "unknown API endpoint")
            return self._static(path)
        except ApiError as exc:
            return self._error(exc.status, exc.message)
        except Exception as exc:  # pragma: no cover - defensive
            traceback.print_exc()
            return self._error(500, "%s: %s" % (type(exc).__name__, exc))

    def do_HEAD(self):  # noqa: N802
        return self.do_GET()

    def do_POST(self):  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            payload = self._read_json()
            if path == "/api/game/new":
                return self._new_game(payload)
            if path == "/api/game/move":
                uci = str(payload.get("uci") or "").strip()
                with SESSION_LOCK:
                    state = SESSION.play_human(uci)
                return self._json(state)
            if path == "/api/game/ai":
                movetime = payload.get("movetime_ms")
                if movetime is not None:
                    try:
                        movetime = max(20, min(int(movetime), 5000))
                    except (TypeError, ValueError):
                        raise ApiError(400, "movetime_ms must be an integer")
                    movetime = movetime / 1000.0
                with SESSION_LOCK:
                    state = SESSION.play_ai(time_limit=movetime)
                return self._json(state)
            if path == "/api/game/undo":
                plies = int(payload.get("plies") or 2)
                with SESSION_LOCK:
                    state = SESSION.undo(plies)
                return self._json(state)
            if path == "/api/game/resign":
                with SESSION_LOCK:
                    state = SESSION.resign(payload.get("side"))
                return self._json(state)
            if path == "/api/game/hint":
                return self._hint(payload)
            if path == "/api/lab/quickmatch":
                return self._quickmatch(payload)
            return self._error(404, "unknown API endpoint")
        except ApiError as exc:
            return self._error(exc.status, exc.message)
        except ValueError as exc:
            return self._error(409, str(exc))
        except Exception as exc:  # pragma: no cover - defensive
            traceback.print_exc()
            return self._error(500, "%s: %s" % (type(exc).__name__, exc))

    # -- endpoints ------------------------------------------------------- #
    def _new_game(self, payload: dict) -> None:
        mode = "m2m" if str(payload.get("mode", "h2m")).lower() == "m2m" else "h2m"
        white = payload.get("white") or {"kind": "human"}
        black = payload.get("black") or {"kind": "engine", "level": "L2"}
        if not isinstance(white, dict) or not isinstance(black, dict):
            raise ApiError(400, "player specs must be objects")
        for spec in (white, black):
            kind = spec.get("kind", "engine")
            if kind not in ("human", "engine"):
                raise ApiError(400, "player kind must be 'human' or 'engine'")
            if kind == "engine":
                try:
                    key = normalize_level(spec.get("level") or "L2")
                    if key not in LEVEL_LABELS:
                        raise ValueError("not a selectable GUI engine")
                except Exception as exc:
                    raise ApiError(400, str(exc))
        fen = payload.get("fen")
        if fen is not None:
            try:
                board = chess.Board(fen)
                if not board.is_valid():
                    raise ValueError
            except Exception:
                raise ApiError(400, "invalid FEN")
        with SESSION_LOCK:
            state = SESSION.new_game(mode=mode, white=white, black=black, fen=fen)
        self._json(state)

    def _hint(self, payload: dict) -> None:
        with SESSION_LOCK:
            game = SESSION.controller
            if game is None or SESSION.is_finished():
                raise ApiError(409, "no active position to analyse")
            board = game.board.get_chess_board()
            side = SESSION.side_to_move()
            level = payload.get("level")
            if level:
                try:
                    level = normalize_level(level)
                    if level not in LEVEL_LABELS:
                        raise ValueError("not a selectable GUI engine")
                except Exception as exc:
                    raise ApiError(400, str(exc))
            else:
                level = (SESSION.players[side].get("level") or "L3")
                try:
                    level = normalize_level(level)
                except Exception:
                    level = "L3"
            engine = get_engine(level)
            result = engine.choose(board.copy(stack=True))
            san = ""
            if result.get("move"):
                try:
                    san = board.san(chess.Move.from_uci(result["move"]))
                except Exception:
                    san = result["move"]
            self._json({"ok": True, "hint": dict(result, san=san, level=level)})

    def _quickmatch(self, payload: dict) -> None:
        try:
            white = normalize_level(payload.get("white") or "L1")
            black = normalize_level(payload.get("black") or "L2")
            if white not in LEVEL_LABELS or black not in LEVEL_LABELS:
                raise ValueError("not a selectable GUI engine")
        except Exception as exc:
            raise ApiError(400, str(exc))
        try:
            games = int(payload.get("games") or 4)
            max_plies = int(payload.get("max_plies") or 120)
            movetime_ms = int(payload.get("movetime_ms") or 120)
        except (TypeError, ValueError):
            raise ApiError(400, "games/max_plies/movetime_ms must be integers")
        job = MatchJob(white, black, games, max_plies, movetime_ms).start()
        with JOBS_LOCK:
            JOBS[job.id] = job
        _prune_jobs()
        self._json({"ok": True, "job": job.snapshot()})

    # -- static files ---------------------------------------------------- #
    def _static(self, path: str) -> None:
        if path in ("", "/"):
            path = "/index.html"
        relative = path.lstrip("/")
        target = os.path.realpath(os.path.join(WEB_DIR, relative))
        if not target.startswith(os.path.realpath(WEB_DIR) + os.sep) and target != os.path.realpath(WEB_DIR):
            return self._error(403, "forbidden")
        if os.path.isdir(target):
            target = os.path.join(target, "index.html")
        if not os.path.isfile(target):
            return self._error(404, "not found")
        ext = os.path.splitext(target)[1].lower()
        content_type = {
            ".html": "text/html; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".mjs": "text/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".json": "application/json; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".webp": "image/webp",
            ".jpg": "image/jpeg",
            ".woff2": "font/woff2",
            ".ico": "image/x-icon",
            ".txt": "text/plain; charset=utf-8",
        }.get(ext, "application/octet-stream")
        with open(target, "rb") as handle:
            body = handle.read()
        self._send(200, body, content_type)


def serve(host: str = "127.0.0.1", port: int = 8787,
          open_browser: bool = True, quiet: bool = False) -> None:
    """Start the local server. Blocks until Ctrl+C."""
    httpd = None
    last_error = None
    for candidate in range(port, port + 12):
        try:
            httpd = ThreadingHTTPServer((host, candidate), Handler)
            port = candidate
            break
        except OSError as exc:
            last_error = exc
    if httpd is None:
        raise SystemExit("Could not bind a port near %d: %s" % (port, last_error))
    httpd.daemon_threads = True

    url = "http://%s:%d/" % (host, port)
    banner = (
        "\n  \033[38;5;44m███\033[0m  ChessMind · AI Chess Lab\n"
        "  \033[38;5;240mContrastive position understanding · H2M & M2M\n\033[0m\n"
        "  \033[1m%s\033[0m\n\n"
        "  Ctrl+C to stop.\n" % url
    )
    if not quiet:
        print(banner)
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        if not quiet:
            print("\n  Shutting down.\n")
    finally:
        httpd.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ChessMind local web app")
    parser.add_argument("--host", default="127.0.0.1", help="bind address")
    parser.add_argument("--port", type=int, default=8787, help="preferred port")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    parser.add_argument("--quiet", action="store_true", help="suppress the banner")
    args = parser.parse_args(argv)
    # 托管环境（WorkBuddy / 云平台）通过环境变量下发端口与绑定地址；
    # 检测到 PORT/HOST 环境变量即判定为服务端模式：不弹浏览器、不绑 127.0.0.1。
    env_host = os.environ.get("HOST")
    env_port = os.environ.get("PORT")
    server_mode = bool(env_port or env_host)
    host = env_host or args.host
    try:
        port = int(env_port) if env_port else args.port
    except ValueError:
        port = args.port
    serve(host, port,
          open_browser=(not args.no_browser) and not server_mode,
          quiet=args.quiet or server_mode)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
