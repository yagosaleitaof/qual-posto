"""Anúncios: destaque pago do posto (bloco "Patrocinado" na lista da cidade) e banners (Fin.AI e anunciantes).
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
       "imagem": "", "link": "", "fixo": True}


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
            "imagem": f"/img/a/{a['imagem']}" if a.get("imagem") else "", "link": f"/r/{a['id']}" if a["id"] else config.FIN_LINK}


def destaques(c, itens, hoje=None):
    hoje = hoje or _hoje()
    por_id = {x["id"]: x for x in itens}
    out = []
    for a in _ativos("destaque", c, hoje):
        if a["posto"] in por_id:
            out.append({**por_id[a["posto"]], "anuncio": _pub(a)})
            banco.contar("anuncio_vista", a["id"], hoje)
    random.shuffle(out)
    return out[:3]


def banners(c, hoje=None, n=2):
    hoje = hoje or _hoje()
    ads = _ativos("banner", c, hoje)
    escolhidos = []
    pool = list(ads)
    while pool and len(escolhidos) < n:
        a = random.choices(pool, weights=[max(1, x["peso"] or 1) for x in pool])[0]
        escolhidos.append(a)
        pool.remove(a)
    for a in escolhidos:
        banco.contar("anuncio_vista", a["id"], hoje)
    out = [_pub(a) for a in escolhidos]
    if len(out) < n:
        out.append(_pub(FIN))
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
    m = re.fullmatch(r"data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=]+)", str(dataurl or ""))
    if not m:
        raise ValueError("Imagem inválida (use JPG, PNG ou WEBP).")
    raw = base64.b64decode(m.group(2), validate=True)
    if len(raw) > 2_500_000:
        raise ValueError("Imagem grande demais (máx. 2,5 MB).")
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 25_000_000
    img = Image.open(io.BytesIO(raw))
    img.verify()
    img = Image.open(io.BytesIO(raw))
    img = img.convert("RGB")
    lim = (1200, 400) if tipo == "banner" else (600, 600)
    img.thumbnail(lim)
    nome = secrets.token_hex(12) + ".webp"
    img.save(os.path.join(pasta(), nome), "WEBP", quality=82)
    return nome


def salvar(c):
    tipo = c.get("tipo")
    if tipo not in ("banner", "destaque"):
        raise ValueError("Tipo inválido.")
    posto = int(c["posto"]) if c.get("posto") else None
    if tipo == "destaque" and not (posto and banco.q1("SELECT 1 FROM postos WHERE id=?", posto)):
        raise ValueError("Destaque precisa de um posto válido.")
    uf = (c.get("uf") or "").upper() or None
    if uf and uf not in UFS:
        raise ValueError("UF inválida.")
    cidade = int(c["cidade"]) if c.get("cidade") else None
    ini, fim = (str(c.get(k) or "")[:10] or None for k in ("inicio", "fim"))
    for d in (ini, fim):
        if d:
            date.fromisoformat(d)
    dados = (tipo, texto(c.get("titulo"), 60), texto(c.get("texto"), 160), _link(c.get("link")), posto, uf, cidade, ini, fim,
             1 if c.get("ativo", True) else 0, max(1, min(10, int(c.get("peso") or 1))), texto(c.get("anunciante"), 80))
    img = _imagem(c["imagem"], tipo) if c.get("imagem") else None
    if c.get("id"):
        a = banco.q1("SELECT * FROM anuncios WHERE id=?", int(c["id"]))
        if not a:
            raise ValueError("Anúncio não encontrado.")
        banco.ex("UPDATE anuncios SET tipo=?, titulo=?, texto=?, link=?, posto=?, uf=?, cidade=?, inicio=?, fim=?, ativo=?, peso=?, "
                 "anunciante=? WHERE id=?", *dados, a["id"])
        if img:
            if a["imagem"]:
                try:
                    os.remove(os.path.join(pasta(), a["imagem"]))
                except OSError:
                    pass
            banco.ex("UPDATE anuncios SET imagem=? WHERE id=?", img, a["id"])
        return {"ok": True, "id": a["id"], "mensagem": "Anúncio atualizado."}
    aid = banco.ex("INSERT INTO anuncios (tipo, titulo, texto, link, posto, uf, cidade, inicio, fim, ativo, peso, anunciante, imagem, criado) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", *dados, img, time.time())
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
    rs = banco.q("SELECT a.*, (SELECT SUM(n) FROM estat WHERE tipo='anuncio_vista' AND ref=a.id) vistas, "
                 "(SELECT SUM(n) FROM estat WHERE tipo='anuncio_clique' AND ref=a.id) cliques FROM anuncios a ORDER BY a.id DESC")
    for r in rs:
        r["imagem_url"] = f"/img/a/{r['imagem']}" if r["imagem"] else ""
    return rs
