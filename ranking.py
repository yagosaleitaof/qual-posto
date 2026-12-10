"""Ranking de quem informa preços: pontos, estrelas e classificação (semana, mês ou geral; Brasil, estado ou cidade).

Pontos (10 por unidade de reputação):
- preço digitado ou por foto publicado: +10 · por nota fiscal: +20 (preço suspeito só pontua quando alguém confirma)
- cada confirmação recebida: +10 · cada contestação: −10 · preço desmentido por nota fiscal: −20
Estrelas pelo total de pontos: 100 ★ · 500 ★★ · 1.500 ★★★ · 4.000 ★★★★ · 10.000 ★★★★★
No ranking aparece o apelido (ou "Colaborador XXXX" se a pessoa não escolheu um); quem quiser pode não aparecer."""
import re
from datetime import timedelta

import banco
from util import hmac_hex, hoje as _hoje, texto

NIVEIS = [(10000, 5, "Lenda da bomba"), (4000, 4, "Mestre do litro"), (1500, 3, "Fiscal de posto"), (500, 2, "Caçador de preço"),
          (100, 1, "Colaborador"), (0, 0, "Iniciante")]
PROIBIDAS = {"admin", "administrador", "suporte", "qualposto", "qual posto", "anp", "oficial", "moderador"}
FEIAS = re.compile(r"(porra|caralho|merda|puta|buceta|cu\b|viado|fdp|pqp|bosta|arrombad|corno|vagabund)", re.I)


# ------------------------------------------------------------------ foto do perfil
FOTO_LADO = 256


def guardar_foto(uid, dados, origem):
    """Abre, confere, corta em quadrado, reduz para 256 px e regrava em WEBP (tira metadados, como localização da foto)."""
    import io

    from PIL import Image, ImageOps
    if not dados or len(dados) > 3_000_000:
        raise ValueError("Foto grande demais.")
    Image.MAX_IMAGE_PIXELS = 30_000_000
    try:
        img = Image.open(io.BytesIO(dados))
        img.verify()
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(dados))).convert("RGB")
    except Exception:  # noqa: BLE001
        raise ValueError("Não consegui abrir essa imagem.") from None
    img = ImageOps.fit(img, (FOTO_LADO, FOTO_LADO))
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=80)
    v = int(__import__("time").time())
    banco.ex("INSERT INTO fotos VALUES (?,?,?,?,?) ON CONFLICT(usuario) DO UPDATE SET img=excluded.img, origem=excluded.origem, "
             "versao=excluded.versao", uid, hmac_hex("foto", uid, 20), buf.getvalue(), origem, v)
    return v


def apagar_foto(uid):
    banco.ex("DELETE FROM fotos WHERE usuario=?", uid)


def foto_url(uid, publico=True):
    r = banco.q1("SELECT f.tok, f.versao, u.oculto FROM fotos f JOIN usuarios u ON u.id=f.usuario WHERE f.usuario=?", uid)
    if not r or (publico and r["oculto"]):
        return ""
    return f"/f/{r['tok']}.webp?v={r['versao']}"


def foto_por_tok(tok):
    r = banco.q1("SELECT f.img, u.oculto, u.bloqueado FROM fotos f JOIN usuarios u ON u.id=f.usuario WHERE f.tok=?", tok)
    return r["img"] if r and not r["bloqueado"] else None


async def foto_gravatar(http, uid, email):
    """No primeiro login: se a pessoa tem foto no Gravatar (ligada ao e-mail), traz uma vez e guarda aqui.
    Só sai o hash SHA-256 do e-mail (é assim que o Gravatar funciona); o e-mail não fica guardado."""
    import hashlib
    import logging

    import externo
    if http is None or banco.q1("SELECT 1 FROM fotos WHERE usuario=?", uid):
        return
    h = hashlib.sha256(email.strip().lower().encode()).hexdigest()
    url = f"https://gravatar.com/avatar/{h}"
    if not externo.permitido(url):
        return
    try:
        r = await http.get(url, params={"s": FOTO_LADO, "d": "404"}, timeout=6)
        if r.status_code == 200 and len(r.content) < 1_000_000:
            guardar_foto(uid, r.content, "gravatar")
    except Exception as e:  # noqa: BLE001
        logging.getLogger("qp").info("gravatar: %s", type(e).__name__)


def nivel(pontos):
    for minimo, estrelas, nome in NIVEIS:
        if pontos >= minimo:
            prox = next((m for m, _, _ in reversed(NIVEIS) if m > pontos), None)
            return {"estrelas": estrelas, "nivel": nome, "proximo": prox}
    return {"estrelas": 0, "nivel": "Iniciante", "proximo": 100}


