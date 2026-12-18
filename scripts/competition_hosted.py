"""Offline competition invitation admin and non-public gateway launcher."""

import argparse
from pathlib import Path

from backend.hosted_config import PAUSE_MARKER, ROOT_MARKER, checked_root, issue_invite, storage_layout


def initialize(root):
    if not root.is_absolute() or root.resolve() != root:
        raise ValueError("Use an absolute dedicated directory without links.")
    if not root.exists():
        # Validate the intended location before creation.
        if any((parent / ".git").exists() for parent in root.parents) or "checkpoints" in root.parts:
            raise ValueError("Hosted storage must be outside repository and checkpoint directories.")
        root.mkdir(mode=0o700)
    checked_root(root)
    if any(root.iterdir()):
        raise ValueError("Initialize only an empty directory.")
    for name in ("invites", "workspaces"):
        (root / name).mkdir(mode=0o700)
    (root / ROOT_MARKER).write_bytes(b"v1")


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("initialize", "invite", "pause", "resume"):
        sub = commands.add_parser(command)
        sub.add_argument("root", type=Path)
        if command == "invite":
            sub.add_argument("--ttl", type=int, default=86400)
    commands.add_parser("serve")
    args = parser.parse_args()
    if args.command == "initialize":
        initialize(args.root)
    elif args.command == "invite":
        # Display once to an authorized local administrator. Keep out of logs.
        print(issue_invite(args.root, args.ttl))
    elif args.command in {"pause", "resume"}:
        storage_layout(args.root)
        marker = args.root / PAUSE_MARKER
        if args.command == "pause":
            with marker.open("x"):
                pass
        else:
            marker.unlink()
    else:
        import uvicorn
        from backend.hosted import create_hosted_app

        uvicorn.run(create_hosted_app(), host="127.0.0.1", port=8000, workers=1,
                    proxy_headers=False, access_log=False, limit_concurrency=24,
                    timeout_keep_alive=5, timeout_graceful_shutdown=30)


if __name__ == "__main__":
    main()
