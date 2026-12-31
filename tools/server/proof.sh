#!/bin/bash
# Runs on the Mac: asks the server itself, with its own clock, whether prices and trials went on while this Mac was away.
#   tools/server/proof.sh ubuntu@서버주소 [열쇠파일]
# Run it once, close the lid for a while, run it again: the times must have moved on.
set -euo pipefail
WHO=${1:?"쓰는 법: tools/server/proof.sh ubuntu@서버주소 [열쇠파일]"}; KEY=${2:-}
OPT=(${BRAIN_SSH_CONFIG:+-F "$BRAIN_SSH_CONFIG"}); [ -n "$KEY" ] && OPT+=(-i "$KEY" -o IdentitiesOnly=yes)
ssh "${OPT[@]}" "$WHO" 'uptime -p; for s in brain-trading fly-research fly-watch; do echo "$s $(systemctl is-active $s)"; done; cd /opt/brain-trading; sudo -u brain /opt/brain-trading-python/bin/python -B -m cloud.run /var/lib/brain-trading/research --proof'
