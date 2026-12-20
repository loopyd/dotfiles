# Host performance settings

From the repository root, select this optional component independently or
add `--with-host-performance` to a normal bootstrap install. It requires
`powerprofilesctl` with a performance profile, `sysctl` and sudo for changes.
It runs before EasyLlama and creates no service.

```bash
./bootstrap.sh install --only host-performance --dry-run
./bootstrap.sh install --only host-performance
./bootstrap.sh check --only host-performance
./bootstrap.sh update --only host-performance
```

Bootstrap leaves disk swap and zram configuration untouched. Like the other
configuration components, uninstall removes the lifecycle receipt and retains
system configuration. Follow the rollback steps below to change the host back.

From this directory run `bash configure.sh` to preview and `bash configure.sh --apply`
to persist the performance profile through the existing power-profiles-daemon and
set swappiness through sysctl.d. The changes apply to all workloads and survive
reboot. The performance profile can increase power consumption and fan noise.
Lower swappiness can evict file-backed weights sooner. Benchmark with the default
value as well. If a temporary tuning tool is running, restore it before applying.

To also persist an existing, active swap partition, pass its device as the last
argument to both commands. Check `swapon --show` first. The script backs up fstab
before appending the UUID and leaves the existing swapfile alone. It never
formats a device. Keep the backup path printed during installation.

Optional compressed swap uses the distribution's systemd-zram-generator package.
If no other zram manager is active, install the package and copy
`zram-generator.conf` to `/etc/systemd/zram-generator.conf` after reviewing any
existing configuration, then reboot. Verify with `swapon --show`. This option
does not install a custom service. Reassess swappiness if using compressed swap.

To roll back, select the previous profile with `powerprofilesctl set balanced`
(or the original profile), remove only the sysctl drop-in installed here and use
`sudo sysctl -w vm.swappiness=60` if 60 was the original value. Remove only the
added swap line with `sudoedit /etc/fstab`. If installed, remove the optional
zram configuration. Reboot to let the swap configuration take effect.

CPU affinity and memory.low are workload-specific. This host configuration
leaves scheduling, container limits and filesystem drivers unchanged.
