#!/bin/bash
# Saves X's live stream address (Media Studio → Producer → Sources: RTMP server URL and stream key)
# on the stream server as SEJMOMAT_RTMP_X in /etc/sejmomat-live.env, beside YouTube's SEJMOMAT_RTMP.
# Run it on a computer that can ssh to the server: the key is typed here (hidden) and sent over ssh's
# stdin, so it lands in no command line, shell history or log. A copy of the old file is kept as
# /etc/sejmomat-live.env.bak. Usage: tools/vps/set-x-rtmp.sh [ssh-host, default sejmomat-vps]
set -euo pipefail
HOST="${1:-sejmomat-vps}"

read -rp "X RTMP server URL (e.g. rtmps://…/x): " URL
read -rsp "X stream key (hidden): " KEY; echo
URL="${URL%/}"
[[ "$URL" =~ ^rtmps?:// ]] || { echo "The URL should start with rtmp:// or rtmps://"; exit 1; }
[[ -n "$KEY" && "$KEY" != *[[:space:]]* ]] || { echo "Empty key, or a key with spaces"; exit 1; }

printf '%s/%s\n' "$URL" "$KEY" | ssh "$HOST" 'set -e
  read -r VALUE
  F=/etc/sejmomat-live.env
  cp -p "$F" "$F.bak"
  grep -v "^SEJMOMAT_RTMP_X=" "$F.bak" > "$F.new" || true
  printf "SEJMOMAT_RTMP_X=%s\n" "$VALUE" >> "$F.new"
  chmod --reference="$F.bak" "$F.new"; chown --reference="$F.bak" "$F.new"
  mv "$F.new" "$F"
  echo "saved: $(grep -o "^SEJMOMAT_RTMP_X=rtmps\?://[^/]*" "$F")/… in $F (old copy: $F.bak)"'
