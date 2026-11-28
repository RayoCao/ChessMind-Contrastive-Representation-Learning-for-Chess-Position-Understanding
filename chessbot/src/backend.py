"""界面 ↔ 后端适配层（E 负责；本文件**不含任何国际象棋规则**）

后端已交付（dev 分支）：
  · src/game.py       GameController  —— 对局控制器（走子 / AI / 悔棋 / 结果）
  · src/engine.py     build_engine     —— 四档引擎（L1/L2/L3/CUSTOM）
  · src/experiment.py ExperimentRunner —— 批量实验 + CSV

界面（ui_tk.py）只调本模块。找不到后端时退化为空棋盘，界面仍可启动。
"""
import os
import sys
import threading
import time


def _root():
    """资源根目录：源码运行 / PyInstaller 打包都成立。"""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


ROOT = _root()
CONFIG_PATH = os.path.join(ROOT, "config.yaml")

BACKEND_NAME = "未找到后端"
HAS_CONTROLLER = False
HAS_REAL_RULES = False
HAS_DEMO = False
HAS_EXPERIMENT = False
ERROR = ""

_ctrl = None
_engines = {}
_lock = threading.Lock()

try:
    from src.game import GameController
    from src.engine import build_engine
    HAS_CONTROLLER = True
    HAS_REAL_RULES = True
    BACKEND_NAME = "GameController + 真实引擎（L1/L2/L3/CUSTOM）"
except Exception as exc:                       # 后端缺失时界面仍可启动
    GameController = None
    build_engine = None
    ERROR = "%s: %s" % (type(exc).__name__, exc)

try:
    from src.experiment import run_experiment as _run_experiment
    HAS_EXPERIMENT = True
except Exception as exc:
    _run_experiment = None
    if not ERROR:
        ERROR = "%s: %s" % (type(exc).__name__, exc)


def _cfg_path():
    return CONFIG_PATH if os.path.exists(CONFIG_PATH) else None


def engine_for(level):
    """按档位取引擎（带缓存，避免每次重装评估器）。"""
    if build_engine is None:
        return None
    key = str(level)
    with _lock:
        if key not in _engines:
            _engines[key] = build_engine(key, config_path=_cfg_path())
        return _engines[key]


# ═══════════════════════ 对局 ═══════════════════════

def new_game(cfg=None):
    """开新局。cfg: {mode, level, human_white}。"""
    global _ctrl
    cfg = cfg or {}
    if GameController is None:
        _ctrl = None
        return False
    mode = str(cfg.get("mode", "h2m"))
    level = cfg.get("level", "中等")
    human_white = bool(cfg.get("human_white", True))
    try:
        if mode == "m2m":                      # 机机：默认困难 vs 最终自创算法
            white = engine_for(cfg.get("white") or "L3")
            black = engine_for(cfg.get("black") or "CUSTOM")
        elif human_white:                      # 人执白：AI 执黑
            white, black = None, engine_for(level)
        else:                                  # 人执黑：AI 执白
            white, black = engine_for(level), None
        fen = cfg.get("fen") or None
        _ctrl = GameController(white, black, fen=fen, max_plies=300)
        _ctrl._ui_level = level  # hint engine follows selected opponent level
        return True
    except Exception as exc:
        _ctrl = None
        globals()["ERROR"] = "%s: %s" % (type(exc).__name__, exc)
        return False


def get_board():
    """(8×8 网格, 是否白方走子)。"""
    if _ctrl is not None:
        return _ctrl.get_board()
    return [[None] * 8 for _ in range(8)], True


def moves_from(square):
    if _ctrl is not None:
        return _ctrl.moves_from(square)
    return []


def make_move(frm, to, promotion=None):
    if _ctrl is None:
        return False
    return _ctrl.make_move(frm, to, promotion)


def current_controller():
    """当前对局控制器快照（AI 线程用，避免新开局时串局）。"""
    return _ctrl


def play_ai_turn(time_limit=2.0, controller=None):
    """后端替当前方走一步（含落子），返回记录 dict 或 None。"""
    ctrl = controller if controller is not None else _ctrl
    if ctrl is None:
        return None
    return ctrl.play_engine_turn(time_limit=time_limit)


def preview_ai_move(time_limit=1.2):
    """只读试探一步（不落子），返回 (from, to) 或 None。供「提示」用。"""
    if _ctrl is None:
        return None
    try:
        level = "L2"
        cfg = getattr(_ctrl, "_ui_level", None)
        if cfg:
            level = cfg
        eng = engine_for(level)
        board = _ctrl.board.get_chess_board()
        res = eng.choose(board, time_limit=time_limit)
        uci = res["move"]
        return (uci[:2], uci[2:4])
    except Exception:
        return None


def undo(n=1):
    if _ctrl is None:
        return False
    return _ctrl.undo_move(n)


def is_finished():
    return bool(_ctrl.is_finished()) if _ctrl is not None else False