def nome_publico(u):
    return u.get("apelido") or f"Colaborador {hmac_hex('apelido', u['id'], 4).upper()}"


def total(uid):
    r = banco.q1("SELECT COALESCE(SUM(pts),0) t FROM pontos WHERE usuario=?", uid)
    return max(0, r["t"])


def _desde(periodo, hoje):
    if periodo == "semana":
        return (hoje - timedelta(days=6)).isoformat()
    if periodo == "mes":
        return hoje.replace(day=1).isoformat()
    if periodo == "geral":
        return "0000"
    raise ValueError("Período inválido.")


def classificacao(periodo="mes", escopo="brasil", ref=None, uid=None, hoje=None, limite=50):
    hoje = hoje or _hoje()
    desde = _desde(periodo, hoje)
    onde, args = "p.dia>=?", [desde]
    if escopo == "uf":
        if not ref or not re.fullmatch(r"[A-Za-z]{2}", str(ref)):
            raise ValueError("Estado inválido.")
        onde += " AND c.uf=?"
        args.append(str(ref).upper())
    elif escopo == "cidade":
        onde += " AND p.cidade=?"
        args.append(int(ref))
    elif escopo != "brasil":
        raise ValueError("Escopo inválido.")
    rs = banco.q(f"SELECT p.usuario, SUM(p.pts) pts, SUM(CASE WHEN p.motivo IN ('digitado','foto','nota') THEN 1 ELSE 0 END) precos "
                 f"FROM pontos p LEFT JOIN cidades c ON c.ibge=p.cidade JOIN usuarios u ON u.id=p.usuario "
                 f"WHERE {onde} AND u.bloqueado=0 GROUP BY p.usuario HAVING SUM(p.pts)>0 ORDER BY pts DESC, MIN(p.quando)", *args)
    usuarios = {u["id"]: u for u in banco.q(f"SELECT id, apelido, oculto FROM usuarios WHERE id IN ({','.join('?' * len(rs))})",
                                            *[r["usuario"] for r in rs])} if rs else {}
    lista, eu = [], None
    pos = 0
    for r in rs:
        u = usuarios.get(r["usuario"])
        if not u:
            continue
        pos += 1
        tot = total(u["id"])
        item = {"posicao": pos, "nome": "Anônimo" if u["oculto"] else nome_publico(u), "pontos": r["pts"], "precos": r["precos"],
                "foto": "" if u["oculto"] else foto_url(u["id"]),
                **nivel(tot), "eu": u["id"] == uid}
        if item["eu"]:
            eu = item
        if pos <= limite:
            lista.append(item)
    return {"periodo": periodo, "escopo": escopo, "ref": ref, "lista": lista, "eu": eu, "participantes": pos}


def meu_resumo(uid):
    u = banco.q1("SELECT id, apelido, oculto FROM usuarios WHERE id=?", uid)
    tot = total(uid)
    geral = classificacao("geral", uid=uid, limite=0)
    return {"pontos": tot, **nivel(tot), "apelido": u["apelido"] or "", "nome": nome_publico(u), "oculto": bool(u["oculto"]),
            "foto": foto_url(uid, publico=False),
            "posicao_geral": geral["eu"]["posicao"] if geral["eu"] else None, "participantes": geral["participantes"]}


def definir_apelido(uid, apelido, oculto):
    a = texto(apelido, 20).strip()
    if a:
        if not re.fullmatch(r"[\wÀ-ÿ][\wÀ-ÿ .\-]{2,19}", a):
            raise ValueError("Apelido de 3 a 20 letras ou números (pode ter espaço, ponto e hífen).")
        if a.lower() in PROIBIDAS or FEIAS.search(a) or re.search(r"(https?|www\.|\.com|@)", a, re.I):
            raise ValueError("Escolha outro apelido.")
        dono = banco.q1("SELECT id FROM usuarios WHERE lower(apelido)=lower(?)", a)
        if dono and dono["id"] != uid:
            raise ValueError("Esse apelido já está em uso.")
    banco.ex("UPDATE usuarios SET apelido=?, oculto=? WHERE id=?", a or None, 1 if oculto else 0, uid)
    return {"ok": True, "mensagem": "Salvo."}


def autor_publico(uid):
    """Como o autor de um preço aparece na página do posto (None se escolheu não aparecer)."""
    if not uid:
        return None
    u = banco.q1("SELECT id, apelido, oculto, bloqueado FROM usuarios WHERE id=?", uid)
    if not u or u["oculto"] or u["bloqueado"]:
        return None
    return {"nome": nome_publico(u), "foto": foto_url(uid), **nivel(total(uid))}
