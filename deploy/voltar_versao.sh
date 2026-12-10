#!/usr/bin/env bash
# Volta o CÓDIGO para uma versão anterior guardada pelo instalar.sh. Os dados (banco, .env) não são tocados.
#   sudo bash /opt/qual-posto/deploy/voltar_versao.sh          -> volta para a última cópia
#   sudo bash /opt/qual-posto/deploy/voltar_versao.sh lista    -> mostra as cópias guardadas
#   sudo bash /opt/qual-posto/deploy/voltar_versao.sh ARQUIVO  -> volta para uma cópia específica
# Banco: as cópias de antes de cada instalação ficam em /var/backups/qual-posto/qp-*.db (restaurar só em caso grave).
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Rode com sudo"; exit 1; }
APP=/opt/qual-posto; BK=/var/backups/qual-posto
if [ "${1:-}" = "lista" ]; then ls -1t "$BK"/codigo-*.tar.gz 2>/dev/null || echo "Nenhuma cópia ainda."; exit 0; fi
ARQ=${1:-$(ls -1t "$BK"/codigo-*.tar.gz 2>/dev/null | head -1)}
[ -n "$ARQ" ] && [ -f "$ARQ" ] || { echo "Nenhuma cópia de código encontrada."; exit 1; }
echo ">> Voltando para: $ARQ"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
tar -xzf "$ARQ" -C "$T"
[ -f "$T/servidor.py" ] || { echo "Cópia inválida."; exit 1; }
rsync -a --delete --exclude .env --exclude .venv "$T"/ "$APP"/
chown -R root:root "$APP"; chown root:qualposto "$APP/.env"; chmod 640 "$APP/.env"
"$APP/.venv/bin/pip" install -r "$APP/requirements.txt" -q
systemctl restart qual-posto; sleep 3
curl -s -o /dev/null -w "Site local: HTTP %{http_code}\n" http://127.0.0.1:8090/api/publico || true
grep -o 'qp-v[0-9]*' "$APP/estatico/sw.js" | head -1
