#!/bin/bash
# Runs on the server (Ubuntu 24.04), as root. Safe to run again: it updates the program and leaves the books alone.
set -euo pipefail
trap 'r=$?; [ $r = 0 ] || echo "설치가 끝나지 않았습니다. 이 서버에 거래소 키를 넣지 마세요. (멈춘 줄 $LINENO)"' EXIT
[ "$(id -u)" = 0 ] || { echo "관리자 권한이 필요합니다."; exit 1; }
. /etc/os-release; [ "$ID" = ubuntu ] || { echo "Ubuntu 서버에서만 설치합니다."; exit 1; }
SRC=${1:?앱 묶음 경로}; HOME_DIR=/opt/brain-trading; VENV=/opt/brain-trading-python; DATA=/var/lib/brain-trading; ADMIN=${SUDO_USER:-}
export DEBIAN_FRONTEND=noninteractive
# Oracle's Ubuntu keeps the way to its own disk in the firewall rules. ufw may remove them and the server then does not start again (Oracle, known issues).
ORACLE=; grep -qi oraclecloud "${BRAIN_DMI:-/sys/class/dmi/id/chassis_asset_tag}" 2>/dev/null && ORACLE=1; WALL=ufw; [ -n "$ORACLE" ] && WALL=
echo "[1/6] 필요한 프로그램"
# A new server is often busy updating itself: wait for it instead of giving up.
patient() { for i in $(seq 30); do "$@" >/dev/null 2>/tmp/apt-said && return 0; grep -qi "lock" /tmp/apt-said || break; echo "  서버가 스스로 업데이트하는 중입니다. 기다립니다."; sleep 10; done; cat /tmp/apt-said; return 1; }
patient apt-get update -qq; patient apt-get install -y -qq -o DPkg::Lock::Timeout=300 python3-venv $WALL fail2ban unattended-upgrades
python3 -c 'import sys; assert sys.version_info[:2]>=(3,12), "Python 3.12 이상이 필요합니다."'
timedatectl set-timezone Asia/Seoul || true
echo "[2/6] 앱만 쓰는 사용자"
id brain >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin brain
install -d -m 700 -o brain -g brain "$DATA"
echo "[3/6] 앱 파일"
NEW=$HOME_DIR.new; rm -rf "$NEW"; install -d -m 755 "$NEW"; tar -xzf "$SRC" -C "$NEW" --no-same-owner
[ -f "$NEW/app.py" ] && [ -d "$NEW/engine" ] || { echo "앱 묶음이 온전하지 않습니다."; exit 1; }
[ -x "$VENV/bin/pip" ] || python3 -m venv "$VENV"; "$VENV/bin/pip" install -q --disable-pip-version-check -r "$NEW/requirements.txt"
ln -s "$DATA" "$NEW/state"; chown -R root:root "$NEW"; chmod -R go-w "$NEW"
echo "[4/6] 늘 켜 두기"
cat > /etc/systemd/system/brain-trading.service <<'U'
[Unit]
Description=Brain trading
After=network-online.target
Wants=network-online.target
[Service]
User=brain
Group=brain
WorkingDirectory=/opt/brain-trading
ExecStart=/opt/brain-trading-python/bin/python -B app.py --port 18419
Environment=LANG=C.UTF-8 PYTHONUNBUFFERED=1 FLY_RESEARCH=/var/lib/brain-trading/research
Restart=always
RestartSec=10
UMask=0077
MemoryMax=80%
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=/var/lib/brain-trading
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
CapabilityBoundingSet=
LimitCORE=0
[Install]
WantedBy=multi-user.target
U
# The paper research and the watcher run on their own. They have no key and no order code; one falling over does not take the others along.
one() { cat > "/etc/systemd/system/$1.service" <<U
[Unit]
Description=$2
After=network-online.target
Wants=network-online.target
[Service]
User=brain
Group=brain
WorkingDirectory=/opt/brain-trading
ExecStart=/opt/brain-trading-python/bin/python -B -u -m $3
Environment=LANG=C.UTF-8 APP_PORT=18419
EnvironmentFile=-/etc/brain-trading-alert
Restart=always
RestartSec=15
UMask=0077
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=/var/lib/brain-trading/research
PrivateTmp=yes
PrivateDevices=yes
MemoryMax=300M
[Install]
WantedBy=multi-user.target
U
}
install -d -m 700 -o brain -g brain "$DATA/research" "$DATA/research/inbox"
one fly-research "Fly paper research" "cloud.run /var/lib/brain-trading/research"
one fly-watch "Fly watcher" "cloud.watch /var/lib/brain-trading/research"
systemctl stop brain-trading fly-research fly-watch 2>/dev/null || true
rm -rf "$HOME_DIR.old"; [ -d "$HOME_DIR" ] && mv "$HOME_DIR" "$HOME_DIR.old"; mv "$NEW" "$HOME_DIR"
systemctl daemon-reload; systemctl enable -q --now brain-trading fly-research fly-watch
echo "[5/6] 문 잠그기"
# Only the door this session came through stays open. The app itself listens inside the server alone.
if [ -n "$ORACLE" ]; then
  # Left exactly as Oracle set it: it already lets in SSH and refuses the rest. Without that rule nothing goes on.
  iptables -S INPUT | grep -q -- '-j REJECT' || { echo "오라클 서버의 기본 방화벽이 보이지 않아 멈춥니다."; exit 1; }
else
  PORT=$(sshd -T 2>/dev/null | awk '$1=="port" && !n++{print $2}'); ufw default deny incoming >/dev/null; ufw default allow outgoing >/dev/null
  ufw allow "${PORT:-22}/tcp" >/dev/null; ufw --force enable >/dev/null
fi
# Password sign-in goes off only when a key is already in place for the person installing this.
KEYS=$( [ -n "$ADMIN" ] && getent passwd "$ADMIN" | cut -d: -f6 )/.ssh/authorized_keys
if [ -s "$KEYS" ]; then
  printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin no\n' > /etc/ssh/sshd_config.d/00-brain-trading.conf
  sshd -t && systemctl reload ssh
else echo "  열쇠 로그인이 아직 없어 비밀번호 로그인은 그대로 두었습니다."; fi
# Security updates install themselves, but never reboot the server: a reboot clears the exchange key and stops trading.
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\nUnattended-Upgrade::Automatic-Reboot "false";\n' > /etc/apt/apt.conf.d/52brain-trading
systemctl enable -q --now fail2ban unattended-upgrades
echo "[6/6] 확인"
[ -n "$ORACLE" ] || ufw status | grep -q "Status: active"
for i in $(seq 30); do curl -fs -o /dev/null http://127.0.0.1:18419/ && { echo "켜졌습니다."; exit 0; }; sleep 1; done
journalctl -u brain-trading -n 20 --no-pager; exit 1
