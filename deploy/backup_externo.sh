#!/usr/bin/env bash
# Cópia de segurança diária, CIFRADA, enviada para fora da VM (mesmo esquema do Fin.AI, cópias separadas).
# Roda como root pelo timer qual-posto-backup.timer (instale com: sudo bash deploy/instalar_backup.sh).
# - Copia o banco com .backup do SQLite (consistente com o site ligado) + imagens dos anúncios + chave das notificações.
# - Cifra com "age" usando só a CHAVE PÚBLICA. A chave privada fica com você, fora da VM.
# - Envia com rclone para o destino configurado e apaga lá as cópias com mais de 30 dias.
# - Guarda as 7 últimas na VM (/var/backups/qual-posto/externo) e grava o resultado para o painel do admin.
# Configuração: /etc/qual-posto-backup.conf (root, 600): AGE_DESTINATARIO=age1...  RCLONE_DESTINO=remoto:pasta
set -euo pipefail
export PATH=/usr/local/bin:$PATH
[ "$(id -u)" = 0 ] || { echo "Rode com sudo"; exit 1; }
CONF=/etc/qual-posto-backup.conf
DADOS=/var/lib/qual-posto
LOCAL=/var/backups/qual-posto/externo
STATUS="$DADOS/.backup_externo"
[ -f "$CONF" ] || { echo "Falta $CONF (rode deploy/instalar_backup.sh)"; exit 1; }
# shellcheck disable=SC1090
. "$CONF"
case "${AGE_DESTINATARIO:-}" in age1*) ;; *) echo "AGE_DESTINATARIO inválido em $CONF"; exit 1;; esac

falhou() {
  printf '{"ok": false, "quando": %s, "erro": "%s"}\n' "$(date +%s)" "$1" > "$STATUS" 2>/dev/null || true
  chown qualposto:qualposto "$STATUS" 2>/dev/null || true; chmod 600 "$STATUS" 2>/dev/null || true
  echo "ERRO: $1"; exit 1
}
trap 'falhou "falha inesperada na linha $LINENO"' ERR

umask 077
mkdir -p "$LOCAL"; chmod 700 "$LOCAL"
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
QUANDO=$(date +%Y%m%d-%H%M)
mkdir -p "$TMP/dados"
[ -f "$DADOS/qp.db" ] || falhou "banco não encontrado"
sqlite3 "$DADOS/qp.db" ".backup '$TMP/dados/qp.db'" || falhou "não consegui copiar o banco"
sqlite3 "$TMP/dados/qp.db" "PRAGMA quick_check;" | grep -qx ok || falhou "cópia do banco veio corrompida"
[ -d "$DADOS/anuncios" ] && cp -a "$DADOS/anuncios" "$TMP/dados/" || true
[ -f "$DADOS/vapid_privada.pem" ] && cp -a "$DADOS/vapid_privada.pem" "$TMP/dados/" || true

ARQ="$LOCAL/qp-$QUANDO.tar.gz.age"
tar -czf - -C "$TMP" dados | age -r "$AGE_DESTINATARIO" -o "$ARQ" || falhou "não consegui cifrar"
TAM=$(du -k "$ARQ" | cut -f1)
ls -1t "$LOCAL"/qp-*.tar.gz.age 2>/dev/null | tail -n +8 | xargs -r rm -f || true

ENVIADO=false
if [ -n "${RCLONE_DESTINO:-}" ]; then
  command -v rclone >/dev/null || falhou "rclone não instalado"
  ok=false
  for espera in 0 60 300 900; do
    sleep "$espera"
    if rclone copy "$ARQ" "$RCLONE_DESTINO" --retries 3 --retries-sleep 20s --low-level-retries 10 -q; then ok=true; break; fi
  done
  $ok || falhou "envio para $RCLONE_DESTINO falhou"
  rclone delete "$RCLONE_DESTINO" --min-age 30d --include 'qp-*.tar.gz.age' -q || true
  ENVIADO=true
fi
trap - ERR
printf '{"ok": true, "quando": %s, "kb": %s, "fora": %s}\n' "$(date +%s)" "$TAM" "$ENVIADO" > "$STATUS"
chown qualposto:qualposto "$STATUS"; chmod 600 "$STATUS"
echo "Cópia ok: $ARQ (${TAM} KB)$([ "$ENVIADO" = true ] && echo " · enviada para $RCLONE_DESTINO")"
