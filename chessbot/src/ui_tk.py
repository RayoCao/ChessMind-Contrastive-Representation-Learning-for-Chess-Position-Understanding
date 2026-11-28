"""AI Chess Bot · 界面（E 负责，v2 美化版）

═══════════════════════════════════════════════════════════════════
 约定（A 定，不改）
   · 三个类名 HomePage / BoardPage / LabPage，构造参数 (master, app)
   · 切页统一走 app.show("home" | "board" | "lab")
   · 界面只调 fake_board 的三个函数：get_board / moves_from / make_move
     —— B 的真规则就位后只改下面这行 import（src.fake_board -> src.board）
═══════════════════════════════════════════════════════════════════
 设计 token（全局唯一取值来源，代码里不许现编颜色/字号）
   亮色系（暖白纸张质感，2026-11-20 由深色切换）
   背景 BG #f5f2ec｜表面 SURFACE #ffffff｜浮层 SURFACE2 #faf7f1
   悬浮 SURFACE_HI #f1ebe0｜按下 SURFACE_PR #e7dfd1
   边框 BORDER #e6dfd2｜边框强 BORDER_HI #d2c8b7
   文字 TEXT #2c2721 / TEXT2 #6e6457 / TEXT3 #8f8577
   金 GOLD #a9741d｜金悬浮 GOLD_HOVER #bd8628｜金按下 GOLD_PRESS #8e6015
   金暗 GOLD_DIM #dcc9a4｜金底纹 GOLD_TINT #fbf2df｜墨（金底字）INK #ffffff
   成功 SUCCESS #2f9459｜危险 DANGER #c94a42｜和 DRAW #7b8894
   棋盘：木质贴图 assets/board/（light/dark 普通，sel_*/last_* 高亮，
         同木纹叠金 35% / 22%，由 tools/gen_pieces.py 生成）
   缩略棋盘（入口卡预览）纯色近似 BOARD_L #f0d9b5｜BOARD_D #b58863
   落点 DOT #5a5142｜行斑马 ROW_ALT #faf7f1
   字阶 12 / 14 / 18 / 28 / 40｜间距 8 / 16 / 24 / 32 / 48｜圆角 8 / 12 / 16
═══════════════════════════════════════════════════════════════════
 职责边界（E 只做前端）
   本文件只负责「展示 + 交互 + 动效」，不含任何规则/搜索/评估/实验逻辑：
     · 棋盘怎么画、高亮怎么画、点哪个格子 -> 纯显示
     · 走哪一步、能不能走、谁赢            -> 问接口（get_board/moves_from/
                                             make_move/suggest_move）
     · 实验数据从哪来                      -> 模拟占位，等 B 的 experiment.py
   后端已接入 dev 分支：src/game.py（GameController）+ src/engine.py（四档引擎）。
     界面只调 src/backend.py 适配层，不含任何规则实现。
═══════════════════════════════════════════════════════════════════
 环境变量 CHESSBOT_SHOT=home|board_sel|board_play|lab|black|m2m|dropdown
   仅开发期截图用，不影响正常使用。
"""
import csv
import json
import math
import os
import queue
import random
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

# ---- 规则接入层（唯一改动点，界面只调接口，不含规则实现）----
# 界面不直接 import 任何后端文件，统一走 src/backend.py 适配层：
#   ① src/game.py  GameController + src/engine.py 四档引擎（dev 分支，已就位）
#   ③ src/fake_board.py —— A 的占位（仅在后端缺失时兜底，不会参与真实对局）
# 接口契约见 docs/接口契约.md；后端按契约就位后界面零改动。
from src import backend                                    # noqa: E402
from src.backend import (get_board, moves_from, make_move,  # noqa: F401,E402
                         suggest_move, reset_board, undo_last,
                         HAS_CONTROLLER, HAS_REAL_RULES, HAS_DEMO,
                         BACKEND_NAME, play_ai_turn, summary as game_summary,
                         move_records, is_finished as game_is_finished)

# ═══════════════════════════ 设计 token ═══════════════════════════

BG = "#f5f2ec"           # 暖白页面底
SURFACE = "#ffffff"      # 卡片
SURFACE2 = "#faf7f1"     # 浮层/次级
SURFACE_HI = "#f1ebe0"   # 悬浮
SURFACE_PR = "#e7dfd1"   # 按下
BORDER = "#e6dfd2"
BORDER_HI = "#d2c8b7"
TEXT = "#2c2721"
TEXT2 = "#6e6457"
TEXT3 = "#8f8577"
GOLD = "#a9741d"
GOLD_HOVER = "#bd8628"
GOLD_PRESS = "#8e6015"
GOLD_DIM = "#dcc9a4"
GOLD_TINT = "#fbf2df"
INK = "#ffffff"          # 金底白字
SUCCESS = "#2f9459"
DANGER = "#c94a42"
DRAW = "#7b8894"
BOARD_L = "#e0d6c1"   # 缩略棋盘（入口卡预览）与 3D 模板一致
BOARD_D = "#1b2a33"
DOT = "#1fa34a"   # 落点：鲜绿高对比（旧版灰色 #5a5142）
ROW_ALT = "#faf7f1"

SZ_CAP, SZ_BODY, SZ_H3, SZ_H2, SZ_H1 = 12, 14, 18, 28, 40
SP1, SP2, SP3, SP4, SP5 = 8, 16, 24, 32, 48
R1, R2, R3 = 8, 12, 16

if sys.platform == "darwin":
    FAMILY = "PingFang SC"
elif sys.platform.startswith("win"):
    FAMILY = "Microsoft YaHei UI"
else:
    FAMILY = "Noto Sans CJK SC"


def F(size, weight="normal"):
    return (FAMILY, size, weight)


# ═══════════════════════════ 绘制小工具 ═══════════════════════════

def _hex2rgb(h):
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def _rgb2hex(r, g, b):
    return "#%02x%02x%02x" % (max(0, min(255, round(r))),
                              max(0, min(255, round(g))),
                              max(0, min(255, round(b))))


def mix(c1, c2, t):
    """c1→c2 按比例 t 混合（t=0 全 c1）。"""
    r1, g1, b1 = _hex2rgb(c1)
    r2, g2, b2 = _hex2rgb(c2)
    return _rgb2hex(r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t)


