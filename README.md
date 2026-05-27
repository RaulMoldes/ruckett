# docker-test

A minimal "container from scratch" built with plain Bash and Linux primitives — no Docker engine required.
`bash/setup.sh` pulls an Alpine rootfs with `crane` and spawns a new set of namespaces via `unshare` (mount, PID, IPC, cgroup, UTS, net, time).
`bash/inside_ns.sh` then wires up the container: bind-mounting the rootfs, mounting `/proc`, `/sys`, `/dev` (with device nodes), and cgroups, before `pivot_root` and `exec`-ing an isolated shell.
Run with `./bash/setup.sh` (requires `sudo` and `crane`); type `exit` to leave the container.
Educational project demonstrating how container isolation works under the hood.
