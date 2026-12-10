"""`apkyard serve` and admin commands (run inside the container with `docker exec`)."""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="apkyard", description="Apkyard server and admin commands")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the server")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    a = p.parse_args(argv)
    if a.cmd == "serve":
        import uvicorn

        from .app import create_app
        from .config import Settings

        st = Settings.from_env()
        uvicorn.run(create_app(st), host=a.host or st.bind, port=a.port or st.port, proxy_headers=False)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
