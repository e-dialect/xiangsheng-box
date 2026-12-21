#!/usr/bin/env sh
set -eu
export LC_ALL=C
api=${VITE_BACKEND_URL:-}
station=${H5_STATION:-}
# Public browser config only. Validate before generating JavaScript; no
# credentials, query, path, fragments, control characters or JS punctuation.
if [ -n "$api" ]; then
  case "$api" in *[!a-zA-Z0-9.:/-]*) echo "Invalid browser API origin" >&2; exit 1;; esac
  if ! printf '%s\n' "$api" | grep -Eq '^https://([a-zA-Z0-9]([a-zA-Z0-9-]*[a-zA-Z0-9])?\.)+[a-zA-Z0-9]([a-zA-Z0-9-]*[a-zA-Z0-9])?(:[0-9]{1,5})?$|^http://(([a-zA-Z0-9-]+\.)*localhost|127\.0\.0\.1)(:[0-9]{1,5})?$'; then
    echo "Invalid browser API origin (HTTPS required outside localhost)" >&2
    exit 1
  fi
fi
if [ -n "$station" ] && ! printf '%s\n' "$station" | grep -Eq '^[a-z][a-z0-9-]{0,39}$'; then
  echo "Invalid H5 station ID" >&2
  exit 1
fi
case "$station" in *[!a-z0-9-]*) echo "Invalid H5 station ID" >&2; exit 1;; esac
if [ -n "$station" ] && ! grep -Fxq "$station" /etc/box-stations.list; then
  echo "Unregistered H5 station ID" >&2
  exit 1
fi
printf 'window.__BOX_PUBLIC_CONFIG__=Object.freeze({apiOrigin:"%s",station:"%s"});\n' "$api" "$station" > /tmp/box-runtime-config.js
exec nginx -g "daemon off;"
