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
    k = sub.add_parser("create-key", help="make an API key for an account and print it once")
    k.add_argument("--email", required=True)
    k.add_argument("--name", default="CLI")
    k.add_argument("--read", action="store_true", help="a key that can only read")
    rp = sub.add_parser("reset-password", help="print a one-time password reset link (48 hours)")
    rp.add_argument("--email", required=True)
    a = p.parse_args(argv)
    if a.cmd == "serve":
        import uvicorn

        from .app import create_app
        from .config import Settings

        st = Settings.from_env()
        uvicorn.run(create_app(st), host=a.host or st.bind, port=a.port or st.port, proxy_headers=False)
        return 0
    from .auth import Auth
    from .config import Settings
    from .db import DB

    st = Settings.from_env()
    auth = Auth(DB(st.data / "apkyard.sqlite"))
    user = auth.find_user(a.email)
    if not user:
        print(f"No account with the email {a.email}.", file=sys.stderr)
        return 2
    if a.cmd == "create-key":
        raw, _ = auth.issue(user["id"], "key", a.name, "read" if a.read else "full")
        auth.log(user["id"], "API key created", f"{a.name} (CLI)")
        print(raw)
        return 0
    if a.cmd == "reset-password":
        raw, _ = auth.create_link("reset", user["id"], user_id=user["id"])
        print(f"Open /app/#/reset/{raw} on your server within 48 hours to set a new password.")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
