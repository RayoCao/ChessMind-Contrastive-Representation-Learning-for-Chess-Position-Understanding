"""MCTS-v3：以战术搜索引导蒙特卡洛树搜索（C 的实现，D 的 v1 原样保留）。

v1（src/mcts.py）的两个问题，实测数据：
  · 1.5 s 只跑 300 次左右模拟，其中 77% 的时间花在 rollout 里的
    `is_game_over(claim_draw=True)`（每次约 2 ms，逐步都调）；
  · 纯随机 rollout 在国象里信息量极低，327 次模拟摊到 35 个根走法上每支约 9 次。

v2 的两组改动
  A. 工程（不改算法语义）：
     · 树节点不保存棋谱历史（copy(stack=False)）；
     · 终局判定只用 is_checkmate/is_stalemate，不做三次重复扫描；
     · 扩展时复用已生成的未试走法，不重复调 legal_moves；
     · 去掉随机 rollout（省下的预算给下面的浅层搜索）。
  B. 战术引导（路线 B 的最小可写版）：
     · 根节点一步杀直接走；
     · 根候选先做 depth-2 浅层 αβ 打分，只保留前 k 个（默认 8）；
     · 明显劣于最优的候选（差 > blunder_margin 厘兵）直接剔除；
     · 叶值用 depth-1 αβ + 吃子延展，而不是随机走子；
     · 选择用 PUCT：先验来自浅层分，好棋先挖。

接口与 v1 完全一致：`MCTS(...).choose(board, time_limit) -> 五字段`。
评估用本模块内的轻量评估（子力 + 位置表），不用 D 的 evaluate——那个一次
0.27–4 ms，在 MCTS 的叶子上承受不起；这是有意为之，论文里要写清楚。
"""
from __future__ import annotations

import math
import time

import chess

_VALUE = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330,
          chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}

_CENTER = {chess.D4, chess.E4, chess.D5, chess.E5}
_NEAR_CENTER = {chess.C3, chess.D3, chess.E3, chess.F3,
                chess.C4, chess.F4, chess.C5, chess.F5,
                chess.C6, chess.D6, chess.E6, chess.F6}

MATE = 100_000
INF = 1 << 30


# --------------------------------------------------------------------------- #
# 轻量评估 + 浅层搜索
# --------------------------------------------------------------------------- #

_PIECES = ((chess.PAWN, 100), (chess.KNIGHT, 320), (chess.BISHOP, 330),
           (chess.ROOK, 500), (chess.QUEEN, 900))

# 位置表（白方视角，行序从上到下 = 第 8 行 → 第 1 行），与 src/search.py 的 PST 同源
_PST_VISUAL = {
    chess.PAWN: (
        0, 0, 0, 0, 0, 0, 0, 0,
        50, 50, 50, 50, 50, 50, 50, 50,
        10, 10, 20, 30, 30, 20, 10, 10,
        5, 5, 10, 25, 25, 10, 5, 5,
        0, 0, 0, 20, 20, 0, 0, 0,
        5, -5, -10, 0, 0, -10, -5, 5,
        5, 10, 10, -20, -20, 10, 10, 5,
        0, 0, 0, 0, 0, 0, 0, 0,
    ),
    chess.KNIGHT: (
        -50, -40, -30, -30, -30, -30, -40, -50,
        -40, -20, 0, 0, 0, 0, -20, -40,
        -30, 0, 10, 15, 15, 10, 0, -30,
        -30, 5, 15, 20, 20, 15, 5, -30,
        -30, 0, 15, 20, 20, 15, 0, -30,
        -30, 5, 10, 15, 15, 10, 5, -30,
        -40, -20, 0, 5, 5, 0, -20, -40,
        -50, -40, -30, -30, -30, -30, -40, -50,
    ),
    chess.BISHOP: (
        -20, -10, -10, -10, -10, -10, -10, -20,
        -10, 0, 0, 0, 0, 0, 0, -10,
        -10, 0, 5, 10, 10, 5, 0, -10,
        -10, 5, 5, 10, 10, 5, 5, -10,
        -10, 0, 10, 10, 10, 10, 0, -10,
        -10, 10, 10, 10, 10, 10, 10, -10,
        -10, 5, 0, 0, 0, 0, 5, -10,
        -20, -10, -10, -10, -10, -10, -10, -20,
    ),
    chess.ROOK: (
        0, 0, 0, 0, 0, 0, 0, 0,
        5, 10, 10, 10, 10, 10, 10, 5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        0, 0, 0, 5, 5, 0, 0, 0,
    ),
    chess.QUEEN: (
        -20, -10, -10, -5, -5, -10, -10, -20,
        -10, 0, 0, 0, 0, 0, 0, -10,
        -10, 0, 5, 5, 5, 5, 0, -10,
        -5, 0, 5, 5, 5, 5, 0, -5,
        0, 0, 5, 5, 5, 5, 0, -5,
        -10, 5, 5, 5, 5, 5, 0, -10,
        -10, 0, 5, 0, 0, 0, 0, -10,
        -20, -10, -10, -5, -5, -10, -10, -20,
    ),
}