def rr_points(x1, y1, x2, y2, r, seg=6):
    """圆角矩形路径点（四角各 seg 段采样）。"""
    pts = []
    for cx, cy, a0, a1 in ((x2 - r, y1 + r, -90, 0), (x2 - r, y2 - r, 0, 90),
                           (x1 + r, y2 - r, 90, 180), (x1 + r, y1 + r, 180, 270)):
        for i in range(seg + 1):
            a = math.radians(a0 + (a1 - a0) * i / seg)
            pts.extend((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def round_rect(cv, x1, y1, x2, y2, r=R2, **kw):
    """Canvas 圆角矩形（多边形逼近；tkinter 没有原生圆角）。"""
    r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
    return cv.create_polygon(rr_points(x1, y1, x2, y2, r), **kw)


def measure(text, size, weight="normal"):
    return tkfont.Font(family=FAMILY, size=size, weight=weight).measure(text)


# ═══════════════════════════ 自绘控件 ═══════════════════════════

class Btn(tk.Canvas):
    """圆角按钮，五态：normal / hover / pressed / selected / disabled。

    variant: primary（金底墨字）/ ghost（浮层）/ outline（金描边）
    """

    def __init__(self, master, text, command=None, variant="ghost",
                 font_size=SZ_BODY, height=36, radius=R1, pad_x=18,
                 width=None, bg=BG, dark=False):
        w = width or (measure(text, font_size) + pad_x * 2)
        super().__init__(master, width=w, height=height, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.command = command
        self.variant = variant
        self.dark = dark
        self.font_size = font_size
        self.radius = radius
        self._enabled = True
        self._state = "normal"
        self._cur = self._theme("normal")
        self._job = None
        self._text = text
        self._cw, self._ch = w, height
        self.bind("<Configure>", self._on_configure)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._draw()

    def _theme(self, state):
        if not self._enabled:
            return (SURFACE2_D, TEXT3_D, BORDER_D) if self.dark \
                else (SURFACE2, TEXT3, BORDER)
        if self.dark:
            if self.variant == "outline":
                return {"normal": (SURFACE_D, GOLD, GOLD_DIM_D),
                        "hover": (GOLD_TINT_D, "#e3c27e", GOLD),
                        "press": (GOLD_TINT_D, GOLD_DIM_D, GOLD_DIM_D)}[state]
            return {"normal": (SURFACE2_D, TEXT_D, BORDER_D),
                    "hover": (SURFACE_HI_D, TEXT_D, BORDER_HI_D),
                    "press": (SURFACE_PR_D, TEXT_D, BORDER_HI_D)}[state]
        if self.variant == "primary":
            return {"normal": (GOLD, INK, GOLD),
                    "hover": (GOLD_HOVER, INK, GOLD_HOVER),
                    "press": (GOLD_PRESS, INK, GOLD_PRESS)}[state]
        if self.variant == "outline":
            return {"normal": (SURFACE, GOLD, GOLD_DIM),
                    "hover": (GOLD_TINT, GOLD_HOVER, GOLD),
                    "press": (GOLD_TINT, GOLD_PRESS, GOLD_DIM)}[state]
        return {"normal": (SURFACE2, TEXT, BORDER),
                "hover": (SURFACE_HI, TEXT, BORDER_HI),
                "press": (SURFACE_PR, TEXT, BORDER_HI)}[state]

    def _on_configure(self, ev):
        if (ev.width, ev.height) != (self._cw, self._ch):
            self._cw, self._ch = ev.width, ev.height
            self._draw()

    def _draw(self):
        self.delete("all")
        fill, fg, border = self._cur
        round_rect(self, 1, 1, self._cw - 1, self._ch - 1, self.radius,
                   fill=fill, outline=border, width=1)
        self.create_text(self._cw / 2, self._ch / 2, text=self._text,
                         fill=fg, font=F(self.font_size))

    def _animate_to(self, target):
        if target == self._state:
            return
        self._state = target
        goal = self._theme(target)
        start = self._cur
        if self._job:
            self.after_cancel(self._job)

        def step(i):
            if i > 6:
                self._cur = goal
                self._draw()
                return
            t = i / 6
            self._cur = tuple(mix(start[k], goal[k], t) for k in range(3))
            self._draw()
            self._job = self.after(15, lambda: step(i + 1))
        step(1)

    def _on_enter(self, _):
        if self._enabled:
            self._animate_to("hover")

    def _on_leave(self, _):
        if self._enabled:
            self._animate_to("normal")

    def _on_press(self, _):
        if self._enabled:
            self._animate_to("press")

    def _on_release(self, _):
        if not self._enabled:
            return
        inside = (0 <= self.winfo_pointerx() - self.winfo_rootx() < self._cw and
                  0 <= self.winfo_pointery() - self.winfo_rooty() < self._ch)
        self._animate_to("hover" if inside else "normal")
        if inside and self.command:
            self.command()

    def set_enabled(self, flag):
        self._enabled = flag
        self.configure(cursor="hand2" if flag else "arrow")
        self._state = "normal"
        self._cur = self._theme("normal")
        self._draw()

    def set_selected(self, flag):
        self._state = "press" if flag else "normal"
        self._cur = self._theme(self._state)
        self._draw()

    def set_text(self, text):
        self._text = text
        self._draw()


class Select(tk.Canvas):
    """自绘下拉框：圆角输入区 + 自管弹出列表（无原生外观）。"""

    def __init__(self, master, values, variable, width=150, height=36,
                 font_size=SZ_BODY, bg=BG):
        super().__init__(master, width=width, height=height, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.values = list(values)
        self.var = variable
        self._cw, self._ch = width, height
        self._chover = False
        self._popup = None
        self._pending = None
        self._font_size = font_size
        self.enabled = True          # 悬停态判定需要（与 CheckRow 保持一致）
        self.bind("<Button-1>", lambda e: self._toggle())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<Destroy>", lambda e: self._close())
        self._draw()

    def _draw(self):
        self.delete("all")
        fill = SURFACE_HI if (self._chover or self._popup) else SURFACE2
        border = GOLD_DIM if (self._chover or self._popup) else BORDER
        round_rect(self, 1, 1, self._cw - 1, self._ch - 1, R1,
                   fill=fill, outline=border, width=1)
        self.create_text(12, self._ch / 2, text=self.var.get(), anchor="w",
                         fill=TEXT, font=F(self._font_size))
        cx, cy = self._cw - 16, self._ch / 2
        self.create_line(cx - 4, cy - 2, cx, cy + 2, cx + 4, cy - 2,
                         fill=TEXT2, width=1.5, capstyle="round",
                         joinstyle="round")

    def _set_hover(self, flag):
        if not self.enabled:
            return
        self._chover = flag
        self._draw()

    def _toggle(self):
        if self._popup:
            self._close()
        else:
            self._open()

    def _open(self):
        """弹层画在主窗口内部（place 悬浮），不用 Toplevel ——
        Tk 9 在 macOS 上 overrideredirect 窗口不渲染，这条路最稳。"""
        win = self.winfo_toplevel()
        box = tk.Frame(win, bg=BORDER, highlightthickness=0)
        inner = tk.Frame(box, bg=SURFACE2)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        for v in self.values:
            lab = tk.Label(inner, text=v, bg=SURFACE2,
                           fg=GOLD if v == self.var.get() else TEXT,
                           font=F(SZ_BODY), anchor="w", padx=12)
            lab.pack(fill="x", ipady=6)
            lab.bind("<Enter>", lambda e, w=lab: w.configure(bg=SURFACE_HI))
            lab.bind("<Leave>", lambda e, w=lab: w.configure(bg=SURFACE2))
            # 按下只记录，抬起才真正选择：避免按下即销毁弹层，
            # 导致随后的"抬起"事件落到已销毁的控件上（bad window path name）。
            lab.bind("<Button-1>", lambda e, val=v: setattr(self, "_pending", val))
            lab.bind("<ButtonRelease-1>",
                     lambda e, val=v: self._choose(val) if getattr(self, "_pending", None) == val
                     else self._close())
        inner.update_idletasks()
        x = self.winfo_rootx() - win.winfo_rootx()
        y = self.winfo_rooty() - win.winfo_rooty() + self._ch + 4
        box.place(x=x, y=y, width=self._cw,
                  height=inner.winfo_reqheight() + 2)
        box.lift()
        self._popup = box
        _OPEN_POPUPS.append(box)
        # 30ms 后再挂全局点击（避免开弹层这一下自己把自己关掉）
        self.after(30, lambda: self._arm(win))

    def _arm(self, win):
        if not self._popup:
            return
        self._click_bind = win.bind("<Button-1>", self._on_any_click, add="+")
        self._esc_bind = win.bind("<Escape>", lambda e: self._close(), add="+")

    def _on_any_click(self, _):
        # 点在弹层选项上时不要立刻关（抬起时再由 _choose 处理）
        if getattr(self, "_pending", None) is not None:
            return
        self._close()

    def _choose(self, val):
        self.var.set(val)
        self._pending = None
        self._close()

    def _close(self):
        win = self.winfo_toplevel()
        for attr in ("_click_bind", "_esc_bind"):
            fid = getattr(self, attr, None)
            if fid:
                try:
                    win.unbind("<Button-1>", fid)
                except Exception:
                    pass
                setattr(self, attr, None)
        if self._popup:
            try:
                self._popup.destroy()
            except Exception:
                pass
            self._popup = None
        try:
            if self.winfo_exists():
                self._draw()
        except Exception:
            pass


class CheckRow(tk.Canvas):
    """自绘勾选行：圆角勾选框 + 主文字 + 右侧说明。"""

    def __init__(self, master, text, desc, variable, width=280, height=30,
                 bg=SURFACE, enabled=True):
        super().__init__(master, width=width, height=height, bg=bg,
                         highlightthickness=0, bd=0,
                         cursor="hand2" if enabled else "arrow")
        self.enabled = enabled
        self.var = variable
        self._cw, self._ch = width, height
        self._chover = False
        self._text, self._desc = text, desc
        self.bind("<Configure>", self._on_configure)
        self.bind("<Button-1>", self._toggle)
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self._draw()

    def _on_configure(self, ev):
        self._cw, self._ch = ev.width, ev.height
        self._draw()

    def _set_hover(self, flag):
        if not self.enabled:
            return
        self._chover = flag
        self._draw()

    def _toggle(self, _event=None):
        if not self.enabled:
            return
        self.var.set(not self.var.get())
        self._draw()

    def sync(self):
        self._draw()

    def _draw(self):
        self.delete("all")
        cy = self._ch / 2
        on = self.var.get()
        box, x1 = 16, 2
        y1 = cy - box / 2
        if on:
            round_rect(self, x1, y1, x1 + box, y1 + box, 4,
                       fill=GOLD, outline=GOLD, width=1)
            self.create_line(x1 + 4, cy, x1 + 7, cy + 3.5, x1 + 12.5, y1 + 4,
                             fill=INK, width=2, capstyle="round",
                             joinstyle="round")
        else:
            round_rect(self, x1, y1, x1 + box, y1 + box, 4, fill=SURFACE,
                       outline=BORDER_HI if self._chover else BORDER, width=1)
        self.create_text(x1 + box + 10, cy, text=self._text, anchor="w",
                         fill=TEXT, font=F(SZ_BODY))
        self.create_text(self._cw - 4, cy, text=self._desc, anchor="e",
                         fill=TEXT3, font=F(SZ_CAP))


class Stepper(tk.Canvas):
    """自绘步进器：[−] 数值 [+]。"""

    def __init__(self, master, value, min_v, max_v, width=128, height=36,
                 step=1, bg=SURFACE, on_change=None):
        super().__init__(master, width=width, height=height, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._cw, self._ch = width, height
        self.value = value
        self.min_v, self.max_v, self.step = min_v, max_v, step
        self.on_change = on_change
        self._chover = {"minus": False, "plus": False}
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self._set_hover(None))
        self._draw()

    def _zone(self, x):
        return "minus" if x < self._ch else ("plus" if x > self._cw - self._ch else "")

    def _set_hover(self, zone):
        changed = False
        for k in self._chover:
            flag = (k == zone)
            if self._chover[k] != flag:
                self._chover[k] = flag
                changed = True
        if changed:
            self._draw()

    def _motion(self, e):
        self._set_hover(self._zone(e.x))

    def _click(self, e):
        z = self._zone(e.x)
        if z == "minus":
            self._set(self.value - self.step)
        elif z == "plus":
            self._set(self.value + self.step)

    def _set(self, v):
        self.value = max(self.min_v, min(self.max_v, v))
        self._draw()
        if self.on_change:
            self.on_change(self.value)

    def set(self, v):
        self.value = max(self.min_v, min(self.max_v, v))
        self._draw()

    def _draw(self):
        self.delete("all")
        round_rect(self, 1, 1, self._cw - 1, self._ch - 1, R1, fill=SURFACE2,
                   outline=BORDER, width=1)
        cy = self._ch / 2
        for zone, cx in (("minus", self._ch / 2), ("plus", self._cw - self._ch / 2)):
            col = TEXT if self._chover[zone] else TEXT2
            self.create_line(cx - 5, cy, cx + 5, cy, fill=col, width=2,
                             capstyle="round")
            if zone == "plus":
                self.create_line(cx, cy - 5, cx, cy + 5, fill=col, width=2,
                                 capstyle="round")
        self.create_text(self._cw / 2, cy, text=str(self.value), fill=TEXT,
                         font=F(SZ_BODY, "bold"))


class Stat(tk.Canvas):
    """数字卡片：大数字 + 小标签；数值变化时滚动过渡（~300ms）。"""

    def __init__(self, master, label, color, bg=SURFACE, height=80):
        super().__init__(master, width=10, height=height, bg=bg,
                         highlightthickness=0, bd=0)
        self._label, self._color = label, color
        self.value = 0
        self._shown = 0
        self._job = None
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def set(self, v):
        if v == self.value:
            return
        self.value = v
        if self._job:
            self.after_cancel(self._job)
        start = self._shown
        steps = 10

        def run(i):
            self._shown = start + (v - start) * (i / steps)
            self._draw()
            if i < steps:
                self._job = self.after(30, lambda: run(i + 1))
            else:
                self._shown = v
                self._draw()
        run(1)

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 40)
        h = max(self.winfo_height(), 20)
        round_rect(self, 1, 1, w - 1, h - 1, R1, fill=SURFACE2,
                   outline=BORDER, width=1)
        self.create_text(w / 2, h / 2 - 9, text=str(round(self._shown)),
                         fill=self._color, font=F(SZ_H2, "bold"))
        self.create_text(w / 2, h - 15, text=self._label, fill=TEXT3,
                         font=F(SZ_CAP))


class Bar(tk.Canvas):
    """平滑进度条（圆角轨道 + 金色填充，增长有 180ms 动画）。"""

    def __init__(self, master, bg=SURFACE, height=10):
        super().__init__(master, width=10, height=height, bg=bg,
                         highlightthickness=0, bd=0)
        self.maximum = 1
        self._shown = 0.0
        self._job = None
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def config_range(self, maximum, value=0):
        self.maximum = max(1, maximum)
        self._shown = float(value)
        self._draw()

    def step_to(self, value):
        start = self._shown
        span = value - start
        if self._job:
            self.after_cancel(self._job)

        def run(i):
            self._shown = start + span * (i / 12)
            self._draw()
            if i < 12:
                self._job = self.after(15, lambda: run(i + 1))
        run(1)

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 20)
        h = max(self.winfo_height(), 6)
        round_rect(self, 0, 0, w, h, h / 2,
                   fill=mix(SURFACE, BORDER, 0.8), outline="")
        frac = 0 if not self.maximum else min(1.0, self._shown / self.maximum)
        fw = (w - 2) * frac
        if fw > 3:
            round_rect(self, 1, 1, fw + 1, h - 1, (h - 2) / 2, fill=GOLD,
                       outline="")


class Card(tk.Canvas):
    """圆角卡片：表面色 + 1px 边框；内容放 self.body（Frame）。

    三种尺寸模式：
      · height=数字        —— 固定高度
      · autosize=True      —— 高度跟随内容（表单卡）
      · 都不传             —— 由布局拉伸（pack fill/expand）
    """

    def __init__(self, master, pad=SP2, radius=R3, fill=SURFACE,
                 border=BORDER, bg=BG, height=None, autosize=False, **kw):
        super().__init__(master, bg=bg, highlightthickness=0, bd=0, **kw)
        if height:
            self.configure(height=height)
        self.pad, self.radius = pad, radius
        self.fill, self.border_color = fill, border
        self.autosize = autosize
        self.body = tk.Frame(self, bg=fill)
        self._cwin = self.create_window(pad, pad, window=self.body, anchor="nw")
        self._rect = None
        if autosize:
            self.body.bind("<Configure>", self._fit)
        self.bind("<Configure>", self._redraw)

    def _fit(self, _=None):
        need = self.body.winfo_reqheight() + 2 * self.pad
        if abs(self.winfo_reqheight() - need) > 2:
            self.configure(height=need)

    def _redraw(self, _=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            return
        if self._rect:
            self.delete(self._rect)
        self._rect = round_rect(self, 1, 1, w - 1, h - 1, self.radius,
                                fill=self.fill, outline=self.border_color,
                                width=1)
        self.tag_lower(self._rect)
        wh = self.body.winfo_reqheight() if self.autosize else h - 2 * self.pad
        self.itemconfigure(self._cwin, width=max(1, w - 2 * self.pad),
                           height=max(1, wh))


class EntryCard(tk.Canvas):
    """启动页入口卡片：线稿图标 + 标题 + 说明 + 缩略预览 + 箭头，悬浮金边。"""

    def __init__(self, master, title, desc, icon, command, height=216,
                 preview=None):
        super().__init__(master, bg=BG, highlightthickness=0, bd=0,
                         cursor="hand2", height=height)
        self._title, self._desc, self._icon = title, desc, icon
        self._preview = preview
        self.command = command
        self._t = 0.0
        self._job = None
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._chover_on(True))
        self.bind("<Leave>", lambda e: self._chover_on(False))
        self.bind("<Button-1>", lambda e: command())

    def _chover_on(self, flag):
        goal, start, steps = (1.0 if flag else 0.0), self._t, 6
        if self._job:
            self.after_cancel(self._job)

        def run(i):
            self._t = start + (goal - start) * (i / steps)
            self._draw()
            if i < steps:
                self._job = self.after(15, lambda: run(i + 1))
        run(1)

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10:
            return
        round_rect(self, 1, 1, w - 1, h - 1, R3,
                   fill=mix(SURFACE, SURFACE2, self._t),
                   outline=mix(BORDER, GOLD, self._t), width=1)
        col = mix(GOLD, GOLD_HOVER, self._t)
        self._draw_icon(SP3, SP3, col)
        self.create_text(SP3, SP3 + 48, text=self._title, anchor="nw",
                         fill=TEXT, font=F(SZ_H3, "bold"))
        self.create_text(SP3, SP3 + 82, text=self._desc, anchor="nw",
                         fill=TEXT2, font=F(SZ_CAP),
                         width=w - SP3 * 2 - 8, justify="left")
        self.create_text(w - SP3, h - SP2, text="→", anchor="se",
                         fill=mix(TEXT3, GOLD, self._t), font=F(SZ_H3))
        if self._preview:
            self._draw_preview(w - 116, h - 104, 96, 76, col)

    def _draw_preview(self, x, y, w, h, col):
        """卡片右下角的迷你产品预览（纯几何绘制）。"""
        kind = self._preview
        faint = mix(SURFACE, BORDER_HI, 0.6)
        if kind == "h2m":                      # 迷你棋盘 + 对位的两枚子
            cell = 13
            for r in range(4):
                for c in range(4):
                    fill = mix(SURFACE, BOARD_L, 0.85) if (r + c) % 2 == 0 \
                        else mix(SURFACE, BOARD_D, 0.55)
                    self.create_rectangle(x + c * cell, y + r * cell,
                                          x + (c + 1) * cell,
                                          y + (r + 1) * cell,
                                          fill=fill, outline="")
            self.create_oval(x + 13 - 4, y + 26 - 4, x + 13 + 4, y + 26 + 4,
                             fill=mix(SURFACE, TEXT, 0.85), outline="")
            self.create_oval(x + 39 - 4, y + 13 - 4, x + 39 + 4, y + 13 + 4,
                             fill=mix(SURFACE, TEXT, 0.25), outline="")
            self.create_line(x + 56, y + 20, x + 78, y + 20, fill=col,
                             width=1.4, arrow=tk.LAST, arrowshape=(8, 9, 4))
        elif kind == "m2m":                    # 两台机器 + 双向箭头
            for i in range(2):
                bx = x + i * 56
                round_rect(self, bx, y + 8, bx + 30, y + 30, 4,
                           fill=mix(SURFACE, BORDER_HI, 0.45),
                           outline=faint, width=1)
                self.create_line(bx + 8, y + 34, bx + 22, y + 34,
                                 fill=faint, width=1.4, capstyle="round")
            self.create_line(x + 34, y + 16, x + 50, y + 16, fill=col,
                             width=1.4, arrow=tk.LAST, arrowshape=(8, 9, 4))
            self.create_line(x + 50, y + 26, x + 34, y + 26, fill=col,
                             width=1.4, arrow=tk.LAST, arrowshape=(8, 9, 4))
        else:                                  # lab：柱状图 + 上升折线
            base = y + h - 8
            for i in range(5):
                bh = 8 + i * 7
                bx = x + i * 14
                fill = col if i == 4 else mix(SURFACE, col, 0.32)
                round_rect(self, bx, base - bh, bx + 7, base, 2,
                           fill=fill, outline="")
            pts = [(x + 3, base - 12), (x + 24, base - 22),
                   (x + 45, base - 34), (x + 66, base - 50)]
            for i in range(len(pts) - 1):
                self.create_line(*pts[i], *pts[i + 1], fill=col, width=1.5,
                                 capstyle="round")
            self.create_oval(pts[-1][0] - 3, pts[-1][1] - 3,
                             pts[-1][0] + 3, pts[-1][1] + 3, fill=col,
                             outline="")

    def _draw_icon(self, x, y, col):
        lw = 1.6
        if self._icon == "h2m":            # 人对机
            self.create_oval(x + 2, y + 2, x + 12, y + 12, outline=col,
                             width=lw)
            self.create_arc(x - 2, y + 12, x + 16, y + 28, start=0, extent=180,
                            style="arc", outline=col, width=lw)
            round_rect(self, x + 20, y + 6, x + 40, y + 24, 3, outline=col,
                       width=lw, fill="")
            self.create_line(x + 26, y + 28, x + 34, y + 28, fill=col,
                             width=lw, capstyle="round")
        elif self._icon == "m2m":          # 机对机
            round_rect(self, x, y + 6, x + 18, y + 22, 3, outline=col,
                       width=lw, fill="")
            round_rect(self, x + 22, y + 6, x + 40, y + 22, 3, outline=col,
                       width=lw, fill="")
            self.create_line(x + 10, y + 26, x + 14, y + 30, x + 10, y + 34,
                             fill=col, width=lw, capstyle="round")
            self.create_line(x + 30, y + 26, x + 26, y + 30, x + 30, y + 34,
                             fill=col, width=lw, capstyle="round")
        else:                               # 数据
            for i, bh in enumerate((10, 18, 26)):
                bx = x + 4 + i * 12
                self.create_line(bx, y + 30 - bh, bx, y + 30, fill=col,
                                 width=3, capstyle="round")


# ═══════════════════════════ 页面基类 ═══════════════════════════

_OPEN_POPUPS = []
_ACTIVE_PAGE = None          # 当前显示的页面（快捷键按它派发）


def _install_keys(app):
    """全局快捷键（只装一次）：
       Esc 返回首页 · Ctrl+N 新开一局 · Ctrl+Z 悔棋 · Space 提示"""
    if getattr(app, "_keys_installed", False):
        return
    app._keys_installed = True

    def esc(_):
        if _ACTIVE_PAGE is not None and _ACTIVE_PAGE is not app.pages.get("home"):
            _close_popups()
            goto(app, "home")

    def ctrl_n(e):
        if e.state & 0x4 and _ACTIVE_PAGE is not None \
                and hasattr(_ACTIVE_PAGE, "_new_game"):
            _ACTIVE_PAGE._new_game()

    def ctrl_z(e):
        if e.state & 0x4 and _ACTIVE_PAGE is not None \
                and hasattr(_ACTIVE_PAGE, "_undo"):
            _ACTIVE_PAGE._undo()

    def space(_):
        if _ACTIVE_PAGE is not None and hasattr(_ACTIVE_PAGE, "_hint"):
            _ACTIVE_PAGE._hint()

    app.bind_all("<KeyPress-Escape>", esc)
    app.bind_all("<KeyPress-n>", ctrl_n)
    app.bind_all("<KeyPress-z>", ctrl_z)
    app.bind_all("<KeyPress-space>", space)


def _close_popups():
    for box in list(_OPEN_POPUPS):
        try:
            box.destroy()
        except Exception:
            pass
    _OPEN_POPUPS.clear()


def goto(app, name):
    """切页 + 目标页淡入（约 160ms 黑幕退场）。"""
    global _ACTIVE_PAGE
    _close_popups()
    page = app.pages.get(name)
    _ACTIVE_PAGE = page
    app.show(name)
    if page is not None:
        page.on_shown()


class BasePage(tk.Frame):
    title = ""
    has_back = True

    def __init__(self, master, app, dark=False):
        self._bg = BG_D if dark else BG
        super().__init__(master, bg=self._bg)
        self.app = app
        _setup_style()
        _install_keys(app)

        if self.has_back or self.title:
            bar = tk.Frame(self, bg=self._bg)
            bar.pack(fill="x", padx=SP4, pady=(SP2, 0))
            if self.has_back:
                Btn(bar, "← 返回", variant="ghost", font_size=SZ_BODY,
                    height=32, pad_x=14, bg=self._bg, dark=dark,
                    command=self._go_back).pack(side="left")
            tk.Label(bar, text=self.title, bg=self._bg,
                     fg=(TEXT_D if dark else TEXT),
                     font=F(SZ_H3, "bold")).pack(side="left", padx=SP2)
            tk.Frame(bar, bg=(BORDER_D if dark else BORDER), height=1).pack(
                side="left", fill="x", expand=True, padx=SP2)

        self.body = tk.Frame(self, bg=self._bg)
        self.body.pack(fill="both", expand=True, padx=SP4,
                       pady=(SP3 if not self.has_back else SP2, SP3))

    def _go_back(self):
        goto(self.app, "home")

    def on_shown(self):
        """页面切换后的收尾。

        旧实现在这里盖一层 stipple 点阵遮罩做淡入，但 macOS Tk 生成
        点阵位图极慢（每步数百毫秒），遮罩一旦残留就会永久挡住整页，
        表现为"所有点击都没反应"。现在直接去掉，切换即时且绝无遮挡。
        """
        # 若历史残留（异常路径），确保清干净
        old = getattr(self, "_overlay", None)
        if old is not None:
            try:
                old.destroy()
            except Exception:
                pass
            self._overlay = None
        try:
            self.focus_set()
        except Exception:
            pass


def _setup_style():
    style = ttk.Style()
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure(".", background=BG, foreground=TEXT,
                    fieldbackground=SURFACE, bordercolor=BORDER,
                    lightcolor=SURFACE, darkcolor=SURFACE, font=F(SZ_BODY))
    style.configure("TEntry", fieldbackground=SURFACE2, foreground=TEXT,
                    insertcolor=TEXT, bordercolor=BORDER, padding=6)
    style.map("TEntry", bordercolor=[("focus", GOLD_DIM)])
    style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE,
                    foreground=TEXT, rowheight=28, bordercolor=BORDER,
                    font=F(SZ_CAP))
    style.configure("Treeview.Heading", background=SURFACE2, foreground=TEXT2,
                    font=F(SZ_CAP, "bold"), relief="flat", padding=4)
    style.map("Treeview", background=[("selected", SURFACE_PR)],
              foreground=[("selected", TEXT)])
    style.configure("TScrollbar", background=SURFACE_HI, troughcolor=SURFACE,
                    bordercolor=SURFACE, arrowcolor=TEXT2)
    for orient in ("Vertical", "Horizontal"):
        style.configure(f"{orient}.TScrollbar", background=SURFACE_HI,
                        troughcolor=SURFACE, bordercolor=SURFACE,
                        arrowcolor=TEXT2, arrowsize=10)


# ═══════════════════════════ 规则适配（两行封顶） ═══════════════════════════

def rules_reset(cfg=None):
    """复位开局（通过 backend 适配层，界面不含规则）。"""
    try:
        backend.new_game(cfg or {})
        return True
    except Exception:
        return False


def rules_undo(n):
    """悔棋（通过 backend 适配层）。"""
    try:
        return bool(backend.undo(n))
    except Exception:
        return False


def _sqname(row, col):
    return chr(97 + col) + str(8 - row)


def _rc(square):
    return 8 - int(square[1]), ord(square[0]) - 97


# ═══════════════════════════ 启动页 ═══════════════════════════

LEVEL_CODE = {"简单": "L1", "中等": "L2", "困难": "L3", "自创": "CUSTOM"}
# 注意：下拉里存的是显示文案，会原样传给 backend.new_game → normalize_level。
# 以前写成 "MCTS 自创"（带空格），engine 的别名表只有 "自创"/"MCTS自创"，
# 结果选这一项开局直接抛 EngineError、棋盘全空。


class HomePage(BasePage):
    title = ""
    has_back = False

    def __init__(self, master, app):
        super().__init__(master, app)
        self._build()
        self._maybe_demo()

    def _build(self):
        # ── 背景装饰层（最底层，不吃鼠标事件）──
        self._decor = tk.Canvas(self.body, bg=BG, highlightthickness=0)
        self._decor.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._decor.bind("<Configure>", lambda e: self._draw_decor())
        self._hero_img = None
        try:
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            self._hero_img = tk.PhotoImage(
                file=os.path.join(root, "assets", "hero", "king_gold_md.png"))
        except Exception:
            self._hero_img = None

        # ── 品牌区（左文右视觉锚点）──
        hero = tk.Frame(self.body, bg=BG)
        hero.pack(fill="x")
        hleft = tk.Frame(hero, bg=BG)
        hleft.pack(side="left", fill="x", expand=True)
        tk.Label(hleft, text="AI CHESS BOT", bg=BG, fg=TEXT,
                 font=F(SZ_H1, "bold")).pack(anchor="w")
        row = tk.Frame(hleft, bg=BG)
        row.pack(fill="x", pady=(2, SP2))
        tk.Label(row, text="Think Deeper, Play Smarter.", bg=BG, fg=TEXT2,
                 font=F(SZ_BODY)).pack(side="left")
        tk.Label(row, text="课程小组作业 · 三档 AI 对弈与实验平台", bg=BG,
                 fg=TEXT3, font=F(SZ_CAP)).pack(side="right")
        tk.Frame(hleft, bg=BORDER, height=1).pack(fill="x")
        self._hero_art = tk.Canvas(hero, width=322, height=180, bg=BG,
                                   highlightthickness=0)
        self._hero_art.pack(side="right")
        self._hero_art.bind("<Configure>",
                             lambda e: self._draw_hero_art())

        # ── 双栏入口区（草图：左=人机大卡含设置，右=机机/实验两卡）──
        # 背景图（入口卡专用）
        self._card_imgs = {}
        cdir = os.path.join(root, "assets", "cards")
        for key, fname in (("human_lg", "human_lg.png"),
                           ("machine_sm", "machine_sm.png"),
                           ("lab_sm", "lab_sm.png")):
            try:
                self._card_imgs[key] = tk.PhotoImage(
                    file=os.path.join(cdir, fname))
            except Exception:
                self._card_imgs[key] = None

        mid = tk.Frame(self.body, bg=BG)
        mid.pack(fill="both", expand=True)
        tk.Frame(mid, bg=BG, height=SP2).pack(fill="both", expand=True)
        cols = tk.Frame(mid, bg=BG)
        cols.pack(fill="x", pady=(SP3, 0))

        # 左栏：人机对战大卡（标题 + 说明 + 难度/执方 + 开始对局）
        left = tk.Frame(cols, bg=BG, width=580, height=300)
        left.pack(side="left", fill="y", padx=(0, SP2))
        left.pack_propagate(False)
        big = tk.Canvas(left, width=580, height=300, bg=SURFACE,
                        highlightthickness=1, highlightbackground=BORDER,
                        bd=0, cursor="hand2")
        big.pack(fill="y")
        self._big_card = big
        big.bind("<Button-1>", lambda e: self._enter("human"))
        if self._card_imgs.get("human_lg"):
            big.create_image(0, 0, image=self._card_imgs["human_lg"],
                             anchor="nw")
        big.create_text(SP3 + 4, SP3 + 6, text="人机对战", anchor="nw",
                        fill=TEXT, font=F(SZ_H2, "bold"))
        big.create_text(SP3 + 4, SP3 + 46,
                        text="与电脑对弈一局 · 三档难度 + v3 自创算法 · 可选执方",
                        anchor="nw", fill=TEXT2, font=F(SZ_BODY))

        # 大卡内嵌控件（难度 / 执方 / 开始）
        inner = tk.Frame(big, bg=SURFACE)
        big.create_window(SP3 + 4, SP3 + 92, window=inner, anchor="nw")
        row1 = tk.Frame(inner, bg=SURFACE)
        row1.pack(fill="x")
        tk.Label(row1, text="难度", bg=SURFACE, fg=TEXT3,
                 font=F(SZ_CAP), width=4, anchor="w").pack(side="left")
        self.level_var = tk.StringVar(value="中等")
        self._level_select = Select(row1, list(LEVEL_CODE), self.level_var,
                                    width=132, bg=SURFACE)
        self._level_select.pack(side="left", padx=(SP1, SP3))
        tk.Label(row1, text="执方", bg=SURFACE, fg=TEXT3,
                 font=F(SZ_CAP), width=4, anchor="w").pack(side="left")
        self.side_var = tk.StringVar(value="我执白")
        self._side_select = Select(row1, ["我执白", "我执黑"], self.side_var,
                                   width=110, bg=SURFACE)
        self._side_select.pack(side="left", padx=(SP1, 0))
        row2 = tk.Frame(inner, bg=SURFACE)
        row2.pack(fill="x", pady=(SP2, 0))
        self._btn_start_big = Btn(row2, "开始对局  →", variant="primary",
                                  font_size=SZ_H3, height=46, pad_x=30,
                                  bg=SURFACE,
                                  command=lambda: self._enter("human"))
        self._btn_start_big.pack(side="left")

        # 右栏：机机对战（上）+ 实验面板（下）
        right = tk.Frame(cols, bg=BG, width=370, height=296)
        right.pack(side="left", fill="y")
        right.pack_propagate(False)

        def small_card(parent, img_key, title, desc, key, icon):
            c = tk.Canvas(parent, width=370, height=148, bg=SURFACE,
                          highlightthickness=1, highlightbackground=BORDER,
                          bd=0, cursor="hand2")
            c.pack(fill="y")
            if self._card_imgs.get(img_key):
                c.create_image(0, 0, image=self._card_imgs[img_key], anchor="nw")
            # 线稿图标（放大）
            col = GOLD
            c.create_text(SP3 + 6, SP3 + 6, text=icon, anchor="nw",
                          fill=col, font=F(SZ_H2, "bold"))
            c.create_text(SP3 + 50, SP3 + 8, text=title, anchor="nw",
                          fill=TEXT, font=F(SZ_H3, "bold"))
            c.create_text(SP3 + 50, SP3 + 40, text=desc, anchor="nw",
                          fill=TEXT2, font=F(SZ_CAP),
                          width=250, justify="left")
            c.create_text(348, 126, text="→", anchor="se", fill=GOLD,
                          font=F(SZ_H3))
            c.bind("<Button-1>", lambda e: self._enter(key))
            c.bind("<Enter>", lambda e: c.configure(
                highlightbackground=GOLD, highlightthickness=2))
            c.bind("<Leave>", lambda e: c.configure(
                highlightbackground=BORDER, highlightthickness=1))
            return c

        small_card(right, "machine_sm", "机机对战",
                   "两台 AI 对下，围观全局。", "machine", "♞")
        tk.Frame(right, bg=BG, height=SP1).pack(fill="x")
        small_card(right, "lab_sm", "实验面板",
                   "G1–G5 批量跑，实时进度与胜率。", "lab", "▥")

        tk.Frame(mid, bg=BG, height=SP2).pack(fill="both", expand=True)

        # ── 页脚（显示当前接的后端，方便联调时确认）──
        tk.Label(self.body, text=f"课程项目 · 2026 · AI Chess Bot · 后端：{BACKEND_NAME}",
                 bg=BG, fg=TEXT3, font=F(SZ_CAP)).pack(side="bottom", pady=(SP2, 0))

    def _draw_decor(self):
        """克制的背景纹理：淡棋盘格 + 大圆弧 + hero 金王。"""
        cv = self._decor
        cv.delete("all")
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 10:
            return
        # 左下角大圆弧（极淡，只做空间纵深）
        cv.create_oval(-260, h - 120, 260, h + 400, outline=mix(BG, GOLD, 0.22),
                       width=1)
        cv.create_oval(-150, h - 30, 320, h + 440, outline=mix(BG, GOLD, 0.12),
                       width=1)
    def _draw_hero_art(self):
        """hero 右侧视觉锚点：淡棋盘纹理 + 金色大王 + 说明。"""
        cv = self._hero_art
        cv.delete("all")
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 10:
            return
        # 右侧细线网格纹理（与勋章同一水平中心）
        cell = 15
        ox = w - 6 * cell - 2
        oy = (h - 6 * cell) / 2
        line = mix(BG, BORDER_HI, 0.85)
        for c in range(7):
            cv.create_line(ox + c * cell, oy, ox + c * cell,
                           oy + 6 * cell, fill=line, width=1)
        for r in range(7):
            cv.create_line(ox, oy + r * cell, ox + 6 * cell,
                           oy + r * cell, fill=line, width=1)
        if self._hero_img is not None:
            # 勋章：光环与棋子共享同一个几何中心 (cx, cy)
            cx, cy = 85, h / 2
            cv.create_oval(cx - 88, cy - 88, cx + 88, cy + 88,
                           outline=mix(BG, GOLD, 0.40), width=1)
            cv.create_oval(cx - 78, cy - 78, cx + 78, cy + 78,
                           outline=mix(BG, GOLD, 0.20), width=1)
            cv.create_image(cx, cy, image=self._hero_img)
            tx = cx + 100
            cv.create_text(tx, cy - 20, text="CUSTOM", fill=GOLD,
                           font=F(SZ_BODY, "bold"))
            cv.create_text(tx, cy + 2, text="自创引擎", fill=TEXT2,
                           font=F(SZ_CAP))
            cv.create_text(tx, cy + 20, text="增强 Alpha-Beta 搜索", fill=TEXT3,
                           font=F(SZ_CAP))

    def _enter(self, key):
        board = self.app.pages["board"]
        if key == "human":
            board.start_new({"mode": "h2m",
                             "level": self.level_var.get(),
                             "human_white": self.side_var.get() == "我执白"})
            goto(self.app, "board")
        elif key == "machine":
            board.start_new({"mode": "m2m", "white": "L3", "black": "CUSTOM"})
            goto(self.app, "board")
        else:
            goto(self.app, "lab")

    def _maybe_demo(self):
        shot = os.environ.get("CHESSBOT_SHOT")
        if not shot:
            return
        self.after(80, lambda: self.app.geometry("+0+0"))
        self.after(90, lambda: self.app.attributes("-topmost", True))
        if shot.startswith("board"):
            self.after(300, lambda: (goto(self.app, "board"),
                                     self.app.pages["board"].debug_setup(shot)))
        elif shot == "lab":
            self.after(300, lambda: (goto(self.app, "lab"),
                                     self.app.pages["lab"].debug_run()))
        elif shot == "dropdown":
            self.after(900, self._level_select._open)
        elif shot == "black":          # 执黑视角（棋盘翻转）
            self.after(300, lambda: (self.app.pages["board"].start_new(
                {"mode": "h2m", "level": "困难", "human_white": False}),
                goto(self.app, "board")))
        elif shot == "m2m":
            self.after(300, lambda: (self.app.pages["board"].start_new(
                {"mode": "m2m", "white": "L3", "black": "CUSTOM"}),
                goto(self.app, "board")))


# ═══════════════════════════ 对局页 ═══════════════════════════

# 棋子展示顺序用（被吃托盘里大子排前面）；不参与任何对局判断
VAL = {"P": 1, "N": 3, "B": 3, "R": 5, "Q": 9, "K": 100}
INIT_COUNT = {"wP": 8, "wN": 2, "wB": 2, "wR": 2, "wQ": 1, "wK": 1,
              "bP": 8, "bN": 2, "bB": 2, "bR": 2, "bQ": 1, "bK": 1}

# ── 3D 模板棋盘（ChessMind-Frontend 风格，几何由 tools/gen_board3d.py 导出）──
TPL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "assets", "tpl")
R3D_DIR = os.path.join(os.path.dirname(TPL_DIR), "r3d")
CANVAS_W, CANVAS_H = 632, 449          # 兜底值（实际从 geometry.json 读）
STAGE_BG = "#12171c"                   # 棋盘所在的深色台面