def summary():
    if _ctrl is not None:
        return _ctrl.get_summary()
    return {"result": "", "winner": None, "finished": False,
            "termination": "", "error": ERROR, "plies": 0,
            "san_moves": [], "uci_moves": [], "white_nodes": 0,
            "black_nodes": 0, "white_ms": 0, "black_ms": 0, "fen": ""}


def move_records():
    """带 SAN 的走子记录（棋谱直接取这里的 san）。"""
    return _ctrl.move_records if _ctrl is not None else []


def turn_is_human(cfg=None):
    """当前是否轮到人类走（人机模式）。"""
    if _ctrl is None:
        return True
    cfg = cfg or {}
    if str(cfg.get("mode", "h2m")) != "h2m":
        return False
    return bool(_ctrl.turn) == bool(cfg.get("human_white", True))


# ── 兼容旧接口名（ui_tk 顶部 import 用）──
def reset_board():
    return new_game({"mode": "h2m", "level": "中等", "human_white": True})


def undo_last(n=1):
    return undo(n)


def suggest_move():          # 旧接口：AI 已改为 play_ai_turn 直接落子
    return None


# ═══════════════════════ 实验 ═══════════════════════

def available_groups():
    """探测哪些实验组的引擎已就绪：{group: (ok, 原因)}。

    必须用 experiment._build_default_engine 探测，不能用本模块的 engine_for：
    后者只认 L1/L2/L3/CUSTOM 四个档位名，而 G4/G5 的标签是
    AB/NOAB/MATERIAL/POSITION —— 那些是 ExperimentRunner 内部用
    _build_default_engine 现配预算造出来的（同一套 search，只改开关）。
    之前这里误用 engine_for，导致 G4/G5 明明能跑却被判成「引擎未交付」而置灰。
    """
    from src.experiment import GROUP_PAIRS, _build_default_engine
    out = {}
    cache = {}                     # 同标签只造一次（造引擎要装评估器，不便宜）
    for group, (a, b) in GROUP_PAIRS.items():
        try:
            for label in (a, b):
                if label not in cache:
                    cache[label] = _build_default_engine(label)
            out[group] = (True, "")
        except Exception as exc:
            out[group] = (False, f"{a}/{b} 引擎未交付（{type(exc).__name__}）")
    return out


def group_pairs():
    from src.experiment import GROUP_PAIRS
    return dict(GROUP_PAIRS)

def run_experiment(targets, seed, on_row, should_stop, output_csv=None):
    """按组批量跑实验。

    targets: {group: 总局数}；on_row(record) 每局回调（14 列 dict）。
    返回 True 表示走了真实 ExperimentRunner；False 表示不可用。
    """
    if _run_experiment is None or not targets:
        return False
    stop_event = threading.Event()

    def _watch():
        while not stop_event.is_set():
            if should_stop():
                stop_event.set()
                return
            time.sleep(0.08)

    threading.Thread(target=_watch, daemon=True).start()

    def _progress(p):
        rec = p.get("record")
        if rec:
            on_row(rec)

    ok_any = False
    for group, games in targets.items():
        if stop_event.is_set():
            break
        try:
            _run_experiment(
                group, games=int(games), seed=int(seed),
                on_progress=_progress, stop_event=stop_event, resume=True,
                output_csv=output_csv or "experiments/results/results.csv",
                engine_factory=engine_for,
            )
            ok_any = True
        except Exception as exc:
            globals()["ERROR"] = "%s: %s" % (type(exc).__name__, exc)
            on_row({"game_id": 0, "group": group, "white": "", "black": "",
                    "depth_w": 0, "depth_b": 0, "result": "",
                    "plies": 0, "nodes_w": 0, "nodes_b": 0,
                    "ms_w": 0, "ms_b": 0, "seed": int(seed),
                    "error": "%s: %s" % (type(exc).__name__, exc)[:80]})
    return ok_any


# 诊断钩子：CHESSBOT_DEBUG=1 时把后端状态写到文件（打包自检用）
if os.environ.get("CHESSBOT_DEBUG"):
    try:
        with open("/tmp/chessbot_backend.txt", "w", encoding="utf-8") as f:
            f.write("BACKEND=%s\nCTRL=%s\nEXP=%s\nCONFIG=%s\nERROR=%s\n"
                    % (BACKEND_NAME, HAS_CONTROLLER, HAS_EXPERIMENT,
                       CONFIG_PATH, ERROR or "无"))
        for lv in ("L1", "L2", "L3", "CUSTOM"):
            try:
                engine_for(lv)
                with open("/tmp/chessbot_backend.txt", "a", encoding="utf-8") as f:
                    f.write("ENGINE_%s=OK\n" % lv)
            except Exception as exc:
                with open("/tmp/chessbot_backend.txt", "a", encoding="utf-8") as f:
                    f.write("ENGINE_%s=FAIL %s\n" % (lv, exc))
    except Exception:
        pass
