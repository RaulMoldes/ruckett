from __future__ import annotations

import argparse
import logging
import os
import subprocess

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--container-id", required=True)
    args = parser.parse_args()

    # import here so the module works standalone after pip install
    from ruckett.container import RUCKETT_DIR, Container

    container_dir = RUCKETT_DIR / args.container_id
    if not container_dir.exists():
        raise RuntimeError(f"container dir not found: {container_dir}")

    c = Container(id=args.container_id)

    # prepare mounts (we're in a private mount namespace now) ---
    c.prepare_mounts()

    # pivot_root
    c.pivot_root()

    # clean up old root
    # We're now chrooted; old host root is at /.oldroot
    subprocess.run(["mount", "--make-rslave", "/"], check=True)
    subprocess.run(["umount", "-l", "/.oldroot"], check=True)
    os.rmdir("/.oldroot")

    # hostname
    hostname_file = "/etc/hostname"
    if os.path.exists(hostname_file):
        with open(hostname_file) as f:
            hostname = f.read().strip()
        os.system(f"hostname {hostname}")

    logger.info("namespace ready — container %s", args.container_id)

    # exec shell
    clean_env = {
        "HOME": "/root",
        "TERM": os.environ.get("TERM", "xterm"),
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    }
    os.execvpe("/bin/sh", ["/bin/sh"], clean_env)


if __name__ == "__main__":
    main()