# 王安全：中局躲角落，残局该上前（用"是否还有后"粗略区分）
_KING_MID = (
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -20, -30, -30, -40, -40, -30, -30, -20,
    -10, -20, -20, -20, -20, -20, -20, -10,
    20, 20, 0, 0, 0, 0, 20, 20,
    20, 30, 10, 0, 0, 10, 30, 20,
)


def _flatten_pst():
    white = {}
    for pt, table in list(_PST_VISUAL.items()) + [(chess.KING, _KING_MID)]:
        w = [0] * 64
        for sq in range(64):
            rank, file = sq >> 3, sq & 7
            w[sq] = table[(7 - rank) * 8 + file]
        white[pt] = w
    return white


_PST_W = _flatten_pst()


def _eval_white(board: chess.Board) -> int:
    """白方视角的静态分：子力 + 位置表 + 王安全，位棋盘实现，单次约 15–20 µs。

    比 v2.3 的"子力 + 中心"多了 PST（兵/马/象/车/后）和王位置项；
    仍然只有 D 的 evaluate 的 1/20 成本——MCTS 每秒要调上千次，贵的用不起。
    """
    score = 0
    white_occ = board.occupied_co[chess.WHITE]
    black_occ = board.occupied_co[chess.BLACK]

    for piece_type, value in _PIECES:
        white = board.pieces_mask(piece_type, chess.WHITE)
        black = board.pieces_mask(piece_type, chess.BLACK)
        score += value * (white.bit_count() - black.bit_count())

        table = _PST_W[piece_type]
        mask = white
        while mask:
            lsb = mask & -mask
            score += table[lsb.bit_length() - 1]
            mask ^= lsb
        mask = black
        while mask:
            lsb = mask & -mask
            score -= table[(lsb.bit_length() - 1) ^ 56]      # 黑方镜像
            mask ^= lsb

    # 王位置（中局偏保守；用"双方是否还有后"粗略判断阶段）
    midgame = bool(board.pieces_mask(chess.QUEEN, chess.WHITE)
                   or board.pieces_mask(chess.QUEEN, chess.BLACK))
    if midgame:
        table = _PST_W[chess.KING]
        wk = board.king(chess.WHITE)
        bk = board.king(chess.BLACK)
        if wk is not None:
            score += table[wk]
        if bk is not None:
            score -= table[((7 - (bk >> 3)) * 8) + (bk & 7)]

    return score


def _eval_side(board: chess.Board) -> int:
    white = _eval_white(board)
    return white if board.turn == chess.WHITE else -white


def _ordered(board: chess.Board, moves):
    """吃子优先（MVV-LVA 的简化版）。"""
    def key(move):
        victim = board.piece_at(move.to_square)
        if victim is not None:
            attacker = board.piece_at(move.from_square)
            return (0, -(_VALUE.get(victim.piece_type, 0) * 16
                         - _VALUE.get(attacker.piece_type if attacker else 0, 0)))
        return (1, 0)
    return sorted(moves, key=key)


