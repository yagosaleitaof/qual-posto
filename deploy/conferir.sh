#!/usr/bin/env bash
# Conferência rápida depois de instalar ou voltar versão:  sudo bash /opt/qual-posto/deploy/conferir.sh
# Não mostra nenhum segredo do .env.
set -uo pipefail
APP=/opt/qual-posto; DADOS=/var/lib/qual-posto
ok() { echo "✅ $1"; }; ruim() { echo "❌ $1"; FALHA=1; }; FALHA=0
systemctl is-active --quiet qual-posto && ok "serviço ligado" || ruim "serviço parado (sudo journalctl -u qual-posto -n 30)"
C=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8090/api/publico); [ "$C" = 200 ] && ok "site responde (HTTP 200)" || ruim "site não responde (HTTP $C)"
echo "   versão: $(grep -o 'qp-v[0-9]*' $APP/estatico/sw.js | head -1)"
for n in SEGREDO SITE_URL RESPONSAVEL CONTATO ADMIN_EMAILS EMAIL_CHAVE EMAIL_REMETENTE TURNSTILE_SITE TURNSTILE_SEGREDO INTERNO_CHAVE; do
  grep -qE "^$n=.+" $APP/.env && true || ruim ".env sem valor em $n"
done
[ "$FALHA" = 0 ] && ok ".env com os campos obrigatórios"
sqlite3 "$DADOS/qp.db" "PRAGMA quick_check;" 2>/dev/null | grep -qx ok && ok "banco íntegro" || ruim "banco com problema"
echo "   postos: $(sqlite3 $DADOS/qp.db 'SELECT COUNT(*) FROM postos WHERE ativo=1' 2>/dev/null) · preços: $(sqlite3 $DADOS/qp.db 'SELECT COUNT(*) FROM precos' 2>/dev/null) · usuários: $(sqlite3 $DADOS/qp.db 'SELECT COUNT(*) FROM usuarios' 2>/dev/null)"
grep -q "qualposto" /etc/cloudflared/config.yml 2>/dev/null && ok "rota no túnel Cloudflare" || ruim "rota do Qual Posto não está no /etc/cloudflared/config.yml"
exit $FALHA
