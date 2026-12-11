"""Preços: pesquisa por cidade, informar (digitado, nota, foto), confirmar/contestar, reputação, selos, avaliações, alertas.

Regras
- Um preço por posto, por combustível, por dia, vindo das pessoas (fonte "usuario"). Quem chega depois confirma ou contesta.
  Exceção: a nota fiscal (prova) substitui um preço só digitado.
- O posto informa o próprio preço (fonte "posto"); a ANP entra com a pesquisa semanal (fonte "anp").
- Preço do posto hoje = o mais recente; no mesmo dia vale posto > pessoas > ANP.
- Preço muito longe do normal da cidade fica "suspeito" (escondido) até alguém confirmar; nota fiscal não precisa.
- Ordem da lista: primeiro os atualizados nos últimos 3 dias, do mais barato ao mais caro (empate: melhor avaliado);
  depois os mais antigos (mesma regra); por fim os sem preço. Patrocinados aparecem num bloco à parte, marcados."""
import re
import statistics
import time
from datetime import date, timedelta

import banco
from util import PRODUTOS, br_data, hoje as _hoje, preco_valido, sem_acento, texto

FRESCO_DIAS = 3
JANELA_DIAS = 60          # preço de pessoas e postos vale até 60 dias
JANELA_ANP = 400          # o da ANP, até ~13 meses (é o último que a pesquisa coletou naquele posto)
PRIORIDADE = {"posto": 3, "usuario": 2, "anp": 1}
LIM_INFORMAR_DIA = 40
SUSPEITO_PCT = 0.25


def _prod(p):
    p = str(p or "").strip().lower()
    if p not in PRODUTOS:
        raise ValueError("Combustível inválido.")
    return p


def selo(r):
    if not r:
        return ""
    if r["fonte"] == "posto":
        return "informado pelo posto"
    if r["fonte"] == "anp":
        return "pesquisa da ANP"
    base = {"nota": "comprovado por nota", "foto": "foto da placa"}.get(r["origem"], "informado por usuário")
    if r.get("confirma"):
        base += f" · confirmado por {r['confirma']}"
    return base


def atuais(ids, produto, hoje=None, dias=JANELA_DIAS, dias_anp=JANELA_ANP):
    """Preço vigente de cada posto: {posto: linha}."""
    return atuais_varios(ids, (produto,), hoje, dias, dias_anp)[produto]


def atuais_varios(ids, produtos, hoje=None, dias=JANELA_DIAS, dias_anp=JANELA_ANP):
    """Preço vigente de cada posto para vários combustíveis numa consulta só: {produto: {posto: linha}}.
    Vale o mais recente; no mesmo dia, posto > usuário > ANP. Preço de usuário/posto só até `dias`; ANP até `dias_anp`."""
    out = {p: {} for p in produtos}
    if not ids:
        return out
    hoje = hoje or _hoje()
    limite = (hoje - timedelta(days=dias)).isoformat()
    desde = (hoje - timedelta(days=max(dias, dias_anp if dias >= JANELA_DIAS else dias))).isoformat()
    marcas = ",".join("?" * len(produtos))
    for i in range(0, len(ids), 500):
        parte = ids[i:i + 500]
        # só o mais recente de cada posto/combustível/fonte (a ANP tem 1 ano de semanas: trazer tudo deixava cidade grande lenta)
        # (no SQLite, com MAX() as outras colunas vêm da linha do maior dia; índice ix_preco_ppfd)
        rs = banco.q(f"SELECT p.*, MAX(dia) AS _ult FROM precos p WHERE produto IN ({marcas}) AND dia>=? AND dia<=? AND status='ok' "
                     f"AND posto IN ({','.join('?' * len(parte))}) GROUP BY posto, produto, fonte",
                     *produtos, desde, hoje.isoformat(), *parte)
        for r in rs:
            r.pop("_ult", None)
            if r["fonte"] != "anp" and r["dia"] < limite:
                continue
            o = out[r["produto"]]
            a = o.get(r["posto"])
            if not a or (r["dia"], PRIORIDADE[r["fonte"]]) > (a["dia"], PRIORIDADE[a["fonte"]]):
                o[r["posto"]] = r
    return out


