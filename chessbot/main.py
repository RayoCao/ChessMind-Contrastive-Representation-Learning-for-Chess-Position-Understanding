"""ChessMind launcher.

Starts the local web application (3D interface + Python chess engine) and opens
the default browser. Everything the browser needs is served from ``web/`` by
the dependency-free server in ``web_app.py``.

    python main.py                 # http://127.0.0.1:8787
    python main.py --port 9000     # prefer another port
    python main.py --no-browser    # headless / server only
"""

from __future__ import annotations

import os
import sys

CHESSBOT_DIR = os.path.dirname(os.path.abspath(__file__))
if CHESSBOT_DIR not in sys.path:
    sys.path.insert(0, CHESSBOT_DIR)

try:
    import chess  # noqa: F401
except ModuleNotFoundError:  # pragma: no cover - friendly setup message
    print(
        "\n  ChessMind needs the python-chess rules library.\n"
        "  Install it with:\n\n"
        "      %s -m pip install -r requirements.txt\n" % sys.executable
    )
    raise SystemExit(1)


def main(argv=None):
    from web_app import main as serve_main
    return serve_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
