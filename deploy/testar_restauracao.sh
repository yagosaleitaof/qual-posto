#!/usr/bin/env bash
# Teste de restauração (a cada 3 meses). NÃO mexe no site: abre a cópia numa pasta temporária e confere.
# Uso (no seu computador, ou na VM trazendo a chave privada só durante o teste):
#   bash testar_restauracao.sh qp-AAAAMMDD-HHMM.tar.gz.age caminho/da/chave-privada.txt
set -euo pipefail
ARQ=${1:?arquivo .tar.gz.age}; CHAVE=${2:?chave privada age}
export PATH=/usr/local/bin:$PATH
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
age -d -i "$CHAVE" -o "$T/c.tgz" "$ARQ"
tar -xzf "$T/c.tgz" -C "$T"
sqlite3 "$T/dados/qp.db" "PRAGMA integrity_check;" | grep -qx ok && echo "Banco íntegro ✅" || { echo "Banco com problema ❌"; exit 1; }
sqlite3 "$T/dados/qp.db" "SELECT 'Postos: '||COUNT(*) FROM postos; SELECT 'Usuários: '||COUNT(*) FROM usuarios; SELECT 'Preços: '||COUNT(*) FROM precos; SELECT 'Contas de posto: '||COUNT(*) FROM contas_posto;"
echo "Imagens de anúncio: $(ls "$T/dados/anuncios" 2>/dev/null | wc -l)"
echo "Teste ok. Nada foi alterado."