def notas(ids):
    if not ids:
        return {}
    rs = banco.q(f"SELECT posto, AVG(nota) m, COUNT(*) n FROM avaliacoes WHERE posto IN ({','.join('?' * len(ids))}) GROUP BY posto", *ids)
    return {r["posto"]: (round(r["m"], 1), r["n"]) for r in rs}


def nome_posto(p):
    return p.get("fantasia") or p.get("razao") or "Posto"


def _pub_posto(p, pr, nt, hoje):
    dias = (hoje - date.fromisoformat(pr["dia"])).days if pr else None
    return {"id": p["id"], "nome": nome_posto(p), "razao": p["razao"], "bandeira": p.get("bandeira") or "",
            "endereco": p.get("endereco") or "", "bairro": p.get("bairro") or "", "lat": p.get("lat"), "lng": p.get("lng"),
            "preco": pr["preco"] if pr else None, "dia": pr["dia"] if pr else None, "dias": dias,
            "fonte": pr["fonte"] if pr else None, "selo": selo(pr), "preco_id": pr["id"] if pr else None,
            "nota": nt[0] if nt else None, "avaliacoes": nt[1] if nt else 0, "verificado": bool(p.get("conta")),
            "geo_aprox": p.get("geo") == "aprox"}


def cidade_info(ibge):
    c = banco.q1("SELECT ibge, uf, nome, lat, lng FROM cidades WHERE ibge=?", int(ibge))
    if not c:
        raise ValueError("Cidade não encontrada.")
    return c


def listar_cidade(ibge, produto="gasolina", hoje=None, contar_aparicao=True):
    hoje = hoje or _hoje()
    produto = _prod(produto)
    c = cidade_info(ibge)
    postos = banco.q("SELECT * FROM postos WHERE cidade=? AND ativo=1", c["ibge"])
    ids = [p["id"] for p in postos]
    pr = atuais(ids, produto, hoje)
    nt = notas(ids)
    itens = [_pub_posto(p, pr.get(p["id"]), nt.get(p["id"]), hoje) for p in postos]

    def chave(x):
        if x["preco"] is None:
            return (2, 0, 0, x["nome"])
        return (0 if x["dias"] <= FRESCO_DIAS else 1, x["preco"], -(x["nota"] or 0), x["nome"])
    itens.sort(key=chave)
    com = [x for x in itens if x["preco"] is not None]
    frescos = [x for x in com if x["dias"] <= FRESCO_DIAS]
    ultima = max((x["dia"] for x in com), default=None)
    tem_hoje = any(x["dia"] == hoje.isoformat() and x["fonte"] != "anp" for x in com)
    base = [x["preco"] for x in (frescos or com)]
    if contar_aparicao:
        for x in itens[:30]:
            banco.contar("aparicao", x["id"], hoje)
    import anuncios
    return {"cidade": c, "produto": produto, "produto_nome": PRODUTOS[produto], "hoje": hoje.isoformat(),
            "tem_hoje": tem_hoje, "ultima": ultima, "ultima_br": br_data(ultima) if ultima else "",
            "aviso": None if tem_hoje else (f"O preço de hoje ainda não foi informado nesta cidade. Última atualização: {br_data(ultima)}."
                                            if ultima else "Ainda não há preço informado nesta cidade. Seja o primeiro a informar."),
            "media_estado": None if base else media_estado(c["uf"], produto, hoje),
            "referencia": referencia(c, produto, pr, hoje) if len(com) < len(itens) else None,
            "menor": min(base) if base else None, "media": round(statistics.mean(base), 3) if base else None,
            "postos": itens, "total": len(itens), "com_preco": len(com),
            "patrocinados": anuncios.destaques(c, itens, hoje), "banners": anuncios.banners(c, hoje)}


ORDEM_LISTA = ("gasolina", "aditivada", "etanol", "diesel_s10", "diesel", "gnv")
_ref_cache = {}


def _ref(c, produto, pr, hoje):
    k = (c["ibge"], produto, hoje.isoformat())
    if k not in _ref_cache:
        if len(_ref_cache) > 2000:
            _ref_cache.clear()
        _ref_cache[k] = referencia(c, produto, pr, hoje)
    return _ref_cache[k]


