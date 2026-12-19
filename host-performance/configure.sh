#!/usr/bin/env bash
# Persist host settings using existing Linux configuration mechanisms.
set -euo pipefail
cd -- "$(dirname -- "$0")"
apply=false
if [[ ${1:-} == --apply ]]; then
    apply=true
    shift
fi
if (( $# > 1 )) || [[ ${1:-} == -* ]]; then
    echo "Usage: bash configure.sh [--apply] [active-swap-partition]" >&2
    exit 2
fi
target=/etc/sysctl.d/99-host-memory.conf
if [[ -e $target ]] && ! cmp -s 99-host-memory.conf "$target"; then
    echo "Review existing $target before replacing it." >&2
    exit 1
fi
powerprofilesctl list | grep -E '^[ *]*performance:' >/dev/null
echo "Current power profile: $(powerprofilesctl get) -> performance"
echo "Current swappiness: $(sysctl -n vm.swappiness) -> 10 ($target)"
entry=
if (( $# )); then
    dev=$(realpath -e -- "$1")
    [[ -b $dev && $(lsblk -dnro TYPE "$dev") == part ]] || { echo 'Expected a partition' >&2; exit 1; }
    awk -v d="$dev" '$1==d && $2=="partition" {found=1} END {exit !found}' /proc/swaps ||
        { echo "Only an already active swap partition can be persisted." >&2; exit 1; }
    uuid=$(lsblk -dnro UUID "$dev")
    [[ $uuid =~ ^[[:xdigit:]]{8}-[[:xdigit:]]{4}-[[:xdigit:]]{4}-[[:xdigit:]]{4}-[[:xdigit:]]{12}$ ]] ||
        { echo "Missing or invalid swap UUID." >&2; exit 1; }
    if findmnt --fstab --evaluate -rn -t swap -o SOURCE | grep -Fx "$dev" >/dev/null ||
       awk -v u="UUID=$uuid" -v d="$dev" '($1==u || $1==d) && $3=="swap" {found=1} END {exit !found}' /etc/fstab; then
        echo "$dev already configured in fstab"
    else
        entry="UUID=$uuid none swap sw,nofail,pri=5 0 0"
        echo "Append to /etc/fstab: $entry"
    fi
fi
if ! $apply; then
    echo "Preview only. Use --apply to persist."
    exit 0
fi
sudo -v
if [[ -n $entry ]]; then
    backup="/etc/fstab.before-host-tuning.$(date +%Y%m%d%H%M%S)"
    sudo cp -p -- /etc/fstab "$backup"
    echo "Backup: $backup"
    printf '\n%s\n' "$entry" | sudo tee -a /etc/fstab >/dev/null
    sudo systemctl daemon-reload
fi
sudo install -o root -g root -m 0644 99-host-memory.conf "$target"
sudo sysctl -p "$target"
sudo powerprofilesctl set performance
powerprofilesctl get
swapon --show
