#!/bin/bash
# Runs on the Mac: opens the app that lives on the server through an encrypted tunnel. Closing this window closes only the view; trading goes on.
#   tools/server/open.sh ubuntu@서버주소 [열쇠파일]
set -euo pipefail
WHO=${1:?"쓰는 법: tools/server/open.sh ubuntu@서버주소 [열쇠파일]"}; KEY=${2:-}
OPT=(${BRAIN_SSH_CONFIG:+-F "$BRAIN_SSH_CONFIG"}); [ -n "$KEY" ] && OPT+=(-i "$KEY" -o IdentitiesOnly=yes)
# The server answers only to this exact address, so the Mac's own app must be closed first. That also keeps two copies from trading one account.
if nc -z 127.0.0.1 18419 2>/dev/null; then echo "이 맥의 브레인 트레이딩이 켜져 있습니다. 먼저 끈 뒤 다시 여세요."; exit 1; fi
( for i in $(seq 40); do sleep .5; if nc -z 127.0.0.1 18419 2>/dev/null; then [ -n "${BRAIN_NO_BROWSER:-}" ] || open "http://127.0.0.1:18419/cash"; break; fi; done ) &
echo "서버의 앱을 엽니다. 이 창을 닫아도 서버의 매매는 계속됩니다."
exec ssh -N -L 127.0.0.1:18419:127.0.0.1:18419 -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 "${OPT[@]}" "$WHO"