def listar_tudo(ibge, hoje=None, contar_aparicao=True):
    """Todos os postos da cidade com todos os combustíveis no mesmo cartão (preço, data e de onde veio).
    GNV só entra se algum posto da cidade tiver. Ordem: gasolina comum mais barata (atualizada há até 3 dias primeiro),
    depois quem tem outro combustível com preço, depois os sem preço."""
    hoje = hoje or _hoje()
    c = cidade_info(ibge)
    postos = banco.q("SELECT * FROM postos WHERE cidade=? AND ativo=1", c["ibge"])
    ids = [p["id"] for p in postos]
    por = atuais_varios(ids, ORDEM_LISTA, hoje)
    mostrar = [pr for pr in ORDEM_LISTA if pr != "gnv" or por["gnv"]]
    nt = notas(ids)
    itens = []
    for p in postos:
        x = _pub_posto(p, por["gasolina"].get(p["id"]), nt.get(p["id"]), hoje)
        comb = {}
        for pr in mostrar:
            r = por[pr].get(p["id"])
            comb[pr] = None if not r else {"preco": r["preco"], "dia": r["dia"], "dias": (hoje - date.fromisoformat(r["dia"])).days,
                                           "fonte": r["fonte"], "selo": selo(r), "preco_id": r["id"]}
        x["combustiveis"] = comb
        x["ultimo"] = max((v["dia"] for v in comb.values() if v), default=None)
        itens.append(x)

    def chave(x):
        g = x["combustiveis"].get("gasolina")
        outros = [v["preco"] for v in x["combustiveis"].values() if v]
        if g:
            return (0 if g["dias"] <= FRESCO_DIAS else 1, g["preco"], -(x["nota"] or 0), x["nome"])
        return (2, 0, 0, x["nome"]) if outros else (3, 0, 0, x["nome"])
    itens.sort(key=chave)
    resumo = []
    for pr in mostrar:
        vals = [v["preco"] for v in (x["combustiveis"][pr] for x in itens) if v]
        fres = [v["preco"] for v in (x["combustiveis"][pr] for x in itens) if v and v["dias"] <= FRESCO_DIAS]
        base = fres or vals
        resumo.append({"produto": pr, "nome": PRODUTOS[pr], "menor": min(base) if base else None,
                       "media": round(statistics.mean(base), 3) if base else None, "com_preco": len(vals),
                       "ref": _ref(c, pr, por[pr], hoje) if len(vals) < len(itens) else None})
    ultima = max((x["ultimo"] for x in itens if x["ultimo"]), default=None)
    tem_hoje = any(v and v["dia"] == hoje.isoformat() and v["fonte"] != "anp" for x in itens for v in x["combustiveis"].values())
    if contar_aparicao:
        for x in itens[:30]:
            banco.contar("aparicao", x["id"], hoje)
    import anuncios
    return {"cidade": c, "hoje": hoje.isoformat(), "tem_hoje": tem_hoje, "ultima": ultima, "ultima_br": br_data(ultima) if ultima else "",
            "aviso": None if tem_hoje else (f"Nenhum preço de hoje informado nesta cidade. Última atualização: {br_data(ultima)}."
                                            if ultima else "Ainda não há preço informado nesta cidade. Seja o primeiro a informar."),
            "produtos": resumo, "postos": itens, "total": len(itens),
            "com_preco": sum(1 for x in itens if x["ultimo"]),
            "patrocinados": anuncios.destaques(c, itens, hoje), "banners": anuncios.para_tela(c, "lista", hoje)}


def media_estado(uf, produto, hoje=None):
    """Mediana dos preços do estado nos últimos 30 dias (referência para cidade sem nenhum preço)."""
    hoje = hoje or _hoje()
    vals = [r["preco"] for r in banco.q("SELECT pr.preco FROM precos pr JOIN postos po ON po.id=pr.posto JOIN cidades c ON c.ibge=po.cidade "
                                         "WHERE c.uf=? AND pr.produto=? AND pr.dia>=? AND pr.status='ok' LIMIT 5000", uf, produto,
                                         (hoje - timedelta(days=30)).isoformat())]
    return round(statistics.median(vals), 3) if len(vals) >= 3 else None


