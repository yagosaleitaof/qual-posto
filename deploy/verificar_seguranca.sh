#!/usr/bin/env bash
# Verifica as camadas de segurança do Qual Posto na VM. Não mostra nenhum segredo.
#   sudo bash /opt/qual-posto/deploy/verificar_seguranca.sh
set -uo pipefail
APP=/opt/qual-posto; DADOS=/var/lib/qual-posto
ok() { echo "✅ $1"; }; ruim() { echo "❌ $1"; R=1; }; aviso() { echo "⚠️  $1"; }; R=0
echo "== Segredos"
[ "$(stat -c '%U:%G %a' $APP/.env)" = "root:qualposto 640" ] && ok ".env só legível pelo site (640 root:qualposto)" || ruim ".env com permissão errada: $(stat -c '%U:%G %a' $APP/.env)"
L=$(grep -E '^SEGREDO=' $APP/.env | cut -d= -f2- | tr -d '"' | wc -c); [ "$L" -ge 33 ] && ok "SEGREDO forte" || ruim "SEGREDO curto ou vazio"
[ "$(stat -c '%a' $DADOS)" = 700 ] && ok "pasta de dados fechada (700)" || ruim "pasta de dados aberta: $(stat -c '%a' $DADOS)"
[ -f /etc/qual-posto-backup.conf ] && { [ "$(stat -c '%a' /etc/qual-posto-backup.conf)" = 600 ] && ok "config do backup 600" || ruim "config do backup com permissão aberta"; }
echo "== Rede"
if ss -ltnp 2>/dev/null | grep ':8090 ' | grep -qv '127.0.0.1'; then ruim "porta 8090 aberta para fora"; else ok "site escuta só em 127.0.0.1:8090"; fi
H=$(curl -sI http://127.0.0.1:8090/)
for h in "content-security-policy" "strict-transport-security" "x-frame-options" "x-content-type-options" "referrer-policy" "permissions-policy"; do
  echo "$H" | grep -qi "^$h:" && ok "cabeçalho $h" || ruim "falta o cabeçalho $h"
done
echo "== Serviço"
getent passwd qualposto | grep -q nologin && ok "usuário do site sem login" || ruim "usuário qualposto pode fazer login"
for k in NoNewPrivileges ProtectSystem ProtectHome PrivateTmp MemoryMax; do
  systemctl show qual-posto -p $k | grep -qvE "=(no|)$" && ok "systemd: $k" || ruim "systemd sem $k"
done
echo "== Contas"
A=$(sqlite3 $DADOS/qp.db "SELECT COUNT(*) FROM ajustes WHERE chave='admin_totp'" 2>/dev/null); [ "$A" = 1 ] && ok "admin com app autenticador" || aviso "admin ainda sem autenticador (entre no painel para ativar)"
P=$(sqlite3 $DADOS/qp.db "SELECT COUNT(*) FROM contas_posto WHERE status='aprovado' AND (totp IS NULL OR totp LIKE 'pend:%')" 2>/dev/null); [ "${P:-0}" = 0 ] && ok "todos os postos aprovados com duas etapas" || aviso "$P posto(s) aprovado(s) ainda sem duas etapas (não conseguem alterar preço até ativar)"
grep -qE '^TURNSTILE_SEGREDO=.+' $APP/.env && ok "anti-robô (Turnstile) ligado" || ruim "Turnstile sem chave"
echo "== Cópias"
if [ -f $DADOS/.backup_externo ]; then
  Q=$(grep -o '"quando": [0-9]*' $DADOS/.backup_externo | grep -o '[0-9]*'); I=$(( ($(date +%s) - ${Q:-0}) / 3600 ))
  grep -q '"ok": true' $DADOS/.backup_externo && [ "$I" -le 36 ] && ok "cópia cifrada fora da VM há ${I}h" || ruim "última cópia cifrada falhou ou tem ${I}h"
else ruim "cópia cifrada diária não instalada (sudo bash ~/qual-posto/deploy/instalar_backup.sh)"; fi
systemctl is-enabled --quiet qual-posto-backup.timer 2>/dev/null && ok "timer da cópia ligado" || ruim "timer da cópia desligado"
ls /var/backups/qual-posto/codigo-*.tar.gz >/dev/null 2>&1 && ok "cópia do código para voltar versão" || aviso "ainda sem cópia de código (aparece na próxima instalação)"
echo "== VM"
systemctl is-active --quiet unattended-upgrades && ok "atualizações automáticas" || aviso "atualizações automáticas desligadas"
systemctl is-active --quiet fail2ban && ok "bloqueio de SSH (fail2ban)" || aviso "fail2ban desligado"
[ -f /var/run/reboot-required ] && aviso "a VM pede reinício (sudo reboot num horário calmo)"
echo; [ "$R" = 0 ] && echo "Tudo certo." || echo "Há itens para corrigir (❌)."
exit $R
