from __future__ import annotations

import ctypes
import logging
import os
import shutil
import subprocess
import uuid
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

RUCKETT_DIR = Path("/var/lib/ruckett")

# errno is thread-local in C. Provide this flag to ensure we are able
# to capture errors originated from lib-c API.
#
# Unsetting it means ctypes.get_errno() would return garbage after a failed syscall.
_libc = ctypes.CDLL("libc.so.6", use_errno=True)

# On x86_64, pointers are 64-bit wide.
# If argtypes is ommitted, ctypes assumes Int32 by default.
_libc.mount.argtypes = [
    ctypes.c_char_p,  # source
    ctypes.c_char_p,  # target
    ctypes.c_char_p,  # filesystemtype
    ctypes.c_ulong,  # mountflags
    ctypes.c_void_p,  # data
]
_libc.mount.restype = ctypes.c_int


## Refer to: https://www.man7.org/linux/man-pages/man2/mount.2.html
MS_BIND = 0x1000
MS_REC = 0x4000
MS_SLAVE = 1 << 19
MS_PRIVATE = 1 << 18
MS_RDONLY = 1


def _mount(
    source: str,
    target: str,
    fs_type: str = "",
    flags: int = 0,
    data: str | None = None,
) -> None:
    src = source.encode() if source else None
    tgt = target.encode()
    fst = fs_type.encode() if fs_type else None
    opts = data.encode() if data else None

    ret = _libc.mount(src, tgt, fst, flags, opts)
    if ret != 0:
        errno = ctypes.get_errno()
        raise OSError(errno, f"mount({source!r} -> {target!r}): {os.strerror(errno)}")


# This is better than os.path.is_mount() since the os library version
# compares st_dev of the path with the one of the parent.
# This means if we try to bind mount path /home/foo into /home/foo; both share
# the same device (since the are the same directory), and os.path.is_mount() would not detect it.
def _is_mounted(path: Path | str) -> bool:
    target = str(Path(path).resolve())
    try:
        with open("/proc/self/mountinfo") as f:
            for line in f:
                # field 4 is the mount point
                parts = line.split()
                if len(parts) > 4 and parts[4] == target:
                    return True
    except OSError:
        pass
    return False


## Idempotently mount the source on the target
def _mount_once(
    source: str,
    target: Path,
    fs_type: str = "",
    flags: int = 0,
    data: str | None = None,
) -> None:
    target.mkdir(parents=True, exist_ok=True)
    if _is_mounted(target):
        logger.debug("already mounted, skipping: %s", target)
        return
    logger.info("mounting: %s", target)
    _mount(source, str(target), fs_type, flags, data)


## mknod
def _make_node(path: Path, mode: int, dev_type: str, major: int, minor: int) -> None:
    if path.exists():
        return
    # os.mknod receives a single integer mode that codifies the permissions and the type of file.
    type_flag = {
        "c": 0x2000,  ## Character device S_IFCHR
        # Block device S_IFBLK
        "b": 0x6000,
    }[dev_type]
    ## Create a device, major is the driver and minor specifies whuch specific instance of that driver to use.
    device = os.makedev(major, minor)
    ## The OR gate here combines the type flag with the permissions in a single integer.
    os.mknod(path, type_flag | mode, device)
    # Generally use 0o666 for these devices [r+w]
    os.chown(path, 0, 0)  # make root be the owner.


