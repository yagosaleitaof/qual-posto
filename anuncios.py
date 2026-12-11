"""Anúncios, dois tipos:
- destaque: o posto que assina fica sempre no bloco "Patrocinado" da cidade dele (e marcado na lista e no mapa) enquanto
  a assinatura vale. A cidade vem do próprio posto.
- banner ("anúncio de marca"): logo ou banner de qualquer empresa, mostrado como num blog em várias telas (lista, posto,
  ranking, viagem), para o Brasil, um estado ou uma cidade, sorteado pelo peso. Sem anunciante, aparece o do Fin.AI.
Tudo cadastrado pelo administrador. A imagem enviada é aberta, reduzida e regravada (WEBP), o que tira metadados
e qualquer conteúdo escondido. O clique passa por /r/<id> (conta o clique e só leva ao link cadastrado)."""
import base64
import io
import os
import random
import re
import secrets
import time
from datetime import date

import banco
import config
from util import UFS, hoje as _hoje, texto

FIN = {"id": 0, "tipo": "banner", "titulo": "Fin.AI", "texto": "Organize seu dinheiro: gastos, cartões e contas num só lugar.",
       "imagem": "", "link": "", "fixo": True, "formato": "logo"}
MAX_DESTAQUES = 6
LUGARES = ("topo", "lista", "lateral", "fim")      # antes dos postos · entre os postos (depois do nº `ordem`) · lateral · fim
TELAS = ("lista", "posto", "ranking", "rota")


def pasta():
    p = os.path.join(config.DADOS, "anuncios")
    os.makedirs(p, exist_ok=True)
    return p


def _ativos(tipo, c, hoje):
    h = hoje.isoformat()
    return banco.q("SELECT * FROM anuncios WHERE tipo=? AND ativo=1 AND (inicio IS NULL OR inicio<=?) AND (fim IS NULL OR fim>=?) "
                   "AND (cidade IS NULL OR cidade=?) AND (uf IS NULL OR uf=?)", tipo, h, h, c["ibge"], c["uf"])


def _pub(a):
    return {"id": a["id"], "tipo": a["tipo"], "titulo": a["titulo"] or "", "texto": a["texto"] or "",
            "imagem": f"/img/a/{a['imagem']}" if a.get("imagem") else "", "link": f"/r/{a['id']}" if a["id"] else config.FIN_LINK,
            "formato": a.get("formato") or "largo", "lugar": a.get("lugar") or "lista", "ordem": a.get("ordem") or 5}


def destaques(c, itens, hoje=None):
    hoje = hoje or _hoje()
    por_id = {x["id"]: x for x in itens}
    out = []
    vistos = set()
    for a in _ativos("destaque", c, hoje):
        if a["posto"] in por_id and a["posto"] not in vistos:
            vistos.add(a["posto"])
            por_id[a["posto"]]["destaque"] = True  # também marcado na lista e no mapa
            out.append({**por_id[a["posto"]], "anuncio": _pub(a)})
    random.shuffle(out)  # mais de um assinante: a ordem do bloco varia a cada visita
    out = out[:MAX_DESTAQUES]
    for x in out:
        banco.contar("anuncio_vista", x["anuncio"]["id"], hoje)
    return out


def banners(c, hoje=None, n=2, fin=True):
    hoje = hoje or _hoje()
    ads = _ativos("banner", c, hoje) if c else banco.q(
        "SELECT * FROM anuncios WHERE tipo='banner' AND ativo=1 AND (inicio IS NULL OR inicio<=?) AND (fim IS NULL OR fim>=?) "
        "AND cidade IS NULL AND uf IS NULL", hoje.isoformat(), hoje.isoformat())
    escolhidos = []
    pool = list(ads)
    while pool and len(escolhidos) < n:
        a = random.choices(pool, weights=[max(1, x["peso"] or 1) for x in pool])[0]
        escolhidos.append(a)
        pool.remove(a)
    for a in escolhidos:
        banco.contar("anuncio_vista", a["id"], hoje)
    out = [_pub(a) for a in escolhidos]
    if len(out) < n and fin:
        out.append(_pub(FIN))
    return out


