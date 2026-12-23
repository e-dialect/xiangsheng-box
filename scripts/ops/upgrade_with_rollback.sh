#!/bin/sh
set -eu
exec "${PYTHON:-python3}" "$(dirname "$0")/../release_volume.py" upgrade_with_rollback "$@"
