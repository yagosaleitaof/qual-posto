"""Convites para os postos entrarem no portal (aba "Convites" do painel).
A planilha de contatos (cadastro público de CNPJ) é importada pelo admin; cada posto ganha um link próprio
(/c/<token>) que abre o cadastro do portal já com o CNPJ e registra que o convite foi aberto. O envio é manual
(WhatsApp, e-mail ou carta com QR), um por um. Quem pede para sair (/c/<token>/sair) não aparece mais para convite."""
import csv
import io
import re
import secrets
import time

import banco
import config
from util import so_digitos

STATUS = ("novo", "convidado", "abriu", "cadastrou", "sair")
CONTADOR = re.compile(r"contab|contador|escritorio|assessoria|consult", re.I)


def _tel(t):
    t = so_digitos(t)
    if t.startswith("55") and len(t) in (12, 13):
        t = t[2:]
    return t if 10 <= len(t) <= 11 else ""


def celular(t):
    """Celular (aceita WhatsApp): DDD + 9 dígitos começando com 9, ou DDD + 8 dígitos começando com 6-9 (sem o 9 na frente)."""
    return (len(t) == 11 and t[2] == "9") or (len(t) == 10 and t[2] in "6789")


def importar(texto_csv):
    """Lê a planilha (separada por ;) com as colunas cnpj, email, telefone_1, telefone_2 e, se houver, provavel_contador."""
    linhas = list(csv.DictReader(io.StringIO(texto_csv.lstrip("﻿")), delimiter=";"))
    if not linhas or "cnpj" not in linhas[0]:
        raise ValueError("Planilha sem a coluna cnpj (use o arquivo contatos_postos_RN gerado na VM).")
    novos = atual = sem_posto = 0
    for l in linhas:
        p = banco.q1("SELECT id FROM postos WHERE cnpj=?", so_digitos(l.get("cnpj")))
        if not p:
            sem_posto += 1
            continue
        email = (l.get("email") or "").strip().lower()
        email = email if re.fullmatch(r"[^@\s;]+@[^@\s;]+\.[^@\s;]+", email) else ""
        t1, t2 = _tel(l.get("telefone_1")), _tel(l.get("telefone_2"))
        tel = t1 if (t1 and celular(t1)) or not (t2 and celular(t2)) else t2  # prefere o celular
        cont = 1 if (l.get("provavel_contador") == "sim" or (email and CONTADOR.search(email))) else 0
        if banco.q1("SELECT 1 FROM convites WHERE posto=?", p["id"]):
            banco.ex("UPDATE convites SET email=COALESCE(NULLIF(?,''), email), telefone=COALESCE(NULLIF(?,''), telefone), contador=? WHERE posto=?",
                     email, tel, cont, p["id"])
            atual += 1
        else:
            banco.ex("INSERT INTO convites (posto, email, telefone, contador, status, token, criado) VALUES (?,?,?,?,?,?,?)",
                     p["id"], email, tel, cont, "novo", secrets.token_urlsafe(9), time.time())
            novos += 1
    # telefone/e-mail repetido em 3+ postos: quase sempre é do contador
    for col in ("telefone", "email"):
        banco.ex(f"UPDATE convites SET contador=1 WHERE {col}<>'' AND {col} IN "
                 f"(SELECT {col} FROM convites WHERE {col}<>'' GROUP BY {col} HAVING COUNT(*)>=3)")
    return {"ok": True, "mensagem": f"{novos} postos novos, {atual} atualizados" + (f", {sem_posto} CNPJs fora do cadastro" if sem_posto else "") + "."}


def listar(uf="", cidade="", status="", sem_contador=False, q="", limite=300):
    sql = ("SELECT cv.*, COALESCE(p.fantasia, p.razao) nome, p.razao, p.cnpj, p.bandeira, p.endereco, c.nome cidade, c.uf, "
           "(SELECT 1 FROM contas_posto cp WHERE cp.posto=p.id AND cp.status IN ('pendente','aprovado')) tem_conta "
           "FROM convites cv JOIN postos p ON p.id=cv.posto JOIN cidades c ON c.ibge=p.cidade WHERE 1=1")
    args = []
    if uf:
        sql += " AND c.uf=?"; args.append(uf.upper())
    if cidade:
        sql += " AND c.nome LIKE ?"; args.append(f"%{cidade}%")
    if status in STATUS:
        sql += " AND cv.status=?"; args.append(status)
    if sem_contador:
        sql += " AND cv.contador=0"
    if q:
        sql += " AND (p.razao LIKE ? OR p.fantasia LIKE ? OR p.cnpj LIKE ?)"; args += [f"%{q}%"] * 2 + [f"%{so_digitos(q) or q}%"]
    sql += " ORDER BY c.nome, nome LIMIT ?"; args.append(int(limite))
    itens = banco.q(sql, *args)
    for x in itens:
        if x["tem_conta"] and x["status"] not in ("cadastrou", "sair"):
            x["status"] = "cadastrou"
        x["link"] = f"{config.SITE_URL}/c/{x['token']}"
        x["sair_link"] = f"{config.SITE_URL}/c/{x['token']}/sair"
        x["whats"] = bool(x["telefone"] and celular(x["telefone"]))
    resumo = {s: 0 for s in STATUS}
    for r in banco.q("SELECT status, COUNT(*) n FROM convites GROUP BY status"):
        resumo[r["status"]] = r["n"]
    return {"itens": itens, "resumo": resumo, "total": sum(resumo.values())}


def marcar(posto, status, canal=""):
    if status not in STATUS:
        raise ValueError("Situação inválida.")
    agora = time.time()
    if status == "convidado":
        banco.ex("UPDATE convites SET status=CASE WHEN status IN ('novo') THEN 'convidado' ELSE status END, canal=?, convidado_em=? WHERE posto=?",
                 canal[:20], agora, int(posto))
    else:
        banco.ex("UPDATE convites SET status=? WHERE posto=?", status, int(posto))
    return {"ok": True}


def abrir(token):
    """Link do convite aberto: marca 'abriu' e devolve o CNPJ para o cadastro do portal."""
    cv = banco.q1("SELECT cv.*, p.cnpj, COALESCE(p.fantasia, p.razao) nome FROM convites cv JOIN postos p ON p.id=cv.posto WHERE token=?", token)
    if not cv:
        return None
    if cv["status"] in ("novo", "convidado"):
        banco.ex("UPDATE convites SET status='abriu', abriu_em=? WHERE token=?", time.time(), token)
    return cv


def sair(token):
    banco.ex("UPDATE convites SET status='sair' WHERE token=?", token)


def cadastrou(posto_id):
    banco.ex("UPDATE convites SET status='cadastrou' WHERE posto=? AND status<>'sair'", int(posto_id))
