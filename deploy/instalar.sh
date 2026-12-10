#!/usr/bin/env bash
# Instala/atualiza o Qual Posto? na VM (separado do Fin.AI: outro usuário, outra pasta, outro banco, outra porta).
# Uso, da pasta descompactada:  sudo bash deploy/instalar.sh
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Rode com sudo"; exit 1; }
ORIGEM="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/qual-posto
DADOS=/var/lib/qual-posto
SVC=qual-posto

apt-get install -y -q python3-venv sqlite3 libzbar0 rsync >/dev/null
id qualposto >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin qualposto
mkdir -p "$APP" "$DADOS"

BK=/var/backups/qual-posto; mkdir -p "$BK"; chmod 700 "$BK"
QUANDO=$(date +%Y%m%d-%H%M%S)
if [ -f "$DADOS/qp.db" ]; then
  sqlite3 "$DADOS/qp.db" ".backup '$BK/qp-$QUANDO.db'" && echo ">> Banco copiado: $BK/qp-$QUANDO.db"
fi
ls -1t "$BK"/qp-*.db 2>/dev/null | tail -n +8 | xargs -r rm -f || true

# cópia do código atual (para voltar versão se a nova der problema): guarda as 5 últimas
if [ -f "$APP/servidor.py" ]; then
  tar -czf "$BK/codigo-$QUANDO.tar.gz" -C "$APP" --exclude .venv --exclude .env --exclude __pycache__ . && echo ">> Código anterior guardado: $BK/codigo-$QUANDO.tar.gz"
  ls -1t "$BK"/codigo-*.tar.gz 2>/dev/null | tail -n +6 | xargs -r rm -f || true
fi
rsync -a --delete --exclude .env --exclude .venv --exclude __pycache__ --exclude node_modules --exclude web "$ORIGEM"/ "$APP"/
[ -d "$APP/.venv" ] || python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install --upgrade pip -q
"$APP/.venv/bin/pip" install -r "$APP/requirements.txt" -q

if [ ! -f "$APP/.env" ]; then
  cp "$APP/.env.example" "$APP/.env"
  sed -i "s|^SEGREDO=.*|SEGREDO=$(python3 -c 'import secrets;print(secrets.token_hex(32))')|" "$APP/.env"
  sed -i "s|^INTERNO_CHAVE=.*|INTERNO_CHAVE=$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')|" "$APP/.env"
  echo ">> .env criado com SEGREDO e INTERNO_CHAVE aleatórios. Preencha o resto:  sudo nano $APP/.env"
fi
chown -R root:root "$APP"; chown root:qualposto "$APP/.env"; chmod 640 "$APP/.env"
chown -R qualposto:qualposto "$DADOS"; chmod 700 "$DADOS"

cat > /etc/systemd/system/$SVC.service <<EOT
[Unit]
Description=Qual Posto? (catalogo de precos de combustivel)
After=network-online.target
Wants=network-online.target

[Service]
User=qualposto
Group=qualposto
WorkingDirectory=$APP
ExecStart=$APP/.venv/bin/python servidor.py
Restart=always
RestartSec=10
Environment=PYTHONUNBUFFERED=1 TZ=America/Fortaleza
UMask=0077
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=$DADOS
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RestrictRealtime=yes
RestrictNamespaces=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
CapabilityBoundingSet=
SystemCallArchitectures=native
SystemCallFilter=@system-service
SystemCallErrorNumber=EPERM
ProtectClock=yes
ProtectHostname=yes
ProtectKernelLogs=yes
ProtectProc=invisible
ProcSubset=pid
RemoveIPC=yes
KeyringMode=private
DevicePolicy=closed
TasksMax=64
LimitNOFILE=2048
MemoryMax=400M

[Install]
WantedBy=multi-user.target
EOT
systemctl daemon-reload
if systemctl is-enabled --quiet $SVC 2>/dev/null; then
  systemctl restart $SVC; sleep 3
else
  echo "Para ligar (depois de preencher o .env):  sudo systemctl enable --now $SVC"
fi
systemctl is-active --quiet $SVC && curl -s -o /dev/null -w "Site local: HTTP %{http_code}\n" http://127.0.0.1:8090/api/publico || true
[ -f /etc/qual-posto-backup.conf ] || echo ">> Cópia diária cifrada ainda não ligada:  sudo bash $APP/deploy/instalar_backup.sh"
