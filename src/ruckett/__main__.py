from __future__ import annotations

import argparse
import json
import logging
import sys

from .container import RUCKETT_DIR, Container

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def cmd_create(args: argparse.Namespace) -> None:
    c = Container(image=args.image)
    logger.info("creating container %s", c.id)
    c._pull_rootfs()
    # persist metadata
    meta = c.container_dir / "meta.json"
    meta.write_text(json.dumps({"id": c.id, "image": c.image}))
    print(c.id)


def cmd_run(args: argparse.Namespace) -> None:
    meta_path = RUCKETT_DIR / args.container_id / "meta.json"
    if not meta_path.exists():
        sys.exit(f"container not found: {args.container_id}")
    meta = json.loads(meta_path.read_text())
    c = Container(**meta)
    c.run()


def cmd_list(_args: argparse.Namespace) -> None:
    if not RUCKETT_DIR.exists():
        print("no containers")
        return
    for entry in sorted(RUCKETT_DIR.iterdir()):
        meta = entry / "meta.json"
        if meta.exists():
            m = json.loads(meta.read_text())
            print(f"{m['id']}  {m['image']}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="ruckett")
    sub = parser.add_subparsers(dest="command", required=True)

    p_create = sub.add_parser("create", help="create a new container")
    p_create.add_argument("--image", default="alpine:3")
    p_create.set_defaults(func=cmd_create)

    p_run = sub.add_parser("run", help="run an existing container")
    p_run.add_argument("container_id")
    p_run.set_defaults(func=cmd_run)

    p_list = sub.add_parser("list", help="list containers")
    p_list.set_defaults(func=cmd_list)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