def para_tela(c, tela, hoje=None):
    """Anúncios de marca de uma tela, cada um no lugar escolhido no painel. Quando dois disputam o mesmo lugar
    (mesmo lugar e, entre os postos, mesma posição), o peso sorteia um. Sem nenhum, o do Fin.AI vai para o fim."""
    hoje = hoje or _hoje()
    h = hoje.isoformat()
    base = ("SELECT * FROM anuncios WHERE tipo='banner' AND ativo=1 AND (inicio IS NULL OR inicio<=?) AND (fim IS NULL OR fim>=?) "
            "AND (',' || COALESCE(telas, 'lista,posto,ranking,rota') || ',') LIKE ?")
    if c:
        ads = banco.q(base + " AND (cidade IS NULL OR cidade=?) AND (uf IS NULL OR uf=?)", h, h, f"%,{tela},%", c["ibge"], c["uf"])
    else:
        ads = banco.q(base + " AND cidade IS NULL AND uf IS NULL", h, h, f"%,{tela},%")
    grupos = {}
    for a in ads:
        lugar = a.get("lugar") if a.get("lugar") in LUGARES else "lista"
        grupos.setdefault((lugar, (a.get("ordem") or 5) if lugar == "lista" else 0), []).append(a)
    out = []
    for lista in grupos.values():
        a = random.choices(lista, weights=[max(1, x["peso"] or 1) for x in lista])[0]
        banco.contar("anuncio_vista", a["id"], hoje)
        out.append(_pub(a))
    if not out:
        out.append({**_pub(FIN), "lugar": "fim"})
    out.sort(key=lambda x: (LUGARES.index(x["lugar"]), x["ordem"]))
    return out


def clique(aid):
    a = banco.q1("SELECT id, link, posto FROM anuncios WHERE id=?", int(aid))
    if not a:
        return None
    banco.contar("anuncio_clique", a["id"])
    if a["link"]:
        return a["link"]
    return f"/#/posto/{a['posto']}" if a["posto"] else "/"


# ------------------------------------------------------------------ administração
def _link(v):
    v = str(v or "").strip()
    if not v:
        return ""
    if not re.fullmatch(r"https://[A-Za-z0-9.\-]+(:\d+)?(/[^\s<>\"']*)?", v) or len(v) > 300:
        raise ValueError("O link precisa começar com https:// e não pode ter espaços.")
    return v


def _imagem(dataurl, tipo):
    """Abre, confere e regrava em WEBP (tira metadados). Devolve (arquivo, formato): 'largo' (banner, até 1200×400)
    ou 'logo' (quadrada/vertical, até 400×400)."""
    m = re.fullmatch(r"data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=]+)", str(dataurl or ""))
    if not m:
        raise ValueError("Imagem inválida (use JPG, PNG ou WEBP).")
    raw = base64.b64decode(m.group(2), validate=True)
    if len(raw) > 2_500_000:
        raise ValueError("Imagem grande demais (máx. 2,5 MB).")
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 25_000_000
    img = Image.open(io.BytesIO(raw))
    img.verify()
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw)))
    fundo = Image.new("RGBA", img.size, (255, 255, 255, 255)) if img.mode in ("RGBA", "LA", "P") else None
    img = Image.alpha_composite(fundo, img.convert("RGBA")).convert("RGB") if fundo else img.convert("RGB")
    formato = "largo" if img.width >= img.height * 2 else "logo"
    img.thumbnail((1200, 400) if formato == "largo" else (400, 400))
    nome = secrets.token_hex(12) + ".webp"
    img.save(os.path.join(pasta(), nome), "WEBP", quality=84)
    return nome, formato


def _cidade(c, uf):
    """Cidade do anúncio: código IBGE ou nome (com a UF)."""
    v = str(c.get("cidade") or "").strip()
    if not v:
        return None
    if v.isdigit():
        if not banco.q1("SELECT 1 FROM cidades WHERE ibge=?", int(v)):
            raise ValueError("Cidade não encontrada.")
        return int(v)
    if not uf:
        raise ValueError("Escolha a UF da cidade.")
    import anp
    ib = anp.cidade_por_nome(uf, v)
    if not ib:
        raise ValueError(f"Cidade “{v}” não encontrada em {uf}. Escolha na lista.")
    return ib