# ── 对局页深色主题（右侧面板与台面统一，参考模板暗色 UI）──
BG_D = "#0d1117"
SURFACE_D = "#151d26"
SURFACE2_D = "#1b2530"
SURFACE_HI_D = "#223140"
SURFACE_PR_D = "#10161d"
BORDER_D = "#2a3644"
BORDER_HI_D = "#3d4f63"
TEXT_D = "#e8eef4"
TEXT2_D = "#9db0c0"
TEXT3_D = "#5d6f80"
ROW_ALT_D = "#182029"
GOLD_TINT_D = "#3a3223"
GOLD_DIM_D = "#8a7546"
# 高亮配色（照模板：选中青色、上一手金色）
C_TEAL = (100, 239, 217)
C_TEAL_LINE = "#6ff0dd"
SEL_LIGHT = (202, 218, 197)
SEL_DARK = (43, 85, 88)
LAST_LIGHT = (214, 197, 162)
LAST_DARK = (62, 70, 66)
DOT = "#64efd9"
DOT_RING = "#64efd9"


def _rgb(c):
    return "#%02x%02x%02x" % c


def _pt_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and \
                (x < (xj - xi) * (y - yi) / (yj - yi + 1e-9) + xi):
            inside = not inside
        j = i
    return inside


class BoardPage(BasePage):
    title = "对局"

    def __init__(self, master, app):
        super().__init__(master, app, dark=True)
        self.flipped = False          # 棋盘视角：False=白方在下
        self._load_pieces()
        self._build()
        self._after_id = None
        self._anim_jobs = []
        self.animating = False
        self._anim_token = 0
        self._game_seq = 0
        self._undo_pending = False      # AI 思考期间的悔棋请求（挂起，稍后执行）
        self._ai_q = queue.Queue()
        self._poll_ai()
        self.start_new({"mode": "h2m", "level": "中等", "human_white": True})

    # ---------- 素材 ----------
    def _load_pieces(self):
        codes = ("wK", "wQ", "wR", "wB", "wN", "wP",
                 "bK", "bQ", "bR", "bB", "bN", "bP")
        # 棋盘底图 + 几何（白/黑两种视角）
        self._stage_img = None
        self._r3d_dir = R3D_DIR
        self.CW, self.CH = CANVAS_W, CANVAS_H
        self._board_imgs = {}
        self._geos = {}
        self._anchor_all = {}
        for key, img_name, geo_name in (
                ("white", "board.png", "geometry.json"),
                ("black", "board_black.png", "geometry_black.json")):
            try:
                self._board_imgs[key] = tk.PhotoImage(
                    file=os.path.join(R3D_DIR, img_name))
            except Exception:
                self._board_imgs[key] = None
            try:
                with open(os.path.join(R3D_DIR, geo_name), encoding="utf-8") as f:
                    g = json.load(f)
                    self._geos[key] = g["squares"]
                    self._anchor_all[key] = g.get("anchors", {})
                    if key == "white":
                        self.CW, self.CH = g.get("canvas", [CANVAS_W, CANVAS_H])
            except Exception:
                self._geos[key] = {}
                self._anchor_all[key] = {}
        # 棋子：Three.js 真 3D 渲染精灵（assets/r3d/pieces），8 个深度档
        # 执黑视角用 pieces_black/ —— 棋子自身转了 180°，马/兵的朝向才正确。
        self._p3d_all = {}
        self._capfx_all = {}
        for key, pdir_name in (("white", "pieces"), ("black", "pieces_black")):
            pdir = os.path.join(R3D_DIR, pdir_name)
            self._p3d_all[key] = {}
            for r in range(8):
                self._p3d_all[key][r] = {}
                for code in codes:
                    try:
                        self._p3d_all[key][r][code] = tk.PhotoImage(
                            file=os.path.join(pdir, f"{code}_r{r}.png"))
                    except Exception:
                        self._p3d_all[key][r][code] = None
            # 吃子动画帧：3D 棋子逐档缩小淡出（12 棋子 × 4 档）
            capfx = {}
            for code in codes:
                frames = []
                for k in range(4):
                    try:
                        frames.append(tk.PhotoImage(
                            file=os.path.join(R3D_DIR, "fx"
                                               if key == "white" else "fx_black",
                                               f"cap_{code}_{k}.png")))
                    except Exception:
                        pass
                if frames:
                    capfx[code] = frames
            self._capfx_all[key] = capfx
        # 执黑素材缺失时回退到白方，避免整个棋盘空白
        for key in ("white", "black"):
            if not self._geos.get(key):
                self._geos[key] = self._geos.get("white", {})
            if not self._anchor_all.get(key):
                self._anchor_all[key] = self._anchor_all.get("white", {})
        for key in ("white", "black"):
            src = "white" if key == "black" else "white"
            if not self._p3d_all.get(key) or not any(
                    v for r in self._p3d_all.get(key, {}).values() for v in r.values()):
                self._p3d_all[key] = self._p3d_all.get(src, {})
            if not self._capfx_all.get(key):
                self._capfx_all[key] = self._capfx_all.get(src, {})
        # 托盘小图（被吃棋子列，与视角无关）
        self._tray = {}
        for code in codes:
            try:
                self._tray[code] = tk.PhotoImage(
                    file=os.path.join(R3D_DIR, f"tray_{code}.png"))
            except Exception:
                self._tray[code] = None

    # ---- 视角切换：几何 / 棋子精灵 / 锚点 / 吃子帧 同步换 ----
    @property
    def _side(self):
        return "black" if self.flipped else "white"

    @property
    def _geo(self):
        return self._geos.get(self._side, {})

    @property
    def _p3d(self):
        return self._p3d_all.get(self._side, {})

    @property
    def _anchor(self):
        return self._anchor_all.get(self._side, {})

    @property
    def _capfx(self):
        return self._capfx_all.get(self._side, {})

    # ---------- 布局 ----------
    def _build(self):
        main = tk.Frame(self.body, bg=BG_D)
        main.pack(fill="both", expand=True)

        left = tk.Frame(main, bg=BG_D)
        left.pack(side="left")
        self.canvas = tk.Canvas(left, width=self.CW, height=self.CH,
                                bg=STAGE_BG, highlightthickness=1,
                                highlightbackground=STAGE_BG)
        self.canvas.pack()
        self._draw_static_layer()
        self.canvas.bind("<Button-1>", self._on_click)

        right = tk.Frame(main, bg=BG_D, width=520)
        right.pack(side="left", fill="both", expand=True, padx=(SP3, 0))
        right.pack_propagate(False)

        # 状态卡
        card = Card(right, height=168, fill=SURFACE_D, border=BORDER_D, bg=BG_D)
        card.pack(fill="x")
        b = card.body
        top = tk.Frame(b, bg=SURFACE_D)
        top.pack(fill="x")
        self._mode_chip = tk.Canvas(top, width=150, height=24, bg=SURFACE_D,
                                    highlightthickness=0)
        self._mode_chip.pack(side="left")
        self._lbl_timer = tk.Label(top, text="00:00", bg=SURFACE_D, fg=TEXT2_D,
                                   font=F(SZ_BODY))
        self._lbl_timer.pack(side="right")
        turn = tk.Frame(b, bg=SURFACE_D)
        turn.pack(fill="x", pady=(SP3, 0))
        self._dot = tk.Canvas(turn, width=14, height=14, bg=SURFACE_D,
                              highlightthickness=0)
        self._dot.pack(side="left", pady=(6, 0))
        self._lbl_turn = tk.Label(turn, text="白方行棋", bg=SURFACE_D, fg=TEXT_D,
                                  font=F(SZ_H3, "bold"))
        self._lbl_turn.pack(side="left", padx=(SP1, 0))
        self._think = tk.Canvas(turn, width=44, height=16, bg=SURFACE_D,
                                highlightthickness=0)
        self._think.pack(side="right", pady=(4, 0))
        self._lbl_think = tk.Label(turn, text="", bg=SURFACE_D, fg=TEXT3_D,
                                   font=F(SZ_CAP))
        self._lbl_think.pack(side="right", padx=(0, SP1))
        self._lbl_result = tk.Label(b, text="", bg=SURFACE_D, fg=GOLD,
                                    font=F(SZ_BODY, "bold"), anchor="w")
        self._lbl_result.pack(fill="x", pady=(SP2, 0))

        # 被吃卡片
        card = Card(right, height=112, fill=SURFACE_D, border=BORDER_D, bg=BG_D)
        card.pack(fill="x", pady=(SP2, 0))
        b = card.body
        for label, attr in (("白方吃子", "_tray_w"), ("黑方吃子", "_tray_b")):
            rowf = tk.Frame(b, bg=SURFACE_D)
            rowf.pack(fill="x", pady=1)
            tk.Label(rowf, text=label, bg=SURFACE_D, fg=TEXT2_D, font=F(SZ_CAP),
                     width=6, anchor="w").pack(side="left")
            tray = tk.Canvas(rowf, width=360, height=38, bg=SURFACE_D,
                             highlightthickness=0)
            tray.pack(side="left", fill="x", expand=True)
            setattr(self, attr, tray)

        # 棋谱：表格样式（三列 回合 / 白方 / 黑方，字号加大）
        card = Card(right, fill=SURFACE_D, border=BORDER_D, bg=BG_D)
        card.pack(fill="both", expand=True, pady=(SP2, 0))
        b = card.body
        head = tk.Frame(b, bg=SURFACE_D)
        head.pack(fill="x")
        tk.Label(head, text="棋谱", bg=SURFACE_D, fg=TEXT2_D,
                 font=F(SZ_BODY, "bold")).pack(side="left")
        self._lbl_plies = tk.Label(head, text="0 步", bg=SURFACE_D, fg=TEXT3_D,
                                   font=F(SZ_CAP))
        self._lbl_plies.pack(side="right")
        wrap = tk.Frame(b, bg=SURFACE_D)
        wrap.pack(fill="both", expand=True, pady=(SP1, 0))

        # Treeview 表头样式（clam 主题下用 heading/row 直接配）
        style = ttk.Style()
        style.configure("Moves.Treeview", background=SURFACE_D,
                        fieldbackground=SURFACE_D, foreground=TEXT_D,
                        rowheight=34, font=F(SZ_BODY + 1))
        style.configure("Moves.Treeview.Heading", background=SURFACE2_D,
                        foreground=TEXT2_D, font=F(SZ_BODY, "bold"),
                        relief="flat", padding=(8, 5))
        style.layout("Moves.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

        self.move_tree = ttk.Treeview(wrap, style="Moves.Treeview",
                                      columns=("no", "white", "black"),
                                      show="headings", selectmode="none")
        for col, txt, width in (("no", "#", 60), ("white", "白方", 150),
                                ("black", "黑方", 150)):
            self.move_tree.heading(col, text=txt)
            self.move_tree.column(col, width=width, anchor="center")
        self.move_tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(wrap, orient="vertical",
                           command=self.move_tree.yview)
        sb.pack(side="right", fill="y")
        self.move_tree.configure(yscrollcommand=sb.set)
        self.move_tree.tag_configure("za", background=SURFACE_D)
        self.move_tree.tag_configure("zb", background=ROW_ALT_D)
        self.move_tree.tag_configure("last", background=GOLD_TINT_D)

        # 按钮组
        btns = tk.Frame(right, bg=BG_D)
        btns.pack(fill="x", pady=(SP2, 0))
        for i in range(5):
            btns.grid_columnconfigure(i, weight=1, uniform="b")
        self.btn_new = Btn(btns, "新开一局", variant="primary", bg=BG_D, dark=True,
                           command=self._new_game)
        self.btn_undo = Btn(btns, "悔棋", bg=BG_D, dark=True, command=self._undo)
        self.btn_hint = Btn(btns, "提示", variant="outline", bg=BG_D, dark=True,
                            command=self._hint)
        self.btn_pause = Btn(btns, "暂停", bg=BG_D, dark=True, command=self._toggle_pause)
        self.btn_back = Btn(btns, "返回", bg=BG_D, dark=True, command=self._go_back)
        for i, w in enumerate((self.btn_new, self.btn_undo, self.btn_hint,
                               self.btn_pause, self.btn_back)):
            w.grid(row=0, column=i, sticky="ew", padx=3)

    # ---- 视图映射：flipped=True 时棋盘上下颠倒（黑方视角）----
    def _scr(self, br, bc):
        return (7 - br, bc) if self.flipped else (br, bc)

    def _brd(self, sr, sc):
        return (7 - sr, sc) if self.flipped else (sr, sc)

    def _sq_geo(self, br, bc):
        """棋盘格 → 模板几何（含多边形、锚点、深度行）。"""
        return self._geo.get(_sqname(br, bc))

    def _draw_static_layer(self):
        """静态层：深色台面 + 3D 棋盘底图（按视角换图）。"""
        cv = self.canvas
        cv.delete("sq")
        if self._stage_img is not None:
            cv.create_image(0, 0, image=self._stage_img, anchor="nw", tags="sq")
        else:
            cv.create_rectangle(0, 0, self.CW, self.CH, fill=STAGE_BG,
                                outline="", tags="sq")
        img = self._board_imgs.get("black" if self.flipped else "white")
        if img is not None:
            cv.create_image(0, 0, image=img, anchor="nw", tags="sq")

    # ---------- 对局生命周期 ----------
    def start_new(self, cfg):
        self._cancel_timer()
        self._cancel_anims()
        self._undo_pending = False
        self.cfg = cfg
        self.mode = cfg.get("mode", "h2m")
        self._game_seq = getattr(self, "_game_seq", 0) + 1
        rules_reset(cfg)
        self.ply_hist = []
        self.selected = None
        self.legal = []
        self.last_move = None
        self.game_over = False
        self.thinking = False
        self.animating = False
        self.paused = False
        self._elapsed = 0
        self._tick_job = None
        self.canvas.delete("hint")
        # 视角：人机且我执黑 → 黑方视角；机机固定白方在下
        self.flipped = (self.mode == "h2m" and not cfg.get("human_white", True))
        self._draw_static_layer()
        self._draw_piece_layer()
        self._draw_hl()
        self._refresh_moves()
        self._refresh_status()
        self._lbl_timer.config(text="00:00")
        if self.mode == "h2m":
            label = f"人机对战 · {cfg.get('level', '中等')}"
        else:
            label = f"机机观战 · {cfg.get('white', 'L3')} vs {cfg.get('black', 'CUSTOM')}"
        w = measure(label, SZ_CAP) + 20
        self._mode_chip.configure(width=w)
        self._mode_chip.delete("all")
        round_rect(self._mode_chip, 1, 1, w - 1, 23, 11, fill=GOLD_TINT_D,
                   outline=GOLD_DIM_D, width=1)
        self._mode_chip.create_text(w / 2, 12, text=label, fill=GOLD,
                                    font=F(SZ_CAP))
        self.btn_pause.set_text("暂停")
        self.btn_pause.set_selected(False)
        if self.mode == "m2m":
            self.btn_pause.grid()
            self.btn_hint.grid_remove()      # 观战模式没有「提示」可给
        else:
            self.btn_pause.grid_remove()
            self.btn_hint.grid()
        # 机机对战没有「己方棋子」，这句提示在观战模式下完全不成立
        self._lbl_result.config(
            text=("自动对弈中 · 可点「暂停」观战" if self.mode == "m2m"
                  else "点击己方棋子，圆点处落子"),
            fg=TEXT3_D)
        self._lbl_think.config(text="")
        # 局面本身就是终局（子力不足、已达终局 FEN 等）时，
        # 立刻显示结果并停表 —— 否则界面永远停在"点我方棋子"的提示上。
        if self._check_end():
            return
        self._start_timer()
        if self.mode == "m2m":
            self._schedule_ai(500)
        elif get_board()[1] != cfg.get("human_white", True):
            self._schedule_ai(700)

    def _new_game(self):
        self.start_new(self.cfg)

    def _cancel_timer(self):
        if getattr(self, "_after_id", None):
            self.after_cancel(self._after_id)
            self._after_id = None

    def _cancel_anims(self):
        self._anim_token = getattr(self, "_anim_token", 0) + 1
        self.animating = False
        try:
            self.canvas.delete("anim")
        except Exception:
            pass
        for job in getattr(self, "_anim_jobs", []):
            try:
                self.after_cancel(job)
            except Exception:
                pass
        self._anim_jobs = []

    def _go_back(self):
        self._cancel_timer()
        self._cancel_anims()
        self._stop_timer()
        goto(self.app, "home")

    # ---------- 棋盘绘制（3D 模板） ----------
    def _piece_xy(self, br, bc):
        """棋盘格 → 画布锚点（棋子底部中心）。"""
        g = self._sq_geo(br, bc)
        return (g["ax"], g["ay"]) if g else (0, 0)

    def _piece_top_left(self, code, g, img):
        """棋子精灵左上角坐标：底座中心对齐到格子锚点。"""
        a = self._anchor.get(f"{code}_r{g['row']}")
        if not a:
            return g["ax"] - img.width() / 2, g["ay"] - img.height()
        return g["ax"] - a["dx"], g["ay"] - a["dy"]

    def _draw_piece_layer(self):
        """全量重画棋子（按深度从远到近，保证近处压住远处）。"""
        cv = self.canvas
        cv.delete("pc")
        grid, _ = get_board()
        batch = []
        for r in range(8):
            for c in range(8):
                code = grid[r][c]
                if not code:
                    continue
                g = self._sq_geo(r, c)
                if not g:
                    continue
                img = self._p3d[g["row"]].get(code)
                if img is None:
                    continue
                x, y = self._piece_top_left(code, g, img)
                batch.append((g["ay"], r, c, img, g, x, y))
        for _y, r, c, img, g, x, y in sorted(batch, key=lambda t: t[0]):
            cv.create_image(x, y, image=img, anchor="nw",
                            tags=("pc", f"pc{r}{c}"))
        self._draw_hl()

    def _update_squares(self, squares):
        """增量更新：只重画受影响格。"""
        cv = self.canvas
        grid, _ = get_board()
        for sq in squares:
            br, bc = _rc(sq)
            cv.delete(f"pc{br}{bc}")
        # 重新绘制时保持远近顺序：整层重画更稳妥（64 格开销可忽略）
        self._draw_piece_layer()

    def _ripple(self, br, bc):
        """落子涟漪：青色椭圆环由小放大后消失（≤240ms，透视比例）。"""
        cv = self.canvas
        g = self._sq_geo(br, bc)
        if not g:
            return
        x, y = g["ax"], g["ay"]
        base = g["w"] * 0.22
        item = cv.create_oval(x - base, y - base * 0.52, x + base, y + base * 0.52,
                              outline=C_TEAL_LINE, width=2, tags="fx")

        def run(i):
            if not cv.find_withtag("fx"):
                return
            t = (i + 1) / 6.0
            r = base * (1.0 + t * 2.1)
            cv.coords(item, x - r, y - r * 0.52, x + r, y + r * 0.52)
            cv.itemconfigure(item, outline=mix(BG_D, C_TEAL_LINE, 1 - t))
            if i < 5:
                self._anim_jobs.append(self.after(38, lambda: run(i + 1)))
            else:
                cv.delete(item)
        run(0)

    def _animate_capture(self, br, bc, code=None):
        """吃子：被吃棋子逐档缩小淡出 + 青色冲击环扩散。"""
        cv = self.canvas
        if not code:
            return
        frames = self._capfx.get(code)
        if not frames:
            return
        g = self._sq_geo(br, bc)
        if not g:
            return
        base = self._p3d[g["row"]].get(code)
        base_w = base.width() if base else frames[0].width()
        x = g["ax"]
        y = g["ay"]
        item = cv.create_image(x, y, image=frames[0], anchor="s", tags="capfx")
        cv.tag_raise("capfx")
        token = getattr(self, "_anim_token", 0)

        # 冲击环（椭圆，随扩散淡出）
        rw = g["w"] * 0.42
        ring = cv.create_oval(x - rw, y - rw * 0.52, x + rw, y + rw * 0.52,
                              outline=C_TEAL_LINE, width=3, tags="capfx")
        cv.tag_raise("capfx")

        def run(i):
            if token != getattr(self, "_anim_token", 0):
                return
            if not cv.find_withtag("capfx"):
                return
            if i < len(frames):
                f = frames[i]
                k = f.width() / float(base_w) if base_w else 1.0
                a = self._anchor.get(f"{code}_r{g['row']}")
                dx = (a["dx"] * k) if a else f.width() / 2
                dy = (a["dy"] * k) if a else f.height()
                cv.coords(item, x - dx, y - dy)
                cv.itemconfigure(item, image=f)
            # 环扩散
            t = (i + 1) / float(max(1, len(frames)))
            rr = rw * (1.0 + t * 1.5)
            cv.coords(ring, x - rr, y - rr * 0.52, x + rr, y + rr * 0.52)
            cv.itemconfigure(ring, outline=mix(BG_D, C_TEAL_LINE, 1 - t))
            if i < len(frames):
                self._anim_jobs.append(self.after(46, lambda: run(i + 1)))
            else:
                cv.delete("capfx")
        run(0)

    def _pulse_selected(self):
        """选中格发光脉冲（3 拍一次性，收尾即清理）。"""
        cv = self.canvas
        if not self.selected:
            return
        g = self._sq_geo(*_rc(self.selected))
        if not g:
            return
        pts = [c for xy in g["poly"] for c in xy]
        item = cv.create_polygon(*pts, fill="", outline=C_TEAL_LINE, width=4,
                                 tags="pulse")
        cv.tag_raise("pulse")
        token = getattr(self, "_anim_token", 0)

        def run(i):
            if token != getattr(self, "_anim_token", 0):
                return
            if not cv.find_withtag("pulse"):
                return
            if i >= 3:
                cv.delete("pulse")
                return
            cv.itemconfigure(item,
                             outline=mix(C_TEAL_LINE, "#ffffff", 0.45 - i * 0.14),
                             width=4 - i)
            self._anim_jobs.append(self.after(72, lambda: run(i + 1)))
        run(0)

    def _draw_hl(self):
        """高亮：选中/上一手用多边形着色，落点用青色圆点/圆环。"""
        cv = self.canvas
        cv.delete("hl_bg")
        cv.delete("hl_fg")
        grid, _ = get_board()

        def fill_sq(sq, kind):
            br, bc = _rc(sq)
            g = self._sq_geo(br, bc)
            if not g:
                return
            light = (br + bc) % 2 == 0
            if kind == "sel":
                color = SEL_LIGHT if light else SEL_DARK
            else:
                color = LAST_LIGHT if light else LAST_DARK
            pts = [c for xy in g["poly"] for c in xy]
            cv.create_polygon(*pts, fill=_rgb(color), outline="", tags="hl_bg")

        if self.last_move:
            for sq in self.last_move:
                fill_sq(sq, "last")
        if self.selected:
            fill_sq(self.selected, "sel")
        cv.tag_raise("hl_bg", "sq")

        for t in self.legal:
            br, bc = _rc(t)
            g = self._sq_geo(br, bc)
            if not g:
                continue
            x, y = g["ax"], g["ay"] - g["w"] * 0.30
            r = g["w"]
            if grid[br][bc]:                       # 可吃子：青色圆环
                cv.create_oval(x - r * 0.34, y - r * 0.20,
                               x + r * 0.34, y + r * 0.20,
                               outline=DOT_RING, width=3, tags="hl_fg")
            else:                                  # 空落点：青色圆点
                cv.create_oval(x - r * 0.10, y - r * 0.06,
                               x + r * 0.10, y + r * 0.06,
                               fill=DOT, outline="", tags="hl_fg")
        if self.selected:
            g = self._sq_geo(*_rc(self.selected))
            if g:
                pts = [c for xy in g["poly"] for c in xy]
                cv.create_polygon(*pts, fill="", outline=C_TEAL_LINE,
                                  width=2, tags="hl_fg")
        cv.tag_raise("hl_fg")
        if self.selected != getattr(self, "_pulse_sq", None):
            self._pulse_sq = self.selected
            if self.selected:
                self._pulse_selected()

    # ---------- 点击（多边形命中） ----------
    def _hit_piece(self, x, y):
        """棋子命中：3D 棋子是立体的，视觉位置高于地面格。

        点在棋子精灵范围内 → 返回它所在格。优先于地面格判定，
        否则点棋子"头部"会落到上一个格子的投影里（看起来就是点不动）。
        """
        grid, _ = get_board()
        best = None
        best_d = None
        for r in range(8):
            for c in range(8):
                code = grid[r][c]
                if not code:
                    continue
                g = self._sq_geo(r, c)
                if not g:
                    continue
                img = self._p3d[g["row"]].get(code)
                if img is None:
                    continue
                px, py = self._piece_top_left(code, g, img)
                w, h = img.width(), img.height()
                if not (px <= x <= px + w and py <= y <= py + h):
                    continue
                # 透视下相邻棋子的精灵矩形会重叠 → 取格中心离点击点最近的
                dx = x - g["cx"]
                dy = y - g["cy"]
                d = dx * dx + dy * dy
                if best_d is None or d < best_d:
                    best_d, best = d, (r, c)
        return best

    def _hit_nearest(self, x, y):
        """兜底：没命中任何东西时找最近的格子（阈值 = 格宽 × 0.62）。

        容忍 Retina 缩放、透视观感等造成的小偏差。
        """
        best = None
        best_d = None
        for name, g in self._geo.items():
            dx = x - g["cx"]
            dy = y - g["cy"]
            d = (dx * dx + dy * dy) ** 0.5
            if best_d is None or d < best_d:
                best_d, best = d, _rc(name)
        if best is None:
            return None
        ref = max(1.0, self._geo[list(self._geo)[0]]["w"])
        return best if best_d <= ref * 0.62 else None

    def _hit(self, x, y):
        """画布坐标 → (棋盘行, 列)；点在棋格外返回 None。

        顺序：棋子精灵 → 地面格多边形 → 最近格兜底。
        """
        hit = self._hit_piece(x, y)
        if hit:
            return hit
        for name, g in self._geo.items():
            if _pt_in_poly(x, y, g["poly"]):
                return _rc(name)
        return self._hit_nearest(x, y)

    def _hit_legal_dot(self, x, y):
        """选中状态下的落点热点：圆点画在哪，点哪就走到哪。

        3D 透视下圆点画在 g["ay"] - 0.3*w（底座上方），这个屏幕坐标
        落在地面格判定时会串到后一格；棋子精灵也可能盖住圆点。
        所以选中后先按"圆点绘制位置"判定落点——所见即所得。
        """
        best = None
        best_d = None
        for sq in self.legal:
            g = self._sq_geo(*_rc(sq))
            if not g:
                continue
            dx0 = g["ax"]
            dy0 = g["ay"] - g["w"] * 0.30   # 与 _draw_hl 的圆点中心完全一致
            d = (x - dx0) ** 2 + (y - dy0) ** 2
            rad = g["w"] * 0.62
            if d <= rad * rad and (best_d is None or d < best_d):
                best_d, best = d, sq
        return best

    def _click_ping(self, x, y):
        """点击反馈：点击处闪一个小圆点，让用户确认点击被接收。"""
        cv = self.canvas
        item = cv.create_oval(x - 6, y - 6, x + 6, y + 6,
                              outline=C_TEAL_LINE, width=2, tags="ping")

        def run(i):
            if not cv.find_withtag("ping"):
                return
            r = 6 + i * 5
            cv.coords(item, x - r, y - r, x + r, y + r)
            cv.itemconfigure(item, outline=mix(BG_D, C_TEAL_LINE, 1 - i / 4.0))
            if i < 4:
                self._anim_jobs.append(self.after(40, lambda: run(i + 1)))
            else:
                cv.delete(item)
        run(0)

    def _on_click(self, ev):
        self._click_ping(ev.x, ev.y)
        if self.game_over or self.thinking or self.animating:
            return
        # 已选中棋子时：先按"落点圆点的绘制位置"判定，圆点画哪点哪就走哪。
        # 这一步优先于棋子精灵/地面格，绕开 3D 透视串格与高棋子遮挡。
        if self.selected and self.legal:
            dot_sq = self._hit_legal_dot(ev.x, ev.y)
            if dot_sq:
                self._try_move(self.selected, dot_sq)
                return
        hit = self._hit(ev.x, ev.y)
        if not hit:
            return
        br, bc = hit
        sq = _sqname(br, bc)
        grid, wtm = get_board()
        code = grid[br][bc]

        if self.selected and sq in self.legal:
            self._try_move(self.selected, sq)
            return
        if self.mode == "h2m" and wtm != self.cfg.get("human_white", True):
            return
        if code and (code[0] == "w") == wtm:
            if sq == self.selected:
                self.selected, self.legal = None, []
            else:
                self.selected = sq
                self.legal = list(moves_from(sq))
        else:
            self.selected, self.legal = None, []
        self._draw_hl()

    def _select_sq(self, sq):
        grid, wtm = get_board()
        r, c = _rc(sq)
        if grid[r][c] and (grid[r][c][0] == "w") == wtm:
            self.selected = sq
            self.legal = list(moves_from(sq))
            self._draw_hl()

    # ---------- 走子 ----------
    def _try_move(self, a, b):
        grid_before, _ = get_board()
        ra, ca = _rc(a)
        rb, cb = _rc(b)
        piece = grid_before[ra][ca]
        captured = grid_before[rb][cb]
        if not make_move(a, b):
            self.selected, self.legal = None, []
            self._draw_hl()
            return
        self.selected, self.legal = None, []
        self.selected, self.legal = None, []
        san = ""
        try:
            recs = move_records()
            if recs:
                san = recs[-1].get("san", "")
        except Exception:
            pass
        self._commit_move(a, b, piece, captured, san)

    def _commit_move(self, a, b, piece, captured, san="", meta=None):
        """人类/AI 共用：记账 + 吃子动画 + 滑行动画。后端已落子。"""
        ra, ca = _rc(a)
        rb, cb = _rc(b)
        self.selected, self.legal = None, []
        self.ply_hist.append({"frm": a, "to": b, "cap": captured,
                              "piece": piece, "san": san,
                              "meta": meta or {}})
        self.last_move = (a, b)
        # 吃子动画：被棋子淡出 + 金环扩散（与移动棋子并行）
        if captured:
            self._animate_capture(rb, cb, captured)
        self._animate_move(a, b, piece, lambda: self._after_move(a, b))

    def _after_move(self, a, b):
        """动画落位后统一刷新：涟漪、高亮、棋谱、状态、AI 调度。"""
        rb, cb = _rc(b)
        self._ripple(rb, cb)
        self._draw_hl()
        self._refresh_moves()
        self._refresh_status()
        if self._check_end():
            return
        if self.mode == "m2m":
            if not self.paused:
                self._schedule_ai(450)
        else:
            _, wtm = get_board()
            if wtm != self.cfg.get("human_white", True):
                self._schedule_ai(random.randint(650, 1100))

    # ---------- 移动动画 ----------
    def _animate_move(self, a, b, piece, done):
        """棋子沿抛物线抬起→滑到目标→落下（ease-out），期间锁输入。

        抬升高度随格宽缩放，深处档位随位置切换，落点触发青色涟漪。
        """
        cv = self.canvas
        ra, ca = _rc(a)
        rb, cb = _rc(b)
        ga, gb = self._sq_geo(ra, ca), self._sq_geo(rb, cb)
        if not ga or not gb:
            self._update_squares([a, b])
            done()
            return
        x0, y0 = ga["ax"], ga["ay"]
        x1, y1 = gb["ax"], gb["ay"]
        r0, r1 = ga["row"], gb["row"]
        cv.delete(f"pc{ra}{ca}")
        cv.delete(f"pc{rb}{cb}")
        img = self._p3d[r0].get(piece)
        if img is None:
            cv.delete("capfx")
            self._update_squares([a, b])
            done()
            return
        anim = cv.create_image(x0, y0, image=img, anchor="s", tags=("anim",))
        cv.tag_raise("anim")
        dist = max(abs(rb - ra), abs(cb - ca))
        dur = 210 + 40 * dist
        steps = max(8, int(dur / 16))
        lift = max(12.0, ga["w"] * 0.30)      # 抬起高度
        token = getattr(self, "_anim_token", 0)
        self.animating = True
        landed = [False]

        def run(i):
            if token != getattr(self, "_anim_token", 0):
                return
            if not cv.find_withtag("anim"):
                self.animating = False
                cv.delete("capfx")
                self._update_squares([a, b])
                done()
                return
            t = min(1.0, i / steps)
            k = 1 - (1 - t) ** 3              # ease-out cubic
            hop = math.sin(math.pi * t) * lift
            cv.coords(anim, x0 + (x1 - x0) * k, y0 + (y1 - y0) * k - hop)
            row_now = int(round(r0 + (r1 - r0) * k))
            new_img = self._p3d[max(0, min(7, row_now))].get(piece)
            if new_img is not None:
                cv.itemconfigure(anim, image=new_img)
            if t < 1.0:
                self._anim_jobs.append(self.after(16, lambda: run(i + 1)))
            else:
                cv.delete("anim")
                cv.delete("capfx")
                self.animating = False
                if not landed[0]:
                    landed[0] = True
                    self._ripple(rb, cb)      # 落点涟漪
                self._update_squares([a, b])
                done()
        run(0)

    # ---------- 棋谱记法（SAN-lite） ----------
    def _reaches(self, board, r, c, rt, ct, kind):
        """同类型的另一枚子能否也走到目标格（用于消歧判定）。"""
        if kind == "N":
            return sorted((abs(rt - r), abs(ct - c))) == [1, 2]
        if c == ct and r != rt:
            step = 1 if rt > r else -1
            return all(board[rr][ct] is None
                       for rr in range(r + step, rt, step))
        if r == rt and c != ct:
            step = 1 if ct > c else -1
            return all(board[rt][cc] is None
                       for cc in range(c + step, ct, step))
        return False

    def _san(self, mv):
        """棋谱记法：落点记谱 + 吃子 x + 同类子消歧。
        不含将军/将杀标记（判定属于规则层，是 B 的活）。"""
        piece, frm, to, cap = mv["piece"], mv["frm"], mv["to"], mv["cap"]
        board, kind = mv["board"], piece[1]
        if kind == "P":
            return f"{frm[0]}x{to}" if cap else to
        rt, ct = _rc(to)
        rf, cf = _rc(frm)
        rivals = [(r, c) for r in range(8) for c in range(8)
                  if board[r][c] == piece and (r, c) != (rf, cf)
                  and self._reaches(board, r, c, rt, ct, kind)]
        dis = ""
        if rivals:
            files = {c for r, c in rivals} | {cf}
            ranks = {r for r, c in rivals} | {rf}
            if len(files) > 1:
                dis = frm[0]          # 文件能区分
            elif len(ranks) > 1:
                dis = frm[1]          # 行号能区分
            else:
                dis = frm              # 都一样（极少见）：写全坐标
        return f"{kind}{dis}{'x' if cap else ''}{to}"

    # ---------- 引擎调用（界面不做决策，只问接口） ----------
    def _schedule_ai(self, delay):
        self._cancel_timer()
        self.thinking = True
        self._lbl_think.config(text=self._think_label())
        self._think_start()
        self._after_id = self.after(delay, self._ai_move)

    def _ai_move(self):
        """AI 走子：后端在后台线程里选步并落子，避免卡住界面。"""
        self._after_id = None
        if self.paused or self.game_over:
            return
        self.thinking = True
        self._lbl_think.config(text=self._think_label())
        self._think_start()
        grid_before, _ = get_board()
        cfg = dict(self.cfg or {})
        token = getattr(self, "_anim_token", 0)
        seq = getattr(self, "_game_seq", 0)
        ctrl = backend.current_controller()

        def work():
            t0 = time.perf_counter()
            rec = play_ai_turn(time_limit=2.0, controller=ctrl)
            dt = time.perf_counter() - t0
            # 工作线程绝不碰 Tk：结果入队，由主线程轮询取走
            self._ai_q.put((rec, grid_before, dt, token, cfg, seq))

        threading.Thread(target=work, daemon=True).start()

    def _poll_ai(self):
        """主线程轮询 AI 结果（60ms 一次，安全跨线程）。"""
        try:
            while True:
                payload = self._ai_q.get_nowait()
                self._on_ai_done(*payload)
        except queue.Empty:
            pass
        except Exception:
            pass
        # AI 落定后执行挂起的悔棋请求
        try:
            self._maybe_pending_undo()
        except Exception:
            pass
        try:
            self.after(60, self._poll_ai)
        except Exception:
            pass

    def _on_ai_done(self, rec, grid_before, dt, token, cfg, seq=0):
        if (seq != getattr(self, "_game_seq", 0)
                or token != getattr(self, "_anim_token", 0)
                or self.game_over):
            return
        self.thinking = False
        self._think_stop()
        self._lbl_think.config(text="")
        if self.paused:
            return
        if not rec:
            # 引擎报错（判 forfeit）或已终局
            self._check_end()
            return
        uci = rec.get("uci") or ""
        if len(uci) < 4:
            self._check_end()
            return
        a, b = uci[:2], uci[2:4]
        ra, ca = _rc(a)
        rb, cb = _rc(b)
        piece = grid_before[ra][ca]
        captured = grid_before[rb][cb]
        san = rec.get("san", "")
        self._commit_move(a, b, piece, captured, san,
                          meta={"depth": rec.get("depth", 0),
                                "nodes": rec.get("nodes", 0),
                                "ms": rec.get("ms", 0),
                                "score": rec.get("score", 0)})

    # ---------- 结束判定（后端给结果，界面只显示） ----------
    def _check_end(self):
        if not game_is_finished():
            return False
        s = game_summary()
        res_text = s.get("result", "")
        term = s.get("termination", "")
        winner = s.get("winner")
        if res_text == "1-0":
            res, color = "白方胜 · 1-0", GOLD
        elif res_text == "0-1":
            res, color = "黑方胜 · 0-1", DANGER
        else:
            reason = {"ply_limit": "步数上限", "rules": "规则判定"}.get(term, "")
            res, color = ("和棋" + (f" · {reason}" if reason else "")), DRAW
        err = s.get("error") or ""
        if err:
            res += f"（引擎异常：{err[:40]}）"
        self.game_over = True
        self.thinking = False
        self._think_stop()
        self._lbl_think.config(text="")
        self._lbl_result.config(text=res, fg=color)
        self._lbl_turn.config(text="对局结束", fg=TEXT2_D)
        self._stop_timer()
        return True

    # ---------- 悔棋 / 提示 / 暂停 ----------
    def _undo(self):
        """悔棋：回到「我上一次落子之前」。

        坑位处理：

        1) AI 思考期间 —— 后端 AI 在后台线程里会直接落子，而界面记账
           要等主线程收结果，此刻退棋会让界面与后端脱节。
           此时把请求挂起，AI 落定后由 _poll_ai 执行（_maybe_pending_undo）。
        2) 走子动画期间 —— 动画只是视觉层，状态早已落定，退棋前先把
           动画掐掉，否则鬼影会继续飞。
        """
        if self.game_over or not self.ply_hist:
            return
        if self.thinking:
            self._undo_pending = True      # 挂起，等 AI 落定再退
            return
        if self.animating:
            self._cancel_anims()
        self._cancel_timer()
        self.thinking = False
        self._think_stop()
        self._lbl_think.config(text="")
        n = self._undo_steps()
        n = min(n, len(self.ply_hist))
        if n <= 0 or not rules_undo(n):
            return
        del self.ply_hist[len(self.ply_hist) - n:]
        last = self.ply_hist[-1] if self.ply_hist else None
        self.last_move = ((last["frm"], last["to"]) if last else None)
        self.selected, self.legal = None, []
        self._draw_piece_layer()
        self._draw_hl()
        self._refresh_moves()
        self._refresh_status()

    def _undo_steps(self):
        """该退几步：人机对战退「我这一步 + AI 那一步」，机机退两步。

        以界面自己的 ply_hist 为准（记录了每步是谁走的），
        不看后端的行棋方 —— AI 落子与界面记账之间存在时间差，
        用后端状态会算出错误的步数。
        """
        if self.mode == "m2m":
            return 2
        human_white = self.cfg.get("human_white", True)
        # 最后一步是我走的 → 只退 1 步；最后一步是 AI 走的 → 连我的那步一起退
        last = self.ply_hist[-1] if self.ply_hist else None
        if last is None:
            return 1
        piece = last.get("piece") or ""
        is_mine = piece[:1].lower() == ("w" if human_white else "b")
        return 1 if is_mine else 2

    def _maybe_pending_undo(self):
        """AI 落子稳定后执行挂起的悔棋（由 _poll_ai 轮询调用）。"""
        if not getattr(self, "_undo_pending", False):
            return
        if self.thinking or self.animating or self.game_over:
            return
        self._undo_pending = False
        self._undo()

    def _hint(self):
        if self.game_over or self.thinking or self.mode == "m2m":
            return
        _, wtm = get_board()
        if wtm != self.cfg.get("human_white", True):
            return
        mv = backend.preview_ai_move()
        if not mv:
            return
        self.canvas.delete("hint")
        (ra, ca), (rb, cb) = _rc(mv[0]), _rc(mv[1])
        x1, y1 = self._piece_xy(ra, ca)
        x2, y2 = self._piece_xy(rb, cb)
        self.canvas.create_line(x1, y1, x2, y2, fill=GOLD, width=4,
                                arrow=tk.LAST, arrowshape=(14, 16, 7),
                                capstyle="round", tags="hint")
        self._anim_jobs.append(
            self.after(1800, lambda: self.canvas.delete("hint")))

    def _toggle_pause(self):
        if self.mode != "m2m" or self.game_over:
            return
        self.paused = not self.paused
        self.btn_pause.set_selected(self.paused)
        self.btn_pause.set_text("继续" if self.paused else "暂停")
        if self.paused:
            self._cancel_timer()
            self.thinking = False
            self._think_stop()
            self._lbl_think.config(text="已暂停")
        else:
            self._lbl_think.config(text="")
            self._schedule_ai(400)

    # ---------- 计时 / 思考动画 ----------
    def _start_timer(self):
        self._stop_timer()
        self._tick()

    def _stop_timer(self):
        if getattr(self, "_tick_job", None):
            self.after_cancel(self._tick_job)
            self._tick_job = None

    def _tick(self):
        if not self.game_over:
            self._elapsed += 1
            self._lbl_timer.config(text="%02d:%02d" % divmod(self._elapsed, 60))
        self._tick_job = self.after(1000, self._tick)

    def _think_start(self):
        self._think_stop()
        self._think_i = 0

        def anim():
            self._think.delete("all")
            for k in range(3):
                lit = (self._think_i % 3) == k
                r = 3.2 if lit else 2.2
                cx, cy = 6 + k * 12, 8
                self._think.create_oval(cx - r, cy - r, cx + r, cy + r,
                                        fill=GOLD if lit else BORDER_HI,
                                        outline="")
            self._think_i += 1
            self._think_job = self.after(240, anim)
        anim()

    def _think_stop(self):
        if getattr(self, "_think_job", None):
            self.after_cancel(self._think_job)
            self._think_job = None
        if hasattr(self, "_think"):
            self._think.delete("all")

    # ---------- 刷新 ----------
    # ---------- 状态文案 ----------
    _ENGINE_LABEL = {"L1": "简单", "L2": "中等", "L3": "困难", "CUSTOM": "自创", "MCTS": "历史MCTS",
                     "AB": "剪枝组", "NOAB": "不剪枝组",
                     "MATERIAL": "子力评估", "POSITION": "局面评估"}

    def _side_label(self, white):
        """当前行棋方的显示名。

        人机对战说「白方/黑方」（对面是玩家）；机机对战说引擎名
        （L3 → 困难、MCTS → 自创），否则界面读起来完全像人机对战。
        """
        if self.mode != "m2m":
            return "白方" if white else "黑方"
        key = self.cfg.get("white" if white else "black",
                           "L3" if white else "CUSTOM")
        return self._ENGINE_LABEL.get(str(key), str(key))

    def _think_label(self):
        """「思考中」提示：机机对战标出是哪一档在算。"""
        if self.mode != "m2m":
            return "思考中"
        _, wtm = get_board()
        return f"{self._side_label(wtm)} 思考中"

    def _refresh_status(self):
        grid, wtm = get_board()
        if not self.game_over:
            # 机机对战没有「白方/黑方」这种对人说话的说法，改成引擎名
            sep = " " if self.mode == "m2m" else ""
            self._lbl_turn.config(text=f"{self._side_label(wtm)}{sep}行棋", fg=TEXT_D)
            self._dot.delete("all")
            if wtm:                      # 白方：空心白点（深边）
                self._dot.create_oval(2, 2, 12, 12, fill=SURFACE_D,
                                      outline=TEXT2_D, width=1.5)
            else:                       # 黑方：实心深点
                self._dot.create_oval(2, 2, 12, 12, fill="#0a0e13",
                                      outline=TEXT3_D, width=1)
        self._refresh_trays()
        self._lbl_plies.config(text=f"{len(self.ply_hist)} 步")

    def _refresh_trays(self):
        grid, _ = get_board()
        cnt = {}
        for row in grid:
            for c in row:
                if c:
                    cnt[c] = cnt.get(c, 0) + 1
        lost_w, lost_b = [], []
        for code, n0 in INIT_COUNT.items():
            lost = max(0, n0 - cnt.get(code, 0))
            (lost_w if code[0] == "w" else lost_b).extend([code] * lost)
        key = lambda code: -VAL[code[1]]
        for tray, lost in ((self._tray_w, lost_b), (self._tray_b, lost_w)):
            tray.delete("all")
            x = 4
            for code in sorted(lost, key=key):
                img = self._tray.get(code)
                if img:
                    tray.create_image(x + 16, 19, image=img)
                x += 22

    def _refresh_moves(self):
        """棋谱表格：按回合分三列（# / 白方 / 黑方）。"""
        tree = self.move_tree
        tree.delete(*tree.get_children())
        for i in range(0, len(self.ply_hist), 2):
            n = i // 2 + 1
            zebra = "za" if n % 2 else "zb"
            def _mv(rec):
                return rec.get("san") or self._san(rec)
            wmv = _mv(self.ply_hist[i])
            bmv = _mv(self.ply_hist[i + 1]) if i + 1 < len(self.ply_hist) else ""
            tag = "last" if i + 1 >= len(self.ply_hist) - 1 and i + 1 < len(self.ply_hist) else zebra
            tree.insert("", "end", values=(n, wmv, bmv), tags=(zebra,))
        # 滚动到最后一行
        kids = tree.get_children()
        if kids:
            tree.see(kids[-1])

    # ---------- 截图/自检钩子（开发期专用） ----------
    def debug_setup(self, shot):
        self.start_new({"mode": "h2m", "level": "中等", "human_white": True})
        if shot == "board_sel":
            self._select_sq("e2")
        elif shot == "board_play":
            self._try_move("e2", "e4")
            self.after(2200, lambda: self._select_sq("g1"))


# ═══════════════════════════ 实验页 ═══════════════════════════

GROUPS = [
    ("G1", "简单 vs 中等", "L1", "L2"),
    ("G2", "中等 vs 困难", "L2", "L3"),
    ("G3", "历史实验：L3 vs MCTS v1", "L3", "MCTS"),
    ("G4", "剪枝前后对比", "NOAB", "AB"),
    ("G5", "评估函数对比", "MATERIAL", "FULL"),
]
STRENGTH = {"L1": 0.30, "L2": 0.50, "L3": 0.72, "MCTS": 0.68,
            "AB": 0.50, "NOAB": 0.42, "MATERIAL": 0.46, "FULL": 0.54}
DEPTH = {"L1": 2, "L2": 3, "L3": 5, "MCTS": 4,
         "AB": 3, "NOAB": 3, "MATERIAL": 3, "FULL": 3}
NODE_BASE = {"L1": 2000, "L2": 12000, "L3": 90000, "MCTS": 20000,
             "AB": 14000, "NOAB": 60000, "MATERIAL": 13000, "FULL": 15000}
MS_BASE = {"L1": 120, "L2": 450, "L3": 1600, "MCTS": 1400,
           "AB": 500, "NOAB": 1300, "MATERIAL": 480, "FULL": 520}
CSV_COLS = ["game_id", "group", "white", "black", "depth_w", "depth_b",
            "result", "plies", "nodes_w", "nodes_b", "ms_w", "ms_b",
            "seed", "error"]
# 表格只展示关键 9 列（全量 14 列仍在 CSV 里，F 的论文数据不受影响）
SHOW_COLS = [("game_id", "局", 50), ("group", "组", 44),
             ("white", "白方", 62), ("black", "黑方", 62),
             ("result", "结果", 62), ("plies", "步数", 52),
             ("nodes_w", "节点(白)", 92), ("nodes_b", "节点(黑)", 92),
             ("ms_w", "耗时(白)ms", 96)]
FAST = os.environ.get("CHESSBOT_FAST") == "1"


class LabPage(BasePage):
    title = "实验面板"

    def __init__(self, master, app):
        super().__init__(master, app)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.results_dir = os.path.join(root, "experiments", "results")
        self._running = False
        self._thread = None
        self._stop_flag = threading.Event()
        self._custom = None
        self._done_per_group = {}
        self._stats = {"w": 0, "b": 0, "d": 0}
        self._build()

    def _build(self):
        main = tk.Frame(self.body, bg=BG)
        main.pack(fill="both", expand=True)

        # ── 左：参数 ──
        left = tk.Frame(main, bg=BG, width=320)
        left.pack(side="left", fill="y", padx=(0, SP3))
        left.pack_propagate(False)
        card = Card(left, autosize=True)
        card.pack(fill="x")
        b = card.body
        tk.Label(b, text="实验参数", bg=SURFACE, fg=TEXT2,
                 font=F(SZ_CAP)).pack(anchor="w")
        tk.Frame(b, bg=BORDER, height=1).pack(fill="x", pady=(SP1, SP1))
        self.group_vars = {}
        self._check_rows = {}
        try:
            self._avail = backend.available_groups()
        except Exception:
            self._avail = {}
        for g, desc, *_ in GROUPS:
            ok, why = self._avail.get(g, (True, ""))
            v = tk.BooleanVar(value=False)
            self.group_vars[g] = v
            shown = desc if ok else desc + " · 引擎未就绪"
            row = CheckRow(b, g, shown, v, width=280, bg=SURFACE,
                           enabled=ok)
            row.pack(fill="x", pady=1)
            self._check_rows[g] = row
        if any(not ok for ok, _ in self._avail.values()):
            tk.Label(b, text="灰色组由 F 的脚本负责，引擎未交付前不可运行",
                     bg=SURFACE, fg=TEXT3, font=F(SZ_CAP),
                     justify="left", wraplength=270).pack(anchor="w",
                                                          pady=(SP1, 0))
        # G4 的科学结论不能来自对局：剪枝不改变着法，两组必然走成同一盘棋
        # → 结果恒为全和，看不出任何差异。正确测法是比节点数（C 已单独做过）。
        tk.Label(b, text="注：G4 正确测法是「节点数对比」，不是对局。"
                         "剪枝不改变着法，两组会走出完全相同的棋，"
                         "对局结果恒为全和。论文数字请用 "
                         "docs/C_G4剪枝消融.md（200679 → 29857 节点，省 85.1%）。",
                 bg=SURFACE, fg=TEXT3, font=F(SZ_CAP),
                 justify="left", wraplength=270).pack(anchor="w",
                                                      pady=(SP1, 0))
        tk.Frame(b, bg=BORDER, height=1).pack(fill="x", pady=(SP2, SP2))
        row = tk.Frame(b, bg=SURFACE)
        row.pack(fill="x")
        tk.Label(row, text="每组局数", bg=SURFACE, fg=TEXT2,
                 font=F(SZ_CAP)).pack(side="left")
        self.stepper = Stepper(row, value=20, min_v=1, max_v=50)
        self.stepper.pack(side="right")
        row = tk.Frame(b, bg=SURFACE)
        row.pack(fill="x", pady=(SP1, 0))
        tk.Label(row, text="随机种子", bg=SURFACE, fg=TEXT2,
                 font=F(SZ_CAP)).pack(side="left")
        self.seed_var = tk.StringVar(value="42")
        ttk.Entry(row, textvariable=self.seed_var, width=8,
                  font=F(SZ_BODY), justify="center").pack(side="right",
                                                          ipady=2)
        tk.Frame(b, bg=BORDER, height=1).pack(fill="x", pady=(SP2, SP2))
        self.btn_start = Btn(b, "开始", variant="primary", bg=SURFACE,
                             command=self._start)
        self.btn_start.pack(fill="x")
        row = tk.Frame(b, bg=SURFACE)
        row.pack(fill="x", pady=(SP1, 0))
        self.btn_stop = Btn(row, "停止", bg=SURFACE, command=self._stop)
        self.btn_stop.pack(side="left", fill="x", expand=True, padx=(0, 3))
        self.btn_resume = Btn(row, "继续", bg=SURFACE, command=self._resume)
        self.btn_resume.pack(side="left", fill="x", expand=True, padx=(3, 0))
        self.btn_stop.set_enabled(False)
        self.btn_resume.set_enabled(False)
        tk.Label(b, text="停止后已写入的结果不丢；\n「继续」只跑剩下的局。",
                 bg=SURFACE, fg=TEXT3, font=F(SZ_CAP),
                 justify="left").pack(anchor="w", pady=(SP2, 0))

        # ── 右：进度 + 结果 ──
        right = tk.Frame(main, bg=BG)
        right.pack(side="left", fill="both", expand=True)

        card = Card(right, height=176)
        card.pack(fill="x")
        b = card.body
        top = tk.Frame(b, bg=SURFACE)
        top.pack(fill="x")
        self._lbl_progress = tk.Label(top, text="尚未开始", bg=SURFACE,
                                      fg=TEXT, font=F(SZ_BODY))
        self._lbl_progress.pack(side="left")
        self._lbl_seed = tk.Label(top, text="种子 42", bg=SURFACE, fg=TEXT3,
                                  font=F(SZ_CAP))
        self._lbl_seed.pack(side="right")
        self.bar = Bar(b)
        self.bar.pack(fill="x", pady=(SP1, SP2))
        stats = tk.Frame(b, bg=SURFACE)
        stats.pack(fill="x")
        for i in range(3):
            stats.grid_columnconfigure(i, weight=1, uniform="st")
        self.stat_w = Stat(stats, "白胜", SUCCESS)
        self.stat_b = Stat(stats, "黑胜", DANGER)
        self.stat_d = Stat(stats, "和棋", DRAW)
        for i, s in enumerate((self.stat_w, self.stat_b, self.stat_d)):
            s.grid(row=0, column=i, sticky="ew",
                   padx=(0 if i == 0 else SP1 // 2, 0 if i == 2 else SP1 // 2))

        card = Card(right, height=148)
        card.pack(fill="x", pady=(SP2, 0))
        b = card.body
        head2 = tk.Frame(b, bg=SURFACE)
        head2.pack(fill="x")
        tk.Label(head2, text="各组白方得分率", bg=SURFACE, fg=TEXT2,
                 font=F(SZ_CAP)).pack(side="left")
        tk.Label(head2, text="和棋计 0.5 分", bg=SURFACE, fg=TEXT3,
                 font=F(SZ_CAP)).pack(side="right")
        self._rate_cv = tk.Canvas(b, bg=SURFACE, height=84,
                                  highlightthickness=0)
        self._rate_cv.pack(fill="both", expand=True, pady=(SP1, 0))
        self._rate_cv.bind("<Configure>", lambda e: self._draw_rates())

        card = Card(right)
        card.pack(fill="both", expand=True, pady=(SP2, 0))
        b = card.body
        head = tk.Frame(b, bg=SURFACE)
        head.pack(fill="x")
        tk.Label(head, text="对局结果", bg=SURFACE, fg=TEXT2,
                 font=F(SZ_CAP)).pack(side="left")
        Btn(head, "打开结果文件夹", font_size=SZ_CAP, height=28, pad_x=12,
            bg=SURFACE, command=self._open_results).pack(side="right")
        wrap = tk.Frame(b, bg=SURFACE)
        wrap.pack(fill="both", expand=True, pady=(SP1, 0))
        self.tree = ttk.Treeview(wrap, columns=[c for c, _, _ in SHOW_COLS],
                                 show="headings")
        for col, title, wpx in SHOW_COLS:
            self.tree.heading(col, text=title)
            self.tree.column(col, width=wpx, anchor="center")
        self.tree.tag_configure("za", background=SURFACE)
        self.tree.tag_configure("zb", background=ROW_ALT)
        self.tree.tag_configure("flash", background=GOLD_TINT)
        vsb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(wrap, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        wrap.grid_rowconfigure(0, weight=1)
        wrap.grid_columnconfigure(0, weight=1)
        self._lbl_summary = tk.Label(b, text="", bg=SURFACE, fg=TEXT2,
                                     font=F(SZ_CAP), anchor="w",
                                     justify="left")
        self._lbl_summary.pack(fill="x", pady=(SP1, 0))
        self._rate_data = {}

    # ---------- 数据 ----------
    def _selected_groups(self):
        out = []
        for g, desc, w, b in GROUPS:
            row = self._check_rows.get(g)
            if row is not None and not getattr(row, "enabled", True):
                continue
            if self.group_vars[g].get():
                out.append((g, desc, w, b))
        if self._custom:
            out.append(self._custom)
        return out

    def _games(self):
        return max(1, min(50, self.stepper.value))

    def _seed(self):
        try:
            return max(0, min(9999, int(self.seed_var.get())))
        except ValueError:
            return 42

    def _csv_path(self):
        return os.path.join(self.results_dir, "results.csv")

    def _write_csv_row(self, row):
        if os.environ.get("CHESSBOT_SHOT") or os.environ.get("CHESSBOT_TEST"):
            return   # 截图/自动化测试模式：不写盘，保持 results.csv 干净
        os.makedirs(self.results_dir, exist_ok=True)
        new = not os.path.exists(self._csv_path())
        with open(self._csv_path(), "a", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=CSV_COLS)
            if new:
                w.writeheader()
            w.writerow(row)

    # ---------- 运行控制 ----------
    def _begin(self, resume=False):
        if self._running:
            return
        groups = self._selected_groups()
        if not groups:
            self._lbl_progress.config(text="先勾选至少一个组别", fg=GOLD)
            return
        games, seed = self._games(), self._seed()
        if not resume:
            self.tree.delete(*self.tree.get_children())
            self._done_per_group = {}
            self._stats = {"w": 0, "b": 0, "d": 0}
            self._lbl_summary.config(text="")
        pending = []
        for g, desc, w, b in groups:
            done = self._done_per_group.get(g, 0)
            pending.extend((g, w, b) for _ in range(max(0, games - done)))
        if not pending:
            self._lbl_progress.config(text="所选组别已全部跑完", fg=TEXT2)
            return
        self._pending = pending
        self._targets = {g: games for g, _d, _w, _b in groups}
        self._total = len(pending) + sum(
            self._done_per_group.get(g, 0) for g, _, _, _ in groups)
        self._seed_val = seed
        self._lbl_seed.config(text=f"种子 {seed}")
        self._queue = queue.Queue()
        self._stop_flag.clear()
        self._running = True
        self.btn_start.set_enabled(False)
        self.btn_resume.set_enabled(False)
        self.btn_stop.set_enabled(True)
        self.bar.config_range(self._total, self._total - len(pending))
        self._update_labels()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self.after(100, self._poll)

    def _start(self):
        self._begin(resume=False)

    def _resume(self):
        self._begin(resume=True)

    def _stop(self):
        self._stop_flag.set()

    def _run(self):
        """批量线程：走真实 ExperimentRunner（无后端时才用内置演示）。
        只往 queue 放结果，主线程 after 轮询（绝不碰控件）。"""
        used = False
        if backend.HAS_EXPERIMENT:
            try:
                used = backend.run_experiment(
                    dict(getattr(self, "_targets", {})), self._seed_val,
                    lambda row: self._emit(row),
                    self._stop_flag.is_set,
                    output_csv=self._csv_path())
            except Exception:
                used = False
        if not used:
            rnd = random.Random(self._seed_val)
            for g, w, b in self._pending:
                if self._stop_flag.is_set():
                    break
                self._emit(self._simulate_one(rnd, g, w, b))
                time.sleep(0.05 if FAST else 0.3)
        self._queue.put(None)

    def _emit(self, row):
        """校验并补齐后端返回的行（14 列），写 CSV 后进队列。"""
        row = self._normalize_row(row)
        if row is None:
            return
        self._write_csv_row(row)
        self._queue.put(row)

    def _normalize_row(self, row):
        """把后端返回的结果补成 CSV_COLS 格式；缺 group/result 判为无效。"""
        if not row:
            return None
        out = {k: row.get(k, "") for k in CSV_COLS}
        if not out["group"] or not out["result"]:
            return None
        if out["game_id"] == "":
            g = out["group"]
            out["game_id"] = self._done_per_group.get(g, 0) + 1
        for k in ("plies", "nodes_w", "nodes_b", "ms_w", "ms_b"):
            if out[k] == "":
                out[k] = 0
        if out["seed"] == "":
            out["seed"] = self._seed_val
        if out["error"] == "":
            out["error"] = ""
        return out

    def _simulate_one(self, rnd, g, w, b):
        """【仅演示回退】无 ExperimentRunner 时生成一局占位结果。
        真后端就位后本方法不会被调用（见 backend.run_experiment）。"""
        pw, pb = STRENGTH.get(w, 0.5), STRENGTH.get(b, 0.5)
        p = min(0.92, max(0.08, 0.5 + (pw - pb) * 1.6))
        r = rnd.random()
        result = "1-0" if r < p else ("0-1" if r < p + (1 - p) * 0.72
                                      else "1/2-1/2")
        return {
            "game_id": self._done_per_group.get(g, 0) + 1, "group": g,
            "white": w, "black": b,
            "depth_w": DEPTH.get(w, 3), "depth_b": DEPTH.get(b, 3),
            "result": result, "plies": rnd.randint(45, 180),
            "nodes_w": int(NODE_BASE.get(w, 1e4) * rnd.uniform(0.7, 1.3)),
            "nodes_b": int(NODE_BASE.get(b, 1e4) * rnd.uniform(0.7, 1.3)),
            "ms_w": int(MS_BASE.get(w, 500) * rnd.uniform(0.7, 1.3)),
            "ms_b": int(MS_BASE.get(b, 500) * rnd.uniform(0.7, 1.3)),
            "seed": self._seed_val, "error": "",
        }

    def _poll(self):
        try:
            while True:
                row = self._queue.get_nowait()
                if row is None:
                    self._finish()
                    return
                self._apply_row(row)
        except queue.Empty:
            pass
        if self._running:
            self.after(100, self._poll)

    def _apply_row(self, row):
        g = row["group"]
        self._done_per_group[g] = self._done_per_group.get(g, 0) + 1
        if row["result"] == "1-0":
            self._stats["w"] += 1
        elif row["result"] == "0-1":
            self._stats["b"] += 1
        else:
            self._stats["d"] += 1
        tag = "za" if len(self.tree.get_children()) % 2 == 0 else "zb"
        iid = self.tree.insert("", "end",
                               values=[row[c] for c, _, _ in SHOW_COLS],
                               tags=(tag,))
        # 新行闪一下金色底再回到斑马纹
        self.tree.item(iid, tags=("flash",))
        self.after(320, lambda: self.tree.item(iid, tags=(tag,)))
        self.tree.yview_moveto(1.0)
        self.bar.step_to(sum(self._done_per_group.values()))
        self._recalc_rates()
        self._update_labels()
        self.stat_w.set(self._stats["w"])
        self.stat_b.set(self._stats["b"])
        self.stat_d.set(self._stats["d"])

    def _draw_rates(self):
        """各组白方得分率横向条形图（论文表格可直接照抄）。"""
        cv = self._rate_cv
        cv.delete("all")
        w = cv.winfo_width()
        h = cv.winfo_height()
        if w < 40:
            return
        data = getattr(self, "_rate_data", {})
        if not data:
            cv.create_text(10, 16, text="（跑完后显示各组胜率条）",
                           fill=TEXT3, font=F(SZ_CAP), anchor="w")
            return
        names = {g: d for g, d, *_ in GROUPS}
        if self._custom:
            names[self._custom[0]] = self._custom[1]
        track_x, track_w = 168, max(60, w - 290)
        for i, (g, d) in enumerate(data.items()):
            y = 16 + i * 26
            cv.create_text(8, y, text=g, fill=TEXT2, font=F(SZ_BODY),
                           anchor="w")
            cv.create_text(44, y, text=names.get(g, ""), fill=TEXT3,
                           font=F(SZ_CAP), anchor="w")
            round_rect(cv, track_x, y - 5, track_x + track_w, y + 5, 5,
                       fill=SURFACE2, outline="")
            rate = d["score"] / d["n"] if d["n"] else 0
            bw = max(3, track_w * rate)
            round_rect(cv, track_x, y - 5, track_x + bw, y + 5, 5,
                       fill=GOLD, outline="")
            cv.create_oval(track_x + bw - 4, y - 4, track_x + bw + 4, y + 4,
                           fill=GOLD_HOVER, outline="")
            cv.create_text(track_x + track_w + 16, y,
                           text=f"{rate * 100:.0f}%  ({d['n']} 局)",
                           fill=TEXT2, font=F(SZ_CAP), anchor="w")

    def _update_labels(self):
        done = sum(self._done_per_group.values())
        self._lbl_progress.config(text=f"已完成 {done}/{self._total} 局",
                                  fg=TEXT)

    def _finish(self):
        self._running = False
        self.btn_start.set_enabled(True)
        self.btn_resume.set_enabled(True)
        self.btn_stop.set_enabled(False)
        done = sum(self._done_per_group.values())
        s = self._stats
        if self._stop_flag.is_set():
            self._lbl_progress.config(
                text=f"已停止（{done}/{self._total}）· 点「继续」接着跑",
                fg=TEXT2)
            return
        self._lbl_progress.config(text=f"完成 {done} 局", fg=TEXT2)
        # 各组白方得分率（论文 §VI 表格直接可用）
        names = {g: d for g, d, *_ in GROUPS}
        if self._custom:
            names[self._custom[0]] = self._custom[1]
        per = {}
        for iid in self.tree.get_children():
            vals = self.tree.item(iid, "values")
            d = per.setdefault(vals[1], {"score": 0.0, "n": 0})
            d["n"] += 1
            if vals[4] == "1-0":
                d["score"] += 1
            elif vals[4] == "1/2-1/2":
                d["score"] += 0.5
        parts = [f"{g} 白方得分率 {(d['score'] / d['n'] * 100):.0f}%"
                 for g, d in per.items()]
        self._lbl_summary.config(
            text=f"白胜 {s['w']} · 黑胜 {s['b']} · 和棋 {s['d']}    " +
                 "    ".join(parts))
        self._recalc_rates()

    def _recalc_rates(self):
        """按当前表格重算各组得分率并刷新条形图。"""
        per = {}
        for iid in self.tree.get_children():
            vals = self.tree.item(iid, "values")
            d = per.setdefault(vals[1], {"score": 0.0, "n": 0})
            d["n"] += 1
            if vals[4] == "1-0":
                d["score"] += 1
            elif vals[4] == "1/2-1/2":
                d["score"] += 0.5
        self._rate_data = per
        self._draw_rates()

    def _open_results(self):
        os.makedirs(self.results_dir, exist_ok=True)
        if sys.platform == "darwin":
            subprocess.Popen(["open", self.results_dir])
        elif sys.platform.startswith("win"):
            os.startfile(self.results_dir)      # noqa
        else:
            subprocess.Popen(["xdg-open", self.results_dir])

    # ---------- 外部入口 / 截图钩子 ----------
    def preset_custom(self, white, black, games):
        self._custom = ("自定义", f"{white} vs {black}", white, black)
        for v in self.group_vars.values():
            v.set(False)
        self.stepper.set(games)
        self._begin(resume=False)

    def debug_run(self):
        for g in ("G1", "G2"):
            self.group_vars[g].set(True)
            self._check_rows[g].sync()
        self.stepper.set(3)
        self._begin(resume=False)