def referencia(c, produto, pr, hoje=None):
    """Valor de referência para posto ainda sem preço: a mediana da última pesquisa da ANP na cidade
    (cada posto pesquisado conta uma vez) ou, se a ANP não pesquisa a cidade, a do estado."""
    hoje = hoje or _hoje()
    cid = [r["preco"] for r in pr.values() if r["fonte"] == "anp" and r["dia"] >= (hoje - timedelta(days=90)).isoformat()]
    if cid:
        return {"preco": round(statistics.median(cid), 3), "texto": f"média da pesquisa ANP em {c['nome']}"}
    ult = {}
    for r in banco.q("SELECT pr.posto, pr.preco, pr.dia FROM precos pr JOIN postos po ON po.id=pr.posto "
                     "JOIN cidades ci ON ci.ibge=po.cidade WHERE ci.uf=? AND pr.produto=? AND pr.fonte='anp' "
                     "AND pr.status='ok' AND pr.dia>=?", c["uf"], produto, (hoje - timedelta(days=45)).isoformat()):
        if r["posto"] not in ult or r["dia"] > ult[r["posto"]][1]:
            ult[r["posto"]] = (r["preco"], r["dia"])
    if len(ult) >= 3:
        return {"preco": round(statistics.median(v for v, _ in ult.values()), 3), "texto": f"média da pesquisa ANP em {c['uf']}"}
    return None


def buscar_cidades(q, limite=8):
    from util import chave_nome, fonetica
    q = texto(q, 60)
    m = re.fullmatch(r"(.+?)\s*[/,\-]\s*([A-Za-z]{2})", q)
    uf = m.group(2).upper() if m else None
    nome = m.group(1) if m else q
    k = chave_nome(nome)
    if len(k) < 2:
        return []
    sql = "SELECT ibge, uf, nome FROM cidades WHERE chave LIKE ?" + (" AND uf=?" if uf else "")
    a = [k + "%"] + ([uf] if uf else [])
    rs = banco.q(sql + " ORDER BY length(chave), nome LIMIT ?", *a, limite)
    if len(rs) < limite:
        f = fonetica(nome)
        mais = banco.q("SELECT ibge, uf, nome FROM cidades WHERE fon LIKE ?" + (" AND uf=?" if uf else "") + " LIMIT ?",
                       f + "%", *([uf] if uf else []), limite)
        vistos = {r["ibge"] for r in rs}
        rs += [r for r in mais if r["ibge"] not in vistos][:limite - len(rs)]
    return rs


def cidade_perto(lat, lng):
    lat, lng = float(lat), float(lng)
    if not (-34 <= lat <= 6 and -74 <= lng <= -28):
        raise ValueError("Fora do Brasil.")
    rs = banco.q("SELECT ibge, uf, nome, lat, lng FROM cidades WHERE lat BETWEEN ? AND ? AND lng BETWEEN ? AND ?",
                 lat - 0.6, lat + 0.6, lng - 0.6, lng + 0.6)
    if not rs:
        rs = banco.q("SELECT ibge, uf, nome, lat, lng FROM cidades")
    from util import hav
    return min(rs, key=lambda c: hav((lat, lng), (c["lat"], c["lng"])))


# ------------------------------------------------------------------ informar
def _normal_cidade(posto, produto, hoje):
    """Preço típico da cidade (mediana dos atuais); sem dados, a do estado."""
    p = banco.q1("SELECT cidade FROM postos WHERE id=?", posto)
    ids = [r["id"] for r in banco.q("SELECT id FROM postos WHERE cidade=? AND ativo=1", p["cidade"])]
    vals = [r["preco"] for r in atuais(ids, produto, hoje, 30).values()]
    if len(vals) < 2:
        uf = banco.q1("SELECT uf FROM cidades WHERE ibge=?", p["cidade"])["uf"]
        vals = [r["preco"] for r in banco.q("SELECT pr.preco FROM precos pr JOIN postos po ON po.id=pr.posto JOIN cidades c "
                                             "ON c.ibge=po.cidade WHERE c.uf=? AND pr.produto=? AND pr.dia>=? AND pr.status='ok' "
                                             "LIMIT 3000", uf, produto, (hoje - timedelta(days=30)).isoformat())]
    return statistics.median(vals) if len(vals) >= 2 else None


PONTOS_POR_REP = 10