def salvar(c):
    tipo = c.get("tipo")
    if tipo not in ("banner", "destaque"):
        raise ValueError("Tipo inválido.")
    posto = int(c["posto"]) if c.get("posto") else None
    if tipo == "destaque" and not (posto and banco.q1("SELECT 1 FROM postos WHERE id=?", posto)):
        raise ValueError("Destaque precisa de um posto válido.")
    uf = (c.get("uf") or "").upper().strip() or None
    if uf and uf not in UFS:
        raise ValueError("UF inválida.")
    cidade = _cidade(c, uf)
    if tipo == "destaque":  # o destaque vale na cidade do próprio posto
        pc = banco.q1("SELECT po.cidade, ci.uf FROM postos po JOIN cidades ci ON ci.ibge=po.cidade WHERE po.id=?", posto)
        cidade, uf = pc["cidade"], pc["uf"]
    elif cidade:
        uf = banco.q1("SELECT uf FROM cidades WHERE ibge=?", cidade)["uf"]
    if tipo == "banner" and not (c.get("titulo") or c.get("imagem") or c.get("id")):
        raise ValueError("Anúncio de marca precisa de um nome ou de uma imagem.")
    ini, fim = (str(c.get(k) or "")[:10] or None for k in ("inicio", "fim"))
    for d in (ini, fim):
        if d:
            date.fromisoformat(d)
    lugar = c.get("lugar") if c.get("lugar") in LUGARES else "lista"
    ordem = max(1, min(50, int(c.get("ordem") or 5)))
    telas = ",".join(t for t in TELAS if t in str(c.get("telas") or ",".join(TELAS)).split(",")) or "lista"
    dados = (tipo, texto(c.get("titulo"), 60), texto(c.get("texto"), 160), _link(c.get("link")), posto, uf, cidade, ini, fim,
             1 if c.get("ativo", True) else 0, max(1, min(10, int(c.get("peso") or 1))), texto(c.get("anunciante"), 80), lugar, ordem, telas)
    img, formato = _imagem(c["imagem"], tipo) if c.get("imagem") else (None, None)
    if c.get("id"):
        a = banco.q1("SELECT * FROM anuncios WHERE id=?", int(c["id"]))
        if not a:
            raise ValueError("Anúncio não encontrado.")
        banco.ex("UPDATE anuncios SET tipo=?, titulo=?, texto=?, link=?, posto=?, uf=?, cidade=?, inicio=?, fim=?, ativo=?, peso=?, "
                 "anunciante=?, lugar=?, ordem=?, telas=? WHERE id=?", *dados, a["id"])
        if img:
            if a["imagem"]:
                try:
                    os.remove(os.path.join(pasta(), a["imagem"]))
                except OSError:
                    pass
            banco.ex("UPDATE anuncios SET imagem=?, formato=? WHERE id=?", img, formato, a["id"])
        return {"ok": True, "id": a["id"], "mensagem": "Anúncio atualizado."}
    aid = banco.ex("INSERT INTO anuncios (tipo, titulo, texto, link, posto, uf, cidade, inicio, fim, ativo, peso, anunciante, lugar, ordem, telas, "
                   "imagem, formato, criado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", *dados, img, formato or "largo", time.time())
    return {"ok": True, "id": aid, "mensagem": "Anúncio criado."}


def apagar(aid):
    a = banco.q1("SELECT * FROM anuncios WHERE id=?", int(aid))
    if a and a["imagem"]:
        try:
            os.remove(os.path.join(pasta(), a["imagem"]))
        except OSError:
            pass
    banco.ex("DELETE FROM anuncios WHERE id=?", int(aid))
    return {"ok": True}


def listar():
    rs = banco.q("SELECT a.*, ci.nome cidade_nome, COALESCE(po.fantasia, po.razao) posto_nome, "
                 "(SELECT SUM(n) FROM estat WHERE tipo='anuncio_vista' AND ref=a.id) vistas, "
                 "(SELECT SUM(n) FROM estat WHERE tipo='anuncio_clique' AND ref=a.id) cliques FROM anuncios a "
                 "LEFT JOIN cidades ci ON ci.ibge=a.cidade LEFT JOIN postos po ON po.id=a.posto ORDER BY a.id DESC")
    for r in rs:
        r["imagem_url"] = f"/img/a/{r['imagem']}" if r["imagem"] else ""
    return rs
