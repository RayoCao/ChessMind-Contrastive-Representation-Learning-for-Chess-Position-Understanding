# AI-Workshop-project-group4

# ChessMind — Setup and Launch Guide

ChessMind is a local AI chess application with a 3D browser interface and a Python backend. It supports **Human vs AI**, **AI vs AI**, and the **Live Match Lab**. The selectable AI levels are **L1 (Novice)**, **L2 (Adept)**, **L3 (Master)**, and **CUSTOM**.

The instructions below work on **Windows** and **macOS**. You do not need to install Node.js, run a separate frontend server, or use Jupyter Notebook.

## 1. Requirements

- **Python 3.10 or newer** (with `pip` and `venv` available).
- A current web browser such as **Chrome**, **Edge**, or **Safari**, with WebGL support for the 3D board.
- Internet access **during the initial Python dependency installation**.

The project's Python runtime dependencies are listed in `requirements.txt` (`chess>=1.10`, which provides the `chess` module). Do **not** copy third-party Python packages into the project folder.

**Important:** Run all commands below **inside the `chessbot` folder**, the directory containing `main.py` and `requirements.txt`.

## 2. Windows installation (first time only)

1. Install Python from [python.org](https://www.python.org/downloads/) if it is not already installed. On Windows, ensure the Python launcher (`py`) is available; adding Python to PATH is also helpful.
2. Download or clone the ChessMind repository and extract it if necessary.
3. Open **PowerShell** or **Command Prompt** in the `chessbot` folder. For example, in File Explorer, navigate into `chessbot`, click the address bar, type `powershell`, and press Enter.
4. Run:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If `py` is not recognized, try `python -m venv .venv` instead. The following command still uses the Python interpreter inside the project-specific environment.

### Windows: start ChessMind

From the same `chessbot` directory, run:

```powershell
.\.venv\Scripts\python.exe main.py
```

Your browser should open automatically. If it does not, open the **local address printed in the terminal**, normally `http://127.0.0.1:8787/`.

## 3. macOS installation (first time only)

1. Install Python 3.10 or newer if it is not available. A Python installation from [python.org](https://www.python.org/downloads/) is suitable; an existing compatible Python may also work.
2. Download or clone the ChessMind repository and extract it if necessary.
3. Open **Terminal**, navigate to the `chessbot` directory (`cd` followed by the folder path), and run:

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
```

### macOS: start ChessMind

From the same `chessbot` directory, run:

```bash
./.venv/bin/python main.py
```

Your browser should open automatically. If it does not, open the **local address printed in Terminal**, normally `http://127.0.0.1:8787/`.

## 4. Daily use (after the first installation)

There is **no need to reinstall dependencies every time**. Open a terminal in `chessbot` and run the appropriate command:

| System | Command |
| --- | --- |
| Windows (PowerShell / Command Prompt) | `.\.venv\Scripts\python.exe main.py` |
| macOS (Terminal) | `./.venv/bin/python main.py` |

Keep the terminal running while using the browser interface. To **stop ChessMind**, return to the terminal and press **Ctrl+C**.

The default port is **8787**. If that port is occupied, ChessMind automatically tries subsequent ports (for example, **8788**). **Always use the URL printed by the program.**

To request a different preferred port:

```bash
# macOS
./.venv/bin/python main.py --port 9000
```

```powershell
# Windows
.\.venv\Scripts\python.exe main.py --port 9000
```

To start the server without automatically opening a browser, add `--no-browser` to the launch command.

## 5. Troubleshooting

**`ModuleNotFoundError: No module named 'chess'` / `ChessMind needs the python-chess rules library`**

Install dependencies using the **same environment** used to launch ChessMind:

```powershell
# Windows
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```bash
# macOS
./.venv/bin/python -m pip install -r requirements.txt
```

**`py` or `python3` is not recognized**

Install a compatible Python version, restart your terminal, and verify it is available (`py -3 --version` on Windows or `python3 --version` on macOS).

**Browser reports that the site cannot be reached**

Confirm the terminal is still running, check its output for the actual port, and open the printed `http://127.0.0.1:<port>/` address. Do not open `web/index.html` directly as a file when you want to use the Python AI engines.

**The browser page loads but the 3D board does not render**

Use an up-to-date browser and enable hardware acceleration/WebGL if available. Refresh the page after the server starts.

**Port already in use**

The server will normally choose another nearby port. Alternatively, launch with `--port 9000` and use the displayed address.

## 6. Optional: run the automated tests

Testing is **not required for normal play**. To run the test suite, first install `pytest` into the project environment:

```powershell
# Windows
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q tests
```

```bash
# macOS
./.venv/bin/python -m pip install pytest
./.venv/bin/python -m pytest -q tests
```

## 7. Project entry points

- `main.py` — **recommended launcher**; starts the local web server and opens the 3D interface.
- `web_app.py` — HTTP server and API used by `main.py`; **do not run separately for normal use**.
- `src/` — chess rules, game control, AI search, and evaluation.
- `web/` — browser interface and bundled frontend assets.
- `requirements.txt` — Python runtime dependencies.
- `tests/` — optional automated tests.

**Distribution note:** This is a **source-code release**, not a standalone `.app` or `.exe`. The recipient must install Python and the listed dependencies once before the first launch.