def ajustar_rep(uid, delta, motivo="", cidade=None):
    """Reputação (controle de confiança) + pontos do ranking (registro por dia e cidade, para semana/mês/local)."""
    if not uid or not delta:
        return
    banco.ex("UPDATE usuarios SET rep=MAX(-50, rep+?) WHERE id=?", delta, uid)
    banco.ex("INSERT INTO pontos (usuario, quando, dia, pts, motivo, cidade) VALUES (?,?,?,?,?,?)",
             uid, time.time(), _hoje().isoformat(), delta * PONTOS_POR_REP, motivo[:20], cidade)


def _cidade_posto(pid):
    r = banco.q1("SELECT cidade FROM postos WHERE id=?", pid)
    return r["cidade"] if r else None


def informar(uid, posto, produto, preco, origem="digitado", hoje=None, dia=None):
    hoje = hoje or _hoje()
    produto = _prod(produto)
    if origem not in ("digitado", "nota", "foto"):
        raise ValueError("Origem inválida.")
    try:
        preco = round(float(str(preco).replace(",", ".")), 3)
    except (TypeError, ValueError):
        raise ValueError("Preço inválido.") from None
    if not preco_valido(produto, preco):
        raise ValueError("Esse preço parece errado. Confira o valor por litro.")
    p = banco.q1("SELECT id, ativo, cidade FROM postos WHERE id=?", int(posto))
    if not p or not p["ativo"]:
        raise ValueError("Posto não encontrado.")
    dia = dia or hoje
    if dia > hoje or dia < hoje - timedelta(days=7):
        raise ValueError("Data fora do período aceito (até 7 dias atrás).")
    u = banco.q1("SELECT * FROM usuarios WHERE id=?", uid)
    if not u or u["bloqueado"]:
        raise ValueError("Acesso suspenso.")
    n = banco.q1("SELECT COUNT(*) n FROM precos WHERE autor=? AND criado>?", uid, time.time() - 86400)["n"]
    if n >= LIM_INFORMAR_DIA:
        raise ValueError("Limite de preços por dia atingido. Obrigado pela ajuda!")
    ja = banco.q1("SELECT * FROM precos WHERE posto=? AND produto=? AND dia=? AND fonte='usuario'", p["id"], produto, dia.isoformat())
    if ja:
        if ja["autor"] == uid:  # corrigiu o próprio preço do dia
            banco.ex("UPDATE precos SET preco=?, origem=?, criado=? WHERE id=?", preco, origem if origem != "digitado" else ja["origem"],
                     time.time(), ja["id"])
            return {"ok": True, "id": ja["id"], "mensagem": "Preço corrigido.", "status": ja["status"]}
        if abs(ja["preco"] - preco) < 0.005:
            r = votar(uid, ja["id"], 1, interno=True)
            if origem == "nota" and ja["origem"] != "nota":
                banco.ex("UPDATE precos SET origem='nota', status='ok' WHERE id=?", ja["id"])
            return {"ok": True, "id": ja["id"], "mensagem": "Esse preço já estava lá: contamos como confirmação. Valeu!", **r}
        if origem == "nota" and ja["origem"] != "nota":  # a nota (prova) substitui o digitado diferente
            ajustar_rep(ja["autor"], -2, "desmentido", p["cidade"])
            banco.ex("DELETE FROM votos WHERE preco=?", ja["id"])
            banco.ex("UPDATE precos SET preco=?, origem='nota', autor=?, criado=?, status='ok', confirma=0, contesta=0 WHERE id=?",
                     preco, uid, time.time(), ja["id"])
            ajustar_rep(uid, 2, "nota", p["cidade"])
            return {"ok": True, "id": ja["id"], "mensagem": "Preço atualizado pela nota fiscal. +20 pontos no ranking!", "status": "ok"}
        raise ValueError(f"Hoje já informaram R$ {ja['preco']:.3f} para esse posto. Se estiver errado, conteste na página do posto."
                         .replace(".", ","))
    status = "ok"
    if origem != "nota":
        normal = _normal_cidade(p["id"], produto, hoje)
        if (normal and abs(preco / normal - 1) > SUSPEITO_PCT) or u["rep"] <= -10:
            status = "suspeito"
    pid = banco.ex("INSERT INTO precos (posto, produto, preco, dia, fonte, origem, autor, criado, status) VALUES (?,?,?,?,?,?,?,?,?)",
                   p["id"], produto, preco, dia.isoformat(), "usuario", origem, uid, time.time(), status)
    if status == "ok":  # suspeito só pontua quando alguém confirmar
        ajustar_rep(uid, 2 if origem == "nota" else 1, origem, p["cidade"])
    return {"ok": True, "id": pid, "status": status,
            "mensagem": f"Valeu pelo aviso! Você ganhou +{20 if origem == 'nota' else 10} pontos no ranking." if status == "ok" else
            "Recebido! O valor está bem fora do normal da cidade: aparece (e você pontua) assim que alguém confirmar."}


