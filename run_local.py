"""Run EKA's dashboard and API together on this computer."""

import argparse
import os
from pathlib import Path
import sys


def dashboard_directory(root: Path) -> Path:
    for relative in ("eka-animated-frontend/eka-frontend/dist", "eka-frontend/dist"):
        directory = root / relative
        if (directory / "index.html").is_file():
            return directory
    raise FileNotFoundError("The frontend production build is missing. Build eka-frontend or restore its dist directory.")


def attach_dashboard(app, directory: Path) -> None:
    from starlette.responses import HTMLResponse
    from starlette.staticfiles import StaticFiles

    html = (directory / "index.html").read_text(encoding="utf-8")
    if "</head>" not in html:
        raise ValueError("The frontend index.html has no closing head tag.")
    html = html.replace("</head>", '<meta name="eka-api" content="same-origin">\n  </head>', 1)

    async def dashboard(request):
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    # The existing API routes and startup handlers stay on the primary application.
    for route in ("/", "/index.html"):
        app.add_route(route, dashboard, methods=["GET", "HEAD"], include_in_schema=False)
    app.mount("/", StaticFiles(directory=directory), name="dashboard-assets")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000, help="local port (default: 8000)")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    root = Path(__file__).resolve().parent
    directory = dashboard_directory(root)
    backend = root / "eka-backend"
    # Match the backend's normal working directory for relative .env database and manifest paths.
    os.chdir(backend)
    sys.path.insert(0, str(backend))
    try:
        import uvicorn
        from main import app
    except ModuleNotFoundError as exc:
        parser.exit(1, f"EKA could not import {exc.name}. Install eka-backend/requirements.txt using this Python interpreter.\n")
    attach_dashboard(app, directory)
    uvicorn.run(app, host="127.0.0.1", port=args.port, loop="asyncio", http="h11", ws="none")


if __name__ == "__main__":
    main()
