#!/usr/bin/env bash
# Liga a cópia diária cifrada fora da VM:  sudo bash ~/qual-posto/deploy/instalar_backup.sh
# Se o Fin.AI já tem a cópia configurada, usa a MESMA chave pública e o MESMO remoto do Drive, numa pasta própria
# (qualposto-backups). A chave privada do Fin.AI abre as duas cópias.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Rode com sudo"; exit 1; }
APP=/opt/qual-posto
CONF=/etc/qual-posto-backup.conf
FIN=/etc/fin-saas-backup.conf
apt-get install -y -q age sqlite3 rclone curl >/dev/null
if ! /usr/local/bin/age --version 2>/dev/null | grep -q '^v1\.[4-9]'; then
  T=$(mktemp -d)
  curl -fsSL -o "$T/age.tgz" https://github.com/FiloSottile/age/releases/download/v1.4.0/age-v1.4.0-linux-amd64.tar.gz
  tar xzf "$T/age.tgz" -C "$T" && install -m 755 "$T/age/age" "$T/age/age-keygen" /usr/local/bin/
  rm -rf "$T"
fi
if [ ! -f "$CONF" ]; then
  umask 077
  if [ -f "$FIN" ]; then
    # shellcheck disable=SC1090
    . "$FIN"
    REMOTO="${RCLONE_DESTINO%%:*}"
    DEST=""; [ -n "${RCLONE_DESTINO:-}" ] && DEST="$REMOTO:qualposto-backups"
    printf 'AGE_DESTINATARIO=%s\nRCLONE_DESTINO=%s\n' "$AGE_DESTINATARIO" "$DEST" > "$CONF"
    echo ">> Usando a mesma chave pública e o mesmo Drive do Fin.AI (pasta: ${DEST:-só na VM})."
  else
    read -r -p "Chave pública age (age1...) ou caminho do arquivo: " PUB
    if [ -f "$PUB" ]; then PUB=$(tr -d '\r\n ' < "$PUB"); fi
    case "$PUB" in age1*) ;; *) echo "Não é uma chave pública age."; exit 1;; esac
    read -r -p "Destino rclone (ex.: meudrive:qualposto-backups; vazio = só na VM): " DEST
    printf 'AGE_DESTINATARIO=%s\nRCLONE_DESTINO=%s\n' "$PUB" "$DEST" > "$CONF"
  fi
  chmod 600 "$CONF"
fi
cat > /etc/systemd/system/qual-posto-backup.service <<EOT
[Unit]
Description=Copia cifrada do Qual Posto fora da VM
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/bin/bash $APP/deploy/backup_externo.sh
Nice=10
IOSchedulingClass=idle
EOT
cat > /etc/systemd/system/qual-posto-backup.timer <<EOT
[Unit]
Description=Copia cifrada diaria do Qual Posto

[Timer]
OnCalendar=*-*-* 04:10:00
RandomizedDelaySec=15m
Persistent=true

[Install]
WantedBy=timers.target
EOT
systemctl daemon-reload
systemctl enable --now qual-posto-backup.timer
echo ">> Timer ligado (todo dia ~04:10). Primeira cópia agora:"
systemctl start qual-posto-backup.service && journalctl -u qual-posto-backup.service -n 3 --no-pager
