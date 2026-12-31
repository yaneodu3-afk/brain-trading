#!/bin/bash
# Runs on the Mac: copies this Mac's members, books and flies to the server once. The originals stay here. Exchange keys are never in these files.
#   tools/server/books.sh ubuntu@서버주소 [열쇠파일]
set -euo pipefail
WHO=${1:?"쓰는 법: tools/server/books.sh ubuntu@서버주소 [열쇠파일]"}; KEY=${2:-}; STATE=${BRAIN_STATE:-$(cd "$(dirname "$0")/../.." && pwd)/state}
OPT=(${BRAIN_SSH_CONFIG:+-F "$BRAIN_SSH_CONFIG"}); [ -n "$KEY" ] && OPT+=(-i "$KEY" -o IdentitiesOnly=yes)
# A book that is still being written cannot be copied whole, and one account must not be traded from two places.
python3 - "$STATE/app.lock" 2>/dev/null <<'P' || { echo "이 맥의 브레인 트레이딩이 켜져 있습니다. 먼저 끈 뒤 다시 하세요."; exit 1; }
import fcntl,sys
fcntl.flock(open(sys.argv[1],'a'),fcntl.LOCK_EX|fcntl.LOCK_NB)
P
# Copy only into a server that says, in so many words, that nobody has signed up there. No answer counts as no.
SAYS=$(ssh -n "${OPT[@]}" "$WHO" 'sudo python3 - <<"Q"
import os,sqlite3
p="/var/lib/brain-trading/members.sqlite3"
old=any(os.path.exists("/var/lib/brain-trading/"+x) for x in ("engine.sqlite3","members"))
print("EMPTY" if not old and (not os.path.exists(p) or not sqlite3.connect("file:"+p+"?mode=ro",uri=True).execute("select count(*) from members").fetchone()[0]) else "USED")
Q') || SAYS=
[ "$SAYS" = EMPTY ] || { echo "서버에 이미 회원이나 장부가 있거나 확인하지 못했습니다. 덮어쓰지 않고 멈췄습니다."; exit 1; }
COPYFILE_DISABLE=1 tar --no-xattrs --no-mac-metadata -czf - -C "$STATE" --exclude app.lock --exclude 'ai-key.json' --exclude '*.png' --exclude './members/*/public' . | ssh "${OPT[@]}" "$WHO" 'set -e; sudo systemctl stop brain-trading; sudo tar -xzf - -C /var/lib/brain-trading --no-same-owner; sudo chown -R brain:brain /var/lib/brain-trading; sudo chmod -R go= /var/lib/brain-trading; sudo systemctl start brain-trading'
echo "옮겼습니다. 이 맥의 원본은 그대로 있습니다. 앞으로 실제 매매는 서버에서만 켜세요."
