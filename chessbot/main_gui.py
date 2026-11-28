"""启动器：只负责开窗口 + 在三个页面之间切换。

页面里画什么，全部在 src/ui_tk.py 里，归 E 负责。
这个文件写完就不再改；要加第四个页面，才需要动它。
"""
import json
import os
import tkinter as tk

from src.ui_tk import HomePage, BoardPage, LabPage

BG = "#1e1e24"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("AI Chess Bot")
        self.geometry("1280x800")
        self.minsize(1024, 700)
        self.configure(bg=BG)

        container = tk.Frame(self, bg=BG)
        container.pack(fill="both", expand=True)

        self.pages = {}
        for name, cls in (("home", HomePage), ("board", BoardPage), ("lab", LabPage)):
            page = cls(container, self)
            page.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.pages[name] = page

        self.show("home")

    def show(self, name):
        """切页：把某一页提到最上层。"""
        self.pages[name].tkraise()


def _selftest(app):
    """打包自检：模拟真实点击并输出报告（CHESSBOT_SELFTEST=1）。"""
    rep = {}
    try:
        # ── 路径 A：从首页点卡片进入对局页 ──
        hp = app.pages["home"]
        app.show("home")
        app.update(); app.update_idletasks()
        rep["home_mapped"] = bool(hp.winfo_ismapped())
        rep["home_children"] = [type(c).__name__ for c in hp.winfo_children()]
        big = hp._big_card
        rep["big_card"] = [big.winfo_width(), big.winfo_height(),
                           big.winfo_rootx(), big.winfo_rooty()]
        rep["big_bind"] = str(big.bind())
        # 点卡片标题处
        big.event_generate("<Button-1>", x=80, y=30)
        app.update(); app.update_idletasks()
        bp = app.pages["board"]
        rep["board_mapped_after_click"] = bool(bp.winfo_ismapped())
        app.show("board")
        app.update(); app.update_idletasks()
        app.update()
        app.update_idletasks()
        rep["canvas"] = [bp.canvas.winfo_width(), bp.canvas.winfo_height()]
        rep["geo_n"] = len(bp._geo)
        rep["board_img"] = bool(bp._board_imgs.get("white"))
        rep["pieces_loaded"] = sum(1 for r in range(8)
                                   for im in bp._p3d[r].values() if im)
        rep["capfx"] = len(bp._capfx)
        rep["r3d_dir"] = bp._r3d_dir if hasattr(bp, "_r3d_dir") else "?"
        g = bp._geo.get("e2")
        rep["e2"] = g
        if g:
            # 走子之前先测「点棋子头部」（3D 立体棋子的视觉位置高于地面格）
            from src import backend as _b
            grid2, _ = _b.get_board()
            gg = bp._sq_geo(6, 4)
            if grid2[6][4] and gg:
                im2 = bp._p3d[gg["row"]][grid2[6][4]]
                pxx, pyy = bp._piece_top_left(grid2[6][4], gg, im2)
                rep["hit_piece_head"] = bp._hit(int(pxx + im2.width() / 2),
                                               int(pyy + im2.height() * 0.2))
            bp.canvas.event_generate("<Button-1>", x=int(g["cx"]), y=int(g["cy"]))
            app.update()
            rep["selected"] = bp.selected
            rep["legal"] = bp.legal
            if bp.selected:
                # 点落点"圆点的绘制位置"（ay-0.3w），而非地面格中心——
                # 3D 透视下地面中心会串格，这正是"棋子点开后走不了"的根因
                g4 = bp._geo.get("e4")
                dot_x = int(g4["ax"])
                dot_y = int(g4["ay"] - g4["w"] * 0.30)
                rep["dot_hit"] = bp._hit_legal_dot(dot_x, dot_y)
                bp.canvas.event_generate("<Button-1>", x=dot_x, y=dot_y)
                app.update()
                rep["ply"] = len(bp.ply_hist)
        from src import backend
        rep["records"] = [r["san"] for r in backend.move_records()]
        # 实验组可用性：G4/G5 曾因探测函数用错而误判成「引擎未交付」被置灰，
        # 这里从打包产物里实测一次，防止回归。
        try:
            avail = backend.available_groups()
            rep["groups"] = {g: ok for g, (ok, _why) in avail.items()}
            rep["groups_why"] = {g: why for g, (_ok, why) in avail.items()}
        except Exception:
            import traceback as _tb
            rep["groups_error"] = _tb.format_exc()
        # 末尾检查：淡入遮罩是否已销毁、真实鼠标命中是否直达棋盘
        ovs = [c for c in bp.winfo_children()
               if type(c).__name__ == "Canvas"]
        rep["overlay_canvases_left"] = len(ovs)
        g0 = bp._geo.get("e2")
        if g0:
            rx = bp.canvas.winfo_rootx() + int(g0["cx"])
            ry = bp.canvas.winfo_rooty() + int(g0["cy"])
            top = bp.winfo_containing(rx, ry)
            rep["hit_test_top"] = type(top).__name__
            rep["hit_test_is_canvas"] = bool(top is bp.canvas)
    except Exception:
        import traceback
        rep["error"] = traceback.format_exc()
    with open("/tmp/chessbot_selftest.txt", "w", encoding="utf-8") as f:
        f.write(json.dumps(rep, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    _app = App()
    if os.environ.get("CHESSBOT_SELFTEST"):
        _app.update()
        _app.update_idletasks()
        # 走真实事件循环（after 回调需要它才能执行）
        _app.after(1200, lambda: (_selftest(_app), _app.destroy()))
        _app.mainloop()
    else:
        _app.mainloop()