def votar(uid, preco_id, voto, interno=False):
    voto = 1 if int(voto) > 0 else -1
    r = banco.q1("SELECT * FROM precos WHERE id=?", int(preco_id))
    if not r or r["fonte"] == "anp":
        raise ValueError("Preço não encontrado.")
    if r["autor"] == uid:
        raise ValueError("Você não pode confirmar o próprio preço.")
    ant = banco.q1("SELECT voto FROM votos WHERE preco=? AND usuario=?", r["id"], uid)
    if ant and ant["voto"] == voto:
        return {"confirma": r["confirma"], "contesta": r["contesta"], "status": r["status"]}
    with banco.transacao():
        if ant:
            banco._con.execute("UPDATE precos SET confirma=confirma-?, contesta=contesta-? WHERE id=?",
                               (1 if ant["voto"] > 0 else 0, 1 if ant["voto"] < 0 else 0, r["id"]))
        banco._con.execute("INSERT OR REPLACE INTO votos VALUES (?,?,?,?)", (r["id"], uid, voto, time.time()))
        banco._con.execute("UPDATE precos SET confirma=confirma+?, contesta=contesta+? WHERE id=?",
                           (1 if voto > 0 else 0, 1 if voto < 0 else 0, r["id"]))
    r = banco.q1("SELECT * FROM precos WHERE id=?", r["id"])
    status = r["status"]
    if r["fonte"] == "usuario":
        if status == "suspeito" and r["confirma"] >= 1 and r["confirma"] > r["contesta"]:
            status = "ok"
        elif status == "ok" and r["origem"] != "nota" and r["contesta"] >= r["confirma"] + 2:
            status = "contestado"
        elif status == "contestado" and r["confirma"] >= r["contesta"]:
            status = "ok"
    cid = _cidade_posto(r["posto"])
    if status != r["status"]:
        banco.ex("UPDATE precos SET status=? WHERE id=?", status, r["id"])
        if r["status"] == "suspeito" and status == "ok":
            ajustar_rep(r["autor"], 2 if r["origem"] == "nota" else 1, r["origem"], cid)
    if not ant and r["autor"]:
        ajustar_rep(r["autor"], 1 if voto > 0 else -1, "confirmado" if voto > 0 else "contestado", cid)
    return {"confirma": r["confirma"], "contesta": r["contesta"], "status": status}


