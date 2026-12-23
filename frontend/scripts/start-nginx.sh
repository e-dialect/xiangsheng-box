#!/usr/bin/env sh
set -eu
export LC_ALL=C
api=${VITE_BACKEND_URL:-}
station=${H5_STATION:-}
# Public browser config only. Validate before generating JavaScript; no
# credentials, query, fragments, control characters or JS punctuation.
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
# Only a public HTTPS directory is permitted. Never embed signed links or
# credentials. Keep the original runtime payload when the setting is absent.
audio=${VITE_PINYIN_AUDIO_BASE_URL:-}
media=''
if [ -n "$audio" ]; then
  case "$audio" in *[!a-zA-Z0-9.:_~/-]*|*/./*|*/../*|*/..|*/.) echo "Invalid pinyin audio directory" >&2; exit 1;; esac
  if ! printf '%s\n' "$audio" | grep -Eq '^https://([a-zA-Z0-9]([a-zA-Z0-9-]*[a-zA-Z0-9])?\.)+[a-zA-Z0-9]([a-zA-Z0-9-]*[a-zA-Z0-9])?(:[0-9]{1,5})?(/[a-zA-Z0-9._~-]+)*/?$'; then
    echo "Invalid pinyin audio directory" >&2
    exit 1
  fi
  host=${audio#https://}
  host=${host%%/*}
  case "$host" in
    *:*) port=${host##*:}
      if [ "$port" -lt 1 ] || [ "$port" -gt 65535 ]; then
        echo "Invalid pinyin audio port" >&2
        exit 1
      fi;;
  esac
  media=$(printf ',"pinyinAudioBase":"%s"' "$audio")
fi
printf 'window.__BOX_PUBLIC_CONFIG__=Object.freeze({apiOrigin:"%s",station:"%s"%s});\n' "$api" "$station" "$media" > /tmp/box-runtime-config.js
exec nginx -g "daemon off;"
