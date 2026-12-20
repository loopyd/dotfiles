#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export INSTALL_LIB_TAG=host-performance
source "${SCRIPT_DIR}/delib.sh"
CONFIG_DIR="${SCRIPT_DIR}/../host-performance"

usage() {
    printf '%s\n' 'Select performance power mode and vm.swappiness=10 using native host configuration.' \
        'Uninstall retains system settings. See host-performance/README.md for rollback.'
}

parse_args() {
    [[ $# == 0 ]] || { err "Unknown option: $1"; return 2; }
}

check_host_performance() {
    require_commands cmp sysctl powerprofilesctl
    cmp -s "${CONFIG_DIR}/99-host-memory.conf" /etc/sysctl.d/99-host-memory.conf ||
        { err 'Expected /etc/sysctl.d/99-host-memory.conf is missing or differs'; return 1; }
    [[ "$(sysctl -n vm.swappiness)" == 10 ]] || { err 'Expected vm.swappiness=10'; return 1; }
    [[ "$(powerprofilesctl get)" == performance ]] || { err 'Expected performance power profile'; return 1; }
}

main() {
    require_commands cmp sysctl powerprofilesctl
    if check_host_performance >/dev/null 2>&1; then
        log 'Host settings already match'
        return
    fi
    bash "${CONFIG_DIR}/configure.sh" --apply
    check_host_performance
}

lifecycle_dispatch host-performance "$@"