# ------------------------------------------------------------------ página do posto
def posto(pid, uid=None, hoje=None):
    hoje = hoje or _hoje()
    p = banco.q1("SELECT * FROM postos WHERE id=? AND ativo=1", int(pid))
    if not p:
        raise ValueError("Posto não encontrado.")
    c = cidade_info(p["cidade"])
    combustiveis = []
    for prod, nome in PRODUTOS.items():
        a = atuais([p["id"]], prod, hoje).get(p["id"])
        if not a:
            continue
        meu = banco.q1("SELECT voto FROM votos WHERE preco=? AND usuario=?", a["id"], uid) if uid else None
        import ranking
        combustiveis.append({"autor": ranking.autor_publico(a["autor"]) if a["fonte"] == "usuario" else None,
                             "produto": prod, "nome": nome, "preco": a["preco"], "dia": a["dia"], "fonte": a["fonte"],
                             "selo": selo(a), "preco_id": a["id"], "confirma": a["confirma"], "contesta": a["contesta"],
                             "meu_voto": meu["voto"] if meu else 0, "meu": bool(uid and a["autor"] == uid)})
    desde = (hoje - timedelta(days=45)).isoformat()
    hist = {}
    for r in banco.q("SELECT produto, dia, preco, fonte FROM precos WHERE posto=? AND dia>=? AND status='ok' ORDER BY dia",
                     p["id"], desde):
        d = hist.setdefault(r["produto"], {})
        if r["dia"] not in d or PRIORIDADE[r["fonte"]] > d[r["dia"]][1]:
            d[r["dia"]] = (r["preco"], PRIORIDADE[r["fonte"]])
    av = banco.q1("SELECT AVG(nota) nota, AVG(atendimento) atendimento, AVG(banheiro) banheiro, AVG(bomba) bomba, COUNT(*) n "
                  "FROM avaliacoes WHERE posto=?", p["id"])
    minha = banco.q1("SELECT nota, atendimento, banheiro, bomba FROM avaliacoes WHERE posto=? AND usuario=?", p["id"], uid) if uid else None
    fav = bool(uid and banco.q1("SELECT 1 FROM favoritos WHERE usuario=? AND posto=?", uid, p["id"]))
    banco.contar("pagina", p["id"], hoje)
    return {"id": p["id"], "nome": nome_posto(p), "razao": p["razao"], "cnpj": p["cnpj"], "bandeira": p.get("bandeira") or "",
            "endereco": p.get("endereco") or "", "complemento": p.get("complemento") or "", "bairro": p.get("bairro") or "",
            "cep": p.get("cep") or "", "cidade": c, "lat": p.get("lat"), "lng": p.get("lng"), "telefone": p.get("telefone") or "",
            "horario": p.get("horario") or "", "servicos": [s for s in (p.get("servicos") or "").split(",") if s],
            "verificado": bool(p.get("conta")), "combustiveis": combustiveis,
            "historico": {k: [[d, v[0]] for d, v in sorted(x.items())] for k, x in hist.items()},
            "avaliacao": {k: (round(v, 1) if isinstance(v, float) else v) for k, v in av.items()} if av and av["n"] else {"n": 0},
            "minha_avaliacao": minha, "favorito": fav}


def avaliar(uid, pid, c):
    def nota(k, obrig=False):
        v = c.get(k)
        if v in (None, "", 0) and not obrig:
            return None
        try:
            v = int(v)
        except (TypeError, ValueError):
            raise ValueError("Nota inválida.") from None
        if not 1 <= v <= 5:
            raise ValueError("Nota de 1 a 5.")
        return v
    if not banco.q1("SELECT 1 FROM postos WHERE id=? AND ativo=1", int(pid)):
        raise ValueError("Posto não encontrado.")
    banco.ex("INSERT OR REPLACE INTO avaliacoes VALUES (?,?,?,?,?,?,?)", int(pid), uid, nota("nota", True), nota("atendimento"),
             nota("banheiro"), nota("bomba"), time.time())
    return {"ok": True, "mensagem": "Avaliação salva."}


def favoritar(uid, pid, ligar):
    if ligar:
        if banco.q1("SELECT COUNT(*) n FROM favoritos WHERE usuario=?", uid)["n"] >= 50:
            raise ValueError("Limite de 50 favoritos.")
        banco.ex("INSERT OR IGNORE INTO favoritos VALUES (?,?)", uid, int(pid))
    else:
        banco.ex("DELETE FROM favoritos WHERE usuario=? AND posto=?", uid, int(pid))
    return {"ok": True}


def favoritos(uid, produto="gasolina", hoje=None):
    hoje = hoje or _hoje()
    ps = banco.q("SELECT p.* FROM favoritos f JOIN postos p ON p.id=f.posto WHERE f.usuario=? AND p.ativo=1", uid)
    ids = [p["id"] for p in ps]
    pr, nt = atuais(ids, _prod(produto), hoje), notas(ids)
    return [_pub_posto(p, pr.get(p["id"]), nt.get(p["id"]), hoje) for p in ps]


def alertas(uid):
    return banco.q("SELECT a.id, a.cidade, c.nome, c.uf, a.produto, a.limite FROM alertas a JOIN cidades c ON c.ibge=a.cidade "
                   "WHERE a.usuario=?", uid)


def alerta_salvar(uid, c):
    cid = cidade_info(c.get("cidade"))["ibge"]
    prod = _prod(c.get("produto"))
    lim = c.get("limite")
    lim = round(float(str(lim).replace(",", ".")), 3) if lim not in (None, "") else None
    if lim is not None and not preco_valido(prod, lim):
        raise ValueError("Valor do alerta inválido.")
    if banco.q1("SELECT COUNT(*) n FROM alertas WHERE usuario=?", uid)["n"] >= 10:
        raise ValueError("Limite de 10 alertas.")
    banco.ex("DELETE FROM alertas WHERE usuario=? AND cidade=? AND produto=?", uid, cid, prod)
    banco.ex("INSERT INTO alertas (usuario, cidade, produto, limite) VALUES (?,?,?,?)", uid, cid, prod, lim)
    return {"ok": True, "mensagem": "Alerta criado. Ative as notificações para receber."}