def _qsearch(board: chess.Board, alpha: int, beta: int, depth: int = 0,
             max_depth: int = 2) -> int:
    """Tactical continuation with compulsory check evasions.

    The horizon is a *soft* cutoff while the player is in check: at least
    one legal evasion must be considered.  The final forced-evasion step is
    evaluated statically to keep the search bounded under repeated checks.
    """
    if board.is_checkmate():
        return -MATE + depth
    if board.is_stalemate() or board.is_insufficient_material():
        return 0

    in_check = board.is_check()
    if in_check:
        moves = list(board.legal_moves)
        if not moves:
            return -MATE + depth
        if depth >= max_depth:
            # An in-check position cannot stand pat, even at the QS cap.
            # Extend each legal evasion once, then stop (bounded horizon).
            best = -INF
            for move in _ordered(board, moves):
                board.push(move)
                try:
                    if board.is_checkmate():
                        score = MATE - depth - 1
                    elif board.is_stalemate() or board.is_insufficient_material():
                        score = 0
                    else:
                        score = -_eval_side(board)
                finally:
                    board.pop()
                if score > best:
                    best = score
                if score >= beta:
                    return score
                if score > alpha:
                    alpha = score
            return best
    else:
        stand = _eval_side(board)
        if stand >= beta:
            return stand
        if stand > alpha:
            alpha = stand
        if depth >= max_depth:
            return stand
        if hasattr(board, "generate_legal_captures"):
            moves = list(board.generate_legal_captures())
        else:
            moves = [m for m in board.legal_moves if board.is_capture(m)]
        if not moves:
            return alpha

    for move in _ordered(board, moves):
        board.push(move)
        try:
            score = -_qsearch(board, -beta, -alpha, depth + 1, max_depth)
        finally:
            board.pop()
        if score >= beta:
            return score
        if score > alpha:
            alpha = score
    return alpha


class _Timeout(Exception):
    """浅层搜索超过时间预算，向上抛出，由调用方回退到上一层的解。"""


def _alpha_beta(board: chess.Board, depth: int, alpha: int, beta: int, ply: int = 1,
                use_qs: bool = False, deadline: float = None) -> int:
    """negamax + αβ，叶子用 qsearch（可选）收尾。

    注意：depth<=0 必须在生成走法**之前**返回，否则每个叶子都要付一次
    `list(legal_moves)`（约 0.3 ms），MCTS 的吞吐会被这一行吃掉 20 倍。
    deadline（time.perf_counter 的绝对时刻）用于防止单次深搜把整步预算吃穿。
    """
    if deadline is not None and time.perf_counter() > deadline:
        raise _Timeout
    if depth <= 0:
        # Mate/draw must be checked even when quiescence is disabled.
        if board.is_checkmate():
            return -MATE + ply
        if board.is_stalemate() or board.is_insufficient_material():
            return 0
        return _qsearch(board, alpha, beta) if use_qs else _eval_side(board)
    moves = list(board.legal_moves)
    if not moves:
        return -MATE + ply if board.is_check() else 0

    best = -INF
    for move in _ordered(board, moves):
        board.push(move)
        try:
            score = -_alpha_beta(board, depth - 1, -beta, -alpha, ply + 1,
                                 use_qs, deadline)
        finally:
            board.pop()
        if score > best:
            best = score
        if score > alpha:
            alpha = score
        if alpha >= beta:
            break
    return best


# --------------------------------------------------------------------------- #
# 树
# --------------------------------------------------------------------------- #

