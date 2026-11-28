# ChessMind 前端与最终后端整合（2026-11-28）

本交付包以 `feature/mcts-v3-integration` 的后端代码为基础，叠加已通过 226 passed / 1 skipped 的 `CUSTOM` 最终入口补丁；来自 E 包的 `src/board.py`、`src/game.py`、`src/engine.py`、`src/search.py`、`src/evaluate.py`、`src/mcts.py` 等旧后端**均未采用**。

## 启动 3D Web GUI（默认）

在 `chessbot` 文件夹里运行 `python -m pip install -r requirements.txt`，然后运行 `python main.py`，会在本机浏览器打开 `http://127.0.0.1:8787`。在「人机对战」选 **CUSTOM 自创算法**，使用真正的 Python v3 Prior-only 引擎。

macOS Tkinter 桌面版是备选入口：`python main_gui.py`（需要当前 Python 含 tkinter）。

**注意**：直接打开静态 HTML 或加 `?engine=offline` 时，是 JavaScript 简化演示模式，不会执行最终 Python v3。务必运行 `python main.py` 进行真实联调，页面状态栏应显示 `Engine online`。

Position DNA 为 E 的额外展示功能，需要 `numpy` 才能启用；对局核心只需 `python-chess`。也可以 `python -m pip install numpy` 安装。

## 验收（在 Jupyter Notebook，工作目录为 chessbot）

```python
import pytest
pytest.main(["-q", "tests/test_gui_custom_wiring.py"])
pytest.main(["-q", "tests"])
from src.engine import LEVEL_LABELS, build_engine
print(LEVEL_LABELS)
print(build_engine("CUSTOM").describe())
```

实际玩一局：选 CUSTOM，走 e2e4，等待 AI 回应，检查棋盘更新、落子记录、终局、悔棋。实验页 G3 仍标记为**历史实验 v1**，不代表当前 CUSTOM 引擎。

## 文件与变更范围

只从 E 包复制 `web/`、`assets/`、`models/`、`web_app.py`、`main.py`、`main_gui.py`、`src/ui_tk.py`、`src/backend.py`、`src/web_session.py`、`src/contrastive.py` 和前端测试。其余核心后端文件以原 feature 分支为准，CUSTOM 入口以最近通过测试的补丁为准。未修改原始 G1–G5 实验结果。

由于当前验收容器没有安装 `python-chess`，本地只进行了代码语法、JavaScript 模块解析和静态接口检查；真实后端连接测试需在本机运行上述 pytest 和打开 3D GUI 后完成。
