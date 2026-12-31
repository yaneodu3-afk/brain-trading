#!/bin/bash
# Runs on the Mac: packs the program (never keys, never books) and installs it on the server.
#   tools/server/send.sh ubuntu@서버주소 [열쇠파일]
set -euo pipefail
WHO=${1:?"쓰는 법: tools/server/send.sh ubuntu@서버주소 [열쇠파일]"}; KEY=${2:-}; ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OPT=(-o StrictHostKeyChecking=accept-new ${BRAIN_SSH_CONFIG:+-F "$BRAIN_SSH_CONFIG"}); [ -n "$KEY" ] && OPT+=(-i "$KEY" -o IdentitiesOnly=yes)
if ssh -n "${OPT[@]}" "$WHO" 'systemctl is-active -q brain-trading'; then
  echo "서버에 앱이 이미 켜져 있습니다. 새로 설치하면 서버의 실제 매매가 멈추고 거래소 키가 지워집니다. 장부는 남습니다."
  read -r -p "계속하려면 '새로 설치'라고 적으세요: " OK; [ "$OK" = "새로 설치" ] || { echo "그만두었습니다."; exit 1; }
fi
BOX=$(mktemp -d); trap 'rm -rf "$BOX"' EXIT
( cd "$ROOT"; COPYFILE_DISABLE=1 tar --no-xattrs --no-mac-metadata -czf "$BOX/app.tgz" --exclude '__pycache__' --exclude '.DS_Store' --exclude '.env*' --exclude '*.sqlite3*' --exclude 'ai-key.json' app.py requirements.txt engine cloud web models fixtures )
if tar -tzf "$BOX/app.tgz" | grep -qE '(^|/)(\.env|state/|ai-key\.json)|\.sqlite3'; then echo "묶음에 개인 자료가 섞여 멈췄습니다."; exit 1; fi
echo "보내는 중: $(du -h "$BOX/app.tgz" | cut -f1)"
scp -q "${OPT[@]}" "$BOX/app.tgz" "$ROOT/tools/server/install.sh" "$WHO:/tmp/"
ssh "${OPT[@]}" "$WHO" 'sudo bash /tmp/install.sh /tmp/app.tgz; r=$?; rm -f /tmp/app.tgz /tmp/install.sh; exit $r'
echo "거래소에 등록할 서버 주소: $(ssh "${OPT[@]}" "$WHO" 'curl -4 -s -m 10 https://checkip.amazonaws.com')"