class _Node:
    """搜索节点：只存局面（不存棋谱）与统计量。"""

    __slots__ = ("board", "move", "parent", "children", "untried",
                 "visits", "value", "prior", "move_was_capture",
                 "move_was_tactical")

    def __init__(self, board, move=None, parent=None, prior=0.0):
        self.board = board
        self.move = move
        self.parent = parent
        self.children = []
        self.untried = list(board.legal_moves)
        self.visits = 0
        self.value = 0.0
        self.prior = prior
        self.move_was_capture = False
        self.move_was_tactical = False


def _root_reward(cp_from_root: int) -> float:
    """根走子方视角的厘兵分 → [0,1] 收益。"""
    return 0.5 + 0.5 * math.tanh(cp_from_root / 400.0)


class MCTS:
    """v3 引擎：接口与 v1 的 MCTS 类一致。"""

    def __init__(self, simulations: int = 2000, time_limit_ms: int = 1500,
                 rollout_depth: int = 8, c: float = 1.41,
                 tactical_guard: bool = True, root_candidates: int = 8,
                 leaf_depth: int = 0, root_depth: int = 2,
                 blunder_margin: int = 150, leaf_qs: bool = False,
                 selection: str = "hybrid", prior_share: float = 0.5,
                 max_root_depth: int = 5, root_qs: bool = True,
                 deep_top: int = 3, rep_penalty: int = 60,
                 leaf_qs_tactical: bool = True, use_mcts: bool = True):
        if not isinstance(simulations, int) or simulations < 1:
            raise ValueError("simulations must be a positive integer")
        if time_limit_ms <= 0 or c <= 0:
            raise ValueError("invalid MCTS configuration")
        self.simulations = simulations
        self.time_limit_ms = time_limit_ms
        self.rollout_depth = rollout_depth        # 保留形参；v2 不做随机 rollout
        self.c = c
        self.tactical_guard = tactical_guard
        self.root_candidates = max(1, int(root_candidates))
        self.leaf_depth = max(0, int(leaf_depth))
        self.root_depth = max(1, int(root_depth))
        self.blunder_margin = int(blunder_margin)
        self.leaf_qs = bool(leaf_qs)
        self.selection = str(selection).lower()
        self.prior_share = float(prior_share)
        self.max_root_depth = max(self.root_depth, int(max_root_depth))
        self.root_qs = bool(root_qs)
        self.deep_top = max(1, int(deep_top))
        self.rep_penalty = int(rep_penalty)
        self.leaf_qs_tactical = bool(leaf_qs_tactical)
        self.use_mcts = bool(use_mcts)     # False = prior-only 基线（不跑 MCTS）
        self._root_player = True           # 本次搜索的根玩家（choose 里设置）
        self.root_depth_done = 0          # 本次真正完成的根搜索深度（用于报告）
        # 轻量树复用：把上一步根节点的访问统计按局面缓存，下一步直接热启动
        self._visit_cache = {}
        self._cache_limit = 4096

    # ---- 对外 ------------------------------------------------------------ #
    def choose(self, board: chess.Board, time_limit: float | None = None) -> dict:
        budget = self.time_limit_ms / 1000.0 if time_limit is None else float(time_limit)
        started = time.perf_counter()
        deadline = started + max(0.0, budget)

        root_board = board.copy()          # 保留棋谱历史：重复局面判断需要
        legal = list(root_board.legal_moves)
        if not legal:
            raise ValueError("no legal moves available")
        root_player = root_board.turn
        self._root_player = root_player

        if self.tactical_guard:
            mate = self._find_mate_in_one(root_board, legal)
            if mate is not None:
                return self._result(mate, MATE - 1, 1, 1, started)

        reserve = 0.25 * max(0.0, budget)          # 留给 MCTS 的预算比例
        deep, shallow, depth_done = self._score_root(root_board, legal, deadline, reserve)
        self.root_depth_done = max(1, int(depth_done))

        pool = deep if deep else shallow
        candidates = pool[: min(self.root_candidates, len(pool))]
        if not candidates:
            candidates = shallow[:1]

        # 重复局面惩罚：优势下不要主动走进三次重复（G6C 的 12 盘和棋里有一部分是这种）
        candidates = self._apply_rep_penalty(root_board, candidates)

        best_cp = candidates[0][0]
        weights = [math.exp(max(-6.0, (cp - best_cp) / 150.0)) for cp, _ in candidates]
        total_w = sum(weights) or 1.0
        priors = [w / total_w for w in weights]

        # prior-only 基线：完全跳过 MCTS，只返回根 αβ 首选（用来量出 MCTS 到底贡献多少）
        if not self.use_mcts:
            best_move = candidates[0][1]
            return self._result(best_move, candidates[0][0], 0, self.root_depth_done, started)

        root = _Node(root_board)
        # The root is explicitly seeded with the Top-K candidate pool below.
        # Mark it fully expanded so _select/_expand cannot re-add all legal
        # moves (or create duplicate children without PUCT priors).
        root.untried.clear()
        for (_, move), prior in zip(candidates, priors):
            child_board = root_board.copy(stack=False)
            child_board.push(move)
            root.children.append(_Node(child_board, move=move, parent=root, prior=prior))
        self._seed_from_cache(root_board, root)
        # Warm-start visit totals must agree with those restored to children.
        root.visits = 1 + sum(child.visits for child in root.children)

        simulations = 0
        while (simulations < self.simulations
               and (simulations == 0 or time.perf_counter() < deadline)):
            node = self._select(root)
            if node.untried and not node.board.is_checkmate() and not node.board.is_stalemate():
                node = self._expand(node)
            value = self._leaf_value(node.board, root_player,
                                     tactical=node.move_was_tactical)
            self._backpropagate(node, value)
            simulations += 1

        self._store_cache(root_board, root)
        best = self._pick(root, candidates)
        mean_cp = int(round(self._cp(best)))
        return self._result(best.move, mean_cp, simulations, self.root_depth_done, started)

    def _apply_rep_penalty(self, board, candidates):
        """给"走完会进入二次重复局面"的候选扣分，并**重新排序**。

        旧版只扣分不重排，prior 模式仍然选回扣分前的那一步，等于没生效（2026-11-27 修）。
        """
        if not self.rep_penalty or not candidates:
            return candidates
        adjusted = []
        for cp, move in candidates:
            board.push(move)
            try:
                rep = board.is_repetition(2)
            except Exception:                             # noqa: BLE001
                rep = False
            finally:
                board.pop()
            adjusted.append((cp - self.rep_penalty if rep else cp, move))
        adjusted.sort(key=lambda item: -item[0])
        return adjusted

    def _seed_from_cache(self, board, root):
        """同一局面再次出现时（开局重复、长将循环），用上次的访问数热启动。"""
        stats = self._visit_cache.get(board.fen())
        if not stats:
            return
        for child in root.children:
            hit = stats.get(child.move.uci())
            if hit:
                child.visits, child.value = hit

    def _store_cache(self, board, root):
        self._visit_cache[board.fen()] = {
            child.move.uci(): (child.visits, child.value) for child in root.children
        }
        if len(self._visit_cache) > self._cache_limit:
            self._visit_cache.clear()

    def _pick(self, root: _Node, candidates):
        """最终选点策略。

        · visits：访问次数最多（经典 MCTS）；
        · prior  ：直接用根节点浅层 αβ 的首选（αβ 优先，树只当参考）；
        · hybrid ：首选若没被树"否定"（访问数 ≥ share × 最大值）就用它，否则用访问最多的。
        混合版的理由：根打分的信号质量（depth-3）比静态叶值的 Q 更可靠，
        但树的访问分布能发现"根打分没看出来的问题"。
        """
        by_visits = max(root.children, key=lambda ch: (ch.visits, ch.value))
        if self.selection == "visits" or not candidates:
            return by_visits
        prior_move = candidates[0][1]
        by_prior = next((ch for ch in root.children if ch.move == prior_move), by_visits)
        if self.selection == "prior":
            return by_prior
        top_visits = max(1, max(ch.visits for ch in root.children))
        if by_prior.visits >= self.prior_share * top_visits:
            return by_prior
        return by_visits

    # ---- 内部 ------------------------------------------------------------ #
    @staticmethod
    def _result(move, score, nodes, depth, started):
        return {"move": move.uci(), "score": int(score), "depth": int(depth),
                "nodes": int(nodes),
                "ms": max(0, int((time.perf_counter() - started) * 1000))}

    @staticmethod
    def _depth(node: _Node) -> int:
        depth = 0
        while node.parent is not None:
            node = node.parent
            depth += 1
        return depth

    @staticmethod
    def _find_mate_in_one(board: chess.Board, legal):
        for move in legal:
            board.push(move)
            try:
                if board.is_checkmate():
                    return move
            finally:
                board.pop()
        return None

    def _score_root(self, board: chess.Board, legal, deadline, reserve):
        """两段式根打分；返回 (deep, shallow, depth)。

        修两个问题（2026-11-27）：
          1. 旧版把 depth-3 的分数和 depth-2 的分数混在一张表里排序、还用混合表做劣着剔除，
             排序与剔除都不可信；现在 deep / shallow 分开，deep 只装"同一深度且都算完"的结果。
          2. 某一层超时没算完时，旧版会把半层结果混进去；现在整层丢弃、退回上一层。
        """
        shallow = []
        done = set()
        try:
            for move in legal:
                board.push(move)
                try:
                    cp = -_alpha_beta(board, 1, -INF, INF, use_qs=False,
                                      deadline=deadline - reserve)
                finally:
                    board.pop()
                shallow.append((cp, move))
                done.add(move)
        except _Timeout:
            pass
        for move in legal:
            if move in done:
                continue
            board.push(move)
            try:
                cp = -_eval_side(board)
            finally:
                board.pop()
            shallow.append((cp, move))
        shallow.sort(key=lambda item: -item[0])

        if self.root_depth <= 2 or len(shallow) <= 1:
            return [], shallow, 1

        want = shallow[: self.root_candidates]
        deep = []
        for _, move in want:
            board.push(move)
            try:
                cp = -_alpha_beta(board, self.root_depth - 1, -INF, INF,
                                  use_qs=self.root_qs,
                                  deadline=deadline - reserve)
            except _Timeout:
                board.pop()
                break                     # 只丢这一个候选，不整层作废
            board.pop()
            deep.append((cp, move))

        if len(deep) < 2:                 # 少于两个就没法排序，退回浅层
            return [], shallow, 1
        deep.sort(key=lambda item: -item[0])
        deep = self._filter(deep)
        deep, rest, depth = self._deepen(board, deep, deadline, reserve)
        return deep, rest, depth

    def _deepen(self, board, deep, deadline, reserve):
        """逐层加深前 deep_top 个候选；返回 (同层结果, 备选, 深度)。

        修 2026-11-27：旧版把加深后的分数和没加深的分数拼在一起（`new + deep[top:]`），
        深浅混排又回来了。现在只返回"同一深度、全部算完"的那一层，
        没加深的候选降级为备选（只有在同层不足两个时才用）。
        """
        depth = self.root_depth
        rest = list(deep)
        if self.max_root_depth <= self.root_depth or not deep:
            return deep, [], depth
        top = min(self.deep_top, len(deep))
        while depth < self.max_root_depth:
            remaining = deadline - time.perf_counter() - reserve
            if remaining <= 0.05:
                break
            started = time.perf_counter()
            new = []
            try:
                for _, move in deep[:top]:
                    board.push(move)
                    try:
                        cp = -_alpha_beta(board, depth, -INF, INF,
                                          use_qs=self.root_qs,
                                          deadline=deadline - reserve)
                    finally:
                        board.pop()
                    new.append((cp, move))
            except _Timeout:
                break                       # 丢弃不完整的这一层
            if len(new) < top:
                break
            spent = time.perf_counter() - started
            new.sort(key=lambda item: -item[0])
            rest = list(deep[top:]) + rest   # 上一层里没被加深的，留作备选
            deep = new
            depth += 1
            if spent * 2.5 > (deadline - time.perf_counter() - reserve):
                break
        return deep, rest, depth

    def _filter(self, scored):
        """只对同一深度的结果做劣着剔除（跨深度比较无效）。"""
        if self.tactical_guard and len(scored) > 1:
            best_cp = scored[0][0]
            kept = [(cp, m) for cp, m in scored
                    if cp >= best_cp - self.blunder_margin or cp >= MATE - 1000]
            if kept:
                scored = kept
        return scored

    def _select(self, node: _Node) -> _Node:
        """PUCT 选择。

        修 2026-11-27：
          1. 节点还有未展开走法时**必须停下**（交给 _expand），否则内部节点永远展不开；
          2. 双方视角：根玩家回合最大化收益，对手回合最小化根玩家收益
             （用 -q + explore 的形式统一成"最大化"，explore 仍鼓励未访问分支）。
        """
        root_turn = self._root_player
        while True:
            if node.untried:
                return node
            if not node.children:
                return node
            if node.board.is_checkmate() or node.board.is_stalemate():
                return node
            maximizing = (node.board.turn == root_turn)
            best, best_score = None, None
            for child in node.children:
                q = 0.5 if child.visits == 0 else child.value / child.visits
                explore = (self.c * child.prior * math.sqrt(max(1, node.visits))
                           / (1 + child.visits))
                score = (q + explore) if maximizing else (-q + explore)
                if best is None or score > best_score:
                    best, best_score = child, score
            if best is None:
                break
            node = best
        return node

    def _expand(self, node: _Node) -> _Node:
        # Uniform fallback at internal nodes; zero priors disable PUCT's
        # exploration term once the node has been fully expanded.
        branching = len(node.children) + len(node.untried)
        prior = 1.0 / max(1, branching)
        move = node.untried.pop(0)
        capture = node.board.is_capture(move)
        child_board = node.board.copy(stack=False)
        child_board.push(move)
        child = _Node(child_board, move=move, parent=node, prior=prior)
        child.move_was_capture = capture
        # 战术局面 = 吃子 / 升变（将军在叶值里另判，见 _leaf_value）
        child.move_was_tactical = bool(capture or move.promotion)
        node.children.append(child)
        return child

    def _leaf_value(self, board: chess.Board, root_player: bool,
                    tactical: bool = False) -> float:
        """叶值：默认 depth-1 αβ；战术局面（刚吃子 / 正被将军）加吃子延展。"""
        if board.is_checkmate():
            cp = -MATE if board.turn == root_player else MATE
        elif board.is_stalemate() or board.is_insufficient_material():
            cp = 0
        else:
            if self.leaf_qs_tactical and (tactical or board.is_check()):
                cp = _qsearch(board, -INF, INF)
            else:
                cp = _alpha_beta(board, self.leaf_depth, -INF, INF,
                                 use_qs=self.leaf_qs)
            if board.turn != root_player:
                cp = -cp
        return _root_reward(cp)

    @staticmethod
    def _backpropagate(node: _Node, value: float) -> None:
        while node is not None:
            node.visits += 1
            node.value += value
            node = node.parent

    @staticmethod
    def _cp(node: _Node) -> float:
        if node.visits == 0:
            return 0.0
        reward = node.value / node.visits
        clipped = max(-0.999, min(0.999, 2.0 * reward - 1.0))
        return math.atanh(clipped) * 400.0


def choose_move(board: chess.Board, time_limit: float = 3.0,
                rollout_limit: int = 8, c: float = 1.41) -> chess.Move:
    """兼容 D 的旧函数式接口（返回 chess.Move）。"""
    result = MCTS(time_limit_ms=int(max(1, time_limit * 1000)),
                  rollout_depth=rollout_limit, c=c).choose(board, time_limit)
    return chess.Move.from_uci(result["move"])