def alerta_apagar(uid, aid):
    banco.ex("DELETE FROM alertas WHERE id=? AND usuario=?", int(aid), uid)
    return {"ok": True}


# ------------------------------------------------------------------ nota fiscal (NFC-e) e placa
_COMB = [(r"GNV|GAS NATURAL", "gnv"), (r"S[- ]?10\b", "diesel_s10"), (r"DIESEL|OLEO DIESEL", "diesel"),
         (r"ETANOL|ALCOOL", "etanol"), (r"GASOLINA.*(ADIT|PREMIUM|PODIUM|GRID|V[- ]?POWER)", "aditivada"),
         (r"GASOLINA|GAS\.? ?C\b", "gasolina")]


def produto_do_item(desc):
    t = sem_acento(desc or "")
    for pad, prod in _COMB:
        if re.search(pad, t):
            return prod
    return None


def cnpj_da_chave(chave):
    """Chave de 44 dígitos da NFC-e: posições 7 a 20 são o CNPJ do emitente (o posto)."""
    return chave[6:20] if chave and re.fullmatch(r"\d{44}", chave) else None


def de_nota(uid, nota, chave, hoje=None):
    hoje = hoje or _hoje()
    cnpj = cnpj_da_chave(chave)
    p = banco.q1("SELECT id, fantasia, razao FROM postos WHERE cnpj=? AND ativo=1", cnpj) if cnpj else None
    if not p:
        raise ValueError("Essa nota não é de um posto do cadastro da ANP.")
    if banco.q1("SELECT 1 FROM cache WHERE chave=?", "nota:" + chave):
        raise ValueError("Essa nota já foi usada.")
    dia = date.fromisoformat(nota["data"]) if nota.get("data") else hoje
    out = []
    for it in nota.get("itens") or []:
        prod = produto_do_item(it.get("descricao"))
        unit = it.get("unit")
        if not prod or not unit or not preco_valido(prod, float(unit)):
            continue
        try:
            r = informar(uid, p["id"], prod, unit, "nota", hoje, dia)
            out.append({"produto": prod, "nome": PRODUTOS[prod], "preco": round(float(unit), 3), "mensagem": r["mensagem"]})
        except ValueError as e:
            out.append({"produto": prod, "nome": PRODUTOS[prod], "preco": round(float(unit), 3), "erro": str(e)})
    if not out:
        raise ValueError("Não achei combustível nessa nota.")
    banco.ex("INSERT OR REPLACE INTO cache VALUES (?,?,?)", "nota:" + chave, "1", time.time())  # a mesma nota não conta duas vezes
    return {"ok": True, "posto": {"id": p["id"], "nome": nome_posto(p)}, "itens": out, "dia": dia.isoformat()}


# ------------------------------------------------------------------ portal do posto
def posto_informa(posto_id, itens, hoje=None):
    hoje = hoje or _hoje()
    feitos = []
    for it in (itens or [])[:6]:
        prod = _prod(it.get("produto"))
        try:
            v = round(float(str(it.get("preco")).replace(",", ".")), 3)
        except (TypeError, ValueError):
            raise ValueError("Preço inválido.") from None
        if not preco_valido(prod, v):
            raise ValueError(f"{PRODUTOS[prod]}: preço fora do normal.")
        banco.ex("INSERT INTO precos (posto, produto, preco, dia, fonte, origem, autor, criado) VALUES (?,?,?,?,?,?,?,?) "
                 "ON CONFLICT(posto, produto, dia, fonte) DO UPDATE SET preco=excluded.preco, criado=excluded.criado",
                 posto_id, prod, v, hoje.isoformat(), "posto", "posto", None, time.time())
        feitos.append(prod)
    if not feitos:
        raise ValueError("Informe pelo menos um preço.")
    return {"ok": True, "mensagem": f"{len(feitos)} preço(s) atualizado(s) hoje."}