@dataclass
class Container:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    image: str = "alpine:3"

    @property
    def container_dir(self) -> Path:
        return RUCKETT_DIR / self.id

    @property
    def rootfs(self) -> Path:
        return self.container_dir / "rootfs"

    def _pull_rootfs(self) -> None:
        """
        Downloads the OCI image and extracts its filesystem into the rootfs directory.

        Equivalent bash:
            crane export alpine:3 - | tar -xC "$ROOTFS_DIR"

        Two Popen processes are chained instead of shell=True because:
            - shell=True spawns an intermediate /bin/sh process and only captures
            tar's returncode, not crane's.
            - With Popen we check both returncodes independently.

        crane export <image> -:
        Pulls the image from the registry and writes it as a tar stream to stdout.
        "-" tells crane to write to stdout instead of a file.
        """
        if (self.rootfs / "etc" / "os-release").exists():
            logger.info("[%s] rootfs already exists, skipping pull", self.id)
            return

        if shutil.which("crane") is None:
            raise RuntimeError("crane is not installed")

        logger.info("[%s] pulling %s ...", self.id, self.image)

        # Popen launches the process without waiting for it to finish (unlike run()).
        # stdout=PIPE creates an anonymous pipe; crane writes into it.
        crane = subprocess.Popen(
            ["crane", "export", self.image, "-"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        # tar reads from stdin=crane.stdout (the read end of the pipe).
        # The kernel connects both file descriptors through the OS pipe.
        tar = subprocess.Popen(
            ["tar", "-xC", str(self.rootfs)],
            stdin=crane.stdout,
            stderr=subprocess.PIPE,
        )

        # Close crane.stdout in the parent process after handing it to tar.
        # If we don't, the pipe has two readers (parent + tar). When crane exits,
        # tar only receives EOF once ALL readers have closed their copy —
        # without this, tar blocks indefinitely.
        if crane.stdout:
            crane.stdout.close()

        # Wait for both processes and capture stderr for error reporting.
        # communicate() instead of wait() to avoid a deadlock: if stderr fills
        # the OS pipe buffer (~64KB on Linux), the child blocks on write()
        # and the parent blocks on wait() — neither makes progress.
        # communicate() drains the pipe concurrently while waiting.
        _, tar_err = tar.communicate()
        _, crane_err = crane.communicate()

        if crane.returncode != 0:
            raise RuntimeError(
                f"crane failed (code {crane.returncode}): {crane_err.decode().strip()}"
            )
        if tar.returncode != 0:
            raise RuntimeError(
                f"tar failed (code {tar.returncode}): {tar_err.decode().strip()}"
            )

        self._write_etc()

    def _write_etc(self) -> None:
        hostname = f"ruckett-{self.id[:8]}"
        (self.rootfs / "etc" / "hostname").write_text(hostname + "\n")
        (self.rootfs / "etc" / "hosts").write_text(
            f"127.0.0.1  localhost {hostname}\n"
            f"::1        localhost ip6-localhost ip6-loopback\n"
        )
        src = Path("/etc/resolv.conf")
        dst = self.rootfs / "etc" / "resolv.conf"
        if src.exists():
            shutil.copy2(src, dst)

    def prepare_mounts(self) -> None:
        """Set up all bind/pseudo mounts for the container rootfs."""
        rootfs = self.rootfs

        # make host mount tree rslave so our mounts don't leak out
        _mount("none", "/", flags=MS_SLAVE | MS_REC)

        # bind-mount rootfs onto itself so pivot_root works
        if not _is_mounted(rootfs):
            logger.info("[%s] bind-mounting rootfs", self.id)
            _mount(str(rootfs), str(rootfs), flags=MS_BIND | MS_REC)
        _mount("none", str(rootfs), flags=MS_PRIVATE)

        # /proc
        _mount_once("proc", rootfs / "proc", fs_type="proc")

        # /dev
        _mount_once(
            "tmpfs",
            rootfs / "dev",
            fs_type="tmpfs",
            data="nosuid,strictatime,mode=0755,size=65536k",
        )
        self._make_devices()

        # /dev/pts
        _mount_once(
            "devpts",
            rootfs / "dev" / "pts",
            fs_type="devpts",
            data="newinstance,ptmxmode=0666,mode=0620",
        )
        (rootfs / "dev" / "ptmx").symlink_to("/dev/pts/ptmx")

        # /dev/mqueue
        _mount_once(
            "mqueue",
            rootfs / "dev" / "mqueue",
            fs_type="mqueue",
            data="nosuid,nodev,noexec",
        )

        # /dev/shm
        _mount_once(
            "tmpfs",
            rootfs / "dev" / "shm",
            fs_type="tmpfs",
            data="nosuid,nodev,noexec,mode=1777,size=67108864",
        )

        # /sys
        _mount_once(
            "sysfs",
            rootfs / "sys",
            fs_type="sysfs",
            flags=MS_RDONLY,
            data="nosuid,nodev,noexec",
        )

        # /sys/fs/cgroup
        _mount_once(
            "cgroup2",
            rootfs / "sys" / "fs" / "cgroup",
            fs_type="cgroup2",
            flags=MS_RDONLY,
            data="nosuid,nodev,noexec",
        )

    def _make_devices(self) -> None:
        dev = self.rootfs / "dev"
        nodes = [
            ("null", 0o666, "c", 1, 3),
            ("zero", 0o666, "c", 1, 5),
            ("full", 0o666, "c", 1, 7),
            ("random", 0o666, "c", 1, 8),
            ("urandom", 0o666, "c", 1, 9),
            ("tty", 0o666, "c", 5, 0),
        ]
        for name, mode, dtype, major, minor in nodes:
            _make_node(dev / name, mode, dtype, major, minor)

        symlinks = {
            "fd": "/proc/self/fd",
            "stdin": "/proc/self/fd/0",
            "stdout": "/proc/self/fd/1",
            "stderr": "/proc/self/fd/2",
            "core": "/proc/kcore",
        }
        for name, target in symlinks.items():
            link = dev / name
            if not link.exists():
                link.symlink_to(target)

    def pivot_root(self) -> None:
        """
        Switch root to self.rootfs. Must be called inside the new mount namespace
        and after prepare_mounts().
        """
        rootfs = self.rootfs
        old_root = rootfs / ".oldroot"
        old_root.mkdir(exist_ok=True)

        os.chdir(rootfs)

        # pivot_root(new_root, put_old)
        _libc.syscall.restype = ctypes.c_long
        NR_pivot_root = 155  # x86_64
        ret = _libc.syscall(
            ctypes.c_long(NR_pivot_root),
            ctypes.c_char_p(b"."),
            ctypes.c_char_p(b".oldroot"),
        )
        if ret != 0:
            errno = ctypes.get_errno()
            raise OSError(errno, f"pivot_root failed: {os.strerror(errno)}")

        os.chdir("/")

    def run(self) -> None:
        self.setup_rootfs()

        env = {
            **os.environ,
            "CONTAINER_ID": self.id,
            "CONTAINER_DIR": str(self.container_dir),
            "ROOTFS_DIR": str(self.rootfs),
        }

        cmd = [
            "unshare",
            "--mount",
            "--pid",
            "--fork",
            "--ipc",
            "--cgroup",
            "--uts",
            "--net",
            "--time",
            "python3",
            "-m",
            "ruckett.inside_ns",
            "--container-id",
            self.id,
        ]
        logger.info("[%s] spawning namespace", self.id)
        subprocess.run(cmd, env=env, check=True)
