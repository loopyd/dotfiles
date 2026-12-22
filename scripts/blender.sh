#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export INSTALL_LIB_TAG=blender
# shellcheck source=scripts/delib.sh
source "${SCRIPT_DIR}/delib.sh"

if [[ "${1:-}" =~ ^(install|update)$ && "$#" == 1 && ! -e /usr/local/blender ]]; then
    require_commands uv python3
    require_apt_environment
    apt_install_missing ca-certificates curl xz-utils libxi6 libxrender1 libxrandr2 libxcursor1 libxinerama1 libfreetype6
fi
exec python3 -B "${SCRIPT_DIR}/blender.py" "$@"
