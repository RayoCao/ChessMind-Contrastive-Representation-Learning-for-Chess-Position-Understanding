"""MCTS-v2：修掉性能瓶颈 + 加战术引导的蒙特卡洛树搜索（C 的实现，D 的 v1 原样保留）。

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
             deadline: float | None = None) -> int:
    """Bounded capture search; check positions must examine legal evasions.

    In check, stand-pat is illegal and quiet evasions must be considered. Allow
    two extra plies for forced evasions, then fall back to static evaluation to
    keep the search bounded under a time budget.
    """
    if deadline is not None and time.perf_counter() >= deadline:
        raise _Timeout
    in_check = board.is_check()
    if in_check:
        replies = list(board.legal_moves)
        if not replies:
            return -MATE + depth
        if depth >= 6:
            return _eval_side(board)  # emergency bound, not a stand-pat cutoff
        moves = replies
    else:
        if board.is_stalemate() or board.is_insufficient_material():
            return 0
        stand = _eval_side(board)
        if stand >= beta:
            return stand
        if stand > alpha:
            alpha = stand
        if depth >= 4:
            return stand
        moves = [m for m in board.legal_moves if board.is_capture(m)]
        if not moves:
            return stand

    for move in _ordered(board, moves):
        if deadline is not None and time.perf_counter() >= deadline:
            raise _Timeout
        board.push(move)
        try:
            score = -_qsearch(board, -beta, -alpha, depth + 1, deadline)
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
        # Check is a forcing situation even when optional qsearch is disabled.
        return (_qsearch(board, alpha, beta, deadline=deadline)
                if use_qs or board.is_check() else _eval_side(board))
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
                 "visits", "value", "prior")

    def __init__(self, board, move=None, parent=None, prior=0.0):
        self.board = board
        self.move = move
        self.parent = parent
        self.children = []
        self.untried = list(board.legal_moves)
        self.visits = 0
        self.value = 0.0
        self.prior = prior


def _root_reward(cp_from_root: int) -> float:
    """根走子方视角的厘兵分 → [0,1] 收益。"""
    return 0.5 + 0.5 * math.tanh(cp_from_root / 400.0)


class MCTS:
    """v2 引擎：接口与 v1 的 MCTS 类一致。"""

    def __init__(self, simulations: int = 2000, time_limit_ms: int = 1500,
                 rollout_depth: int = 8, c: float = 1.41,
                 tactical_guard: bool = True, root_candidates: int = 8,
                 leaf_depth: int = 0, root_depth: int = 2,
                 blunder_margin: int = 150, leaf_qs: bool = False,
                 selection: str = "hybrid", prior_share: float = 0.5,
                 max_root_depth: int = 5, root_qs: bool = True):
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
        # 轻量树复用：把上一步根节点的访问统计按局面缓存，下一步直接热启动
        self._visit_cache = {}
        self._cache_limit = 4096

    # ---- 对外 ------------------------------------------------------------ #
    def choose(self, board: chess.Board, time_limit: float | None = None) -> dict:
        budget = self.time_limit_ms / 1000.0 if time_limit is None else float(time_limit)
        started = time.perf_counter()
        deadline = started + max(0.0, budget)

        root_board = board.copy(stack=False)
        legal = list(root_board.legal_moves)
        if not legal:
            raise ValueError("no legal moves available")
        root_player = root_board.turn

        if self.tactical_guard:
            mate = self._find_mate_in_one(root_board, legal)
            if mate is not None:
                return self._result(mate, MATE - 1, 1, 1, started)

        reserve = 0.25 * max(0.0, budget)          # 留给 MCTS 的预算比例
        scored = self._score_root(root_board, legal, deadline, reserve)
        candidates = scored[: min(self.root_candidates, len(scored))]

        best_cp = candidates[0][0]
        weights = [math.exp(max(-6.0, (cp - best_cp) / 150.0)) for cp, _ in candidates]
        total_w = sum(weights) or 1.0
        priors = [w / total_w for w in weights]

        root = _Node(root_board)
        for (_, move), prior in zip(candidates, priors):
            child_board = root_board.copy(stack=False)
            child_board.push(move)
            root.children.append(_Node(child_board, move=move, parent=root, prior=prior))
        # The root's candidate set was chosen by the tactical filter. Do not
        # expand the root's original unfiltered list on later visits.
        root.untried = []
        self._seed_from_cache(root_board, root)
        root.visits = 1 + sum(child.visits for child in root.children)

        simulations = 0
        depth_reached = 1
        while simulations < self.simulations and time.perf_counter() < deadline:
            node = self._select(root)
            if node.untried and not node.board.is_checkmate() and not node.board.is_stalemate():
                node = self._expand(node)
            try:
                value = self._leaf_value(node.board, root_player, deadline=deadline)
            except _Timeout:
                # Do not propagate incomplete simulations into the statistics.
                break
            self._backpropagate(node, value)
            simulations += 1
            depth_reached = max(depth_reached, self._depth(node))

        self._store_cache(root_board, root)
        best = self._pick(root, candidates)
        mean_cp = int(round(self._cp(best)))
        return self._result(best.move, mean_cp, simulations, depth_reached, started)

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
        """两段式根打分：先全部 depth-2，再把前 k 个加深到 root_depth。

        为什么要两段：直接对 35 个根走法跑 depth-3 要 300+ ms，
        在 0.3–0.4 s 的预算里会把 MCTS 的时间全吃光（节点数=0）。
        两段式只对前 8 个加深，代价约 40 + 8×11 ≈ 130 ms。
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
        # 时间不够：剩下的走法用静态分补齐，保证候选集完整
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
            return self._filter(shallow)

        deep = []
        try:
            for cp, move in shallow[: self.root_candidates]:
                board.push(move)
                try:
                    cp = -_alpha_beta(board, self.root_depth - 1, -INF, INF,
                                      use_qs=self.root_qs,
                                      deadline=deadline - reserve)
                finally:
                    board.pop()
                deep.append((cp, move))
        except _Timeout:
            pass                      # 时间不够就只用已经算出来的
        deep.sort(key=lambda item: -item[0])

        # A partial deeper pass must not discard the unvisited top-k moves.
        # Merge by move identity and sort *all* candidates on the same scale.
        merged = {move: cp for cp, move in shallow}
        merged.update({move: cp for cp, move in deep})
        scored = sorted(((cp, move) for move, cp in merged.items()),
                        key=lambda item: -item[0])
        return self._deepen(board, self._filter(scored), deadline, reserve)

    def _deepen(self, board, scored, deadline, reserve):
        """用剩余预算把根节点前 3 个候选逐层加深（迭代加深）。

        为什么需要：v2 前半段的强度上限由 root_depth 决定，固定 depth-3 时
        给再多时间也只会多跑几次静态叶值的模拟（实测 1.0 s 对 L3 只有 15%）。
        加深让"多给的时间"变成真正的搜索深度，这才追得上 αβ。
        """
        if self.max_root_depth <= self.root_depth or not scored:
            return scored
        depth = self.root_depth
        top = 3
        while depth < self.max_root_depth:
            remaining = deadline - time.perf_counter() - reserve
            if remaining <= 0.05:
                break
            depth += 1
            started = time.perf_counter()
            new = []
            try:
                for cp, move in scored[:top]:
                    board.push(move)
                    try:
                        cp = -_alpha_beta(board, depth - 1, -INF, INF,
                                          use_qs=self.root_qs,
                                          deadline=deadline - reserve)
                    finally:
                        board.pop()
                    new.append((cp, move))
                    if time.perf_counter() - started > remaining * 0.5 and len(new) < top:
                        raise _Timeout
            except _Timeout:
                break                 # 保留上一层的完整结果
            spent = time.perf_counter() - started
            merged = {move: cp for cp, move in scored}
            merged.update({move: cp for cp, move in new})
            scored = sorted(((cp, move) for move, cp in merged.items()),
                            key=lambda item: -item[0])
            if spent * 2.5 > (deadline - time.perf_counter() - reserve):
                break          # 下一层大概会超预算，停手
        return scored

    def _filter(self, scored):
        if self.tactical_guard and len(scored) > 1:
            best_cp = scored[0][0]
            kept = [(cp, m) for cp, m in scored
                    if cp >= best_cp - self.blunder_margin or cp >= MATE - 1000]
            if kept:
                scored = kept
        return scored

    def _select(self, node: _Node) -> _Node:
        """PUCT selection with alternating adversarial perspectives.

        Stored values always represent the root player's reward. At a node
        where the opponent moves, the selected child's reward is inverted.
        An expanded node with untried moves must also remain expandable.
        """
        root_player = node.board.turn
        while True:
            if node.untried or not node.children:
                return node
            if node.board.is_checkmate() or node.board.is_stalemate():
                return node
            opponent_turn = node.board.turn != root_player
            best, best_score = None, -1e18
            for child in node.children:
                q = 0.5 if child.visits == 0 else child.value / child.visits
                if opponent_turn:
                    q = 1.0 - q
                explore = (self.c * child.prior * math.sqrt(max(1, node.visits))
                           / (1 + child.visits))
                score = q + explore
                if score > best_score:
                    best, best_score = child, score
            if best is None:
                return node
            node = best

    def _expand(self, node: _Node) -> _Node:
        """Expand one as-yet-untried move, with a nonzero uniform PUCT prior."""
        total_moves = len(node.untried) + len(node.children)
        move = node.untried.pop(0)
        child_board = node.board.copy(stack=False)
        child_board.push(move)
        child = _Node(child_board, move=move, parent=node,
                      prior=1.0 / max(1, total_moves))
        node.children.append(child)
        return child

    def _leaf_value(self, board: chess.Board, root_player: bool,
                    deadline: float | None = None) -> float:
        """Leaf value from the root player's viewpoint, bounded by deadline."""
        if deadline is not None and time.perf_counter() >= deadline:
            raise _Timeout
        if board.is_checkmate():
            cp = -MATE if board.turn == root_player else MATE
        elif board.is_stalemate() or board.is_insufficient_material():
            cp = 0
        else:
            cp = _alpha_beta(board, self.leaf_depth, -INF, INF,
                             use_qs=self.leaf_qs, deadline=deadline)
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
