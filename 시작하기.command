#!/bin/zsh
# 처음 한 번은 필요한 것을 내려받아 몇 분 걸립니다. 다음부터는 바로 켜집니다.
cd "$(dirname "$0")" || exit 1
py=""
for p in python3.12 python3.13 python3.11 python3; do command -v $p >/dev/null && $p -c 'import sys;raise SystemExit(not (3,11)<=sys.version_info[:2]<=(3,13))' && { py=$p; break; }; done
[[ -z "$py" ]] && { echo "Python 3.12가 필요합니다. https://www.python.org/downloads/ 에서 설치한 뒤 다시 여세요."; open "https://www.python.org/downloads/"; read -k1; exit 1; }
[[ -x .venv/bin/python ]] || { echo "처음 준비하는 중입니다."; "$py" -m venv .venv && .venv/bin/python -m pip install -q --upgrade pip && .venv/bin/python -m pip install -q -r requirements.txt || { echo "설치하지 못했습니다. 인터넷 연결을 확인하세요."; read -k1; exit 1; }; }
( for i in {1..40}; do sleep 0.5; curl -s -o /dev/null http://127.0.0.1:18419/join && { open http://127.0.0.1:18419; break; }; done ) &
echo "이 창을 닫으면 앱이 꺼집니다."
exec .venv/bin/python app.py
