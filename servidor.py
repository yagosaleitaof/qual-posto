"""Servidor do site (PWA). Rode: python servidor.py

Segurança (leia antes de mexer)
- Escuta só em 127.0.0.1; quem chega de fora é o Cloudflare Tunnel (sem porta aberta na VM).
- Sessões só em cookie __Host- (HttpOnly, Secure, SameSite=Strict); no banco só o hash do token.
- Escrita exige o cabeçalho X-QP e Origin do próprio site (anti-CSRF), corpo JSON pequeno e validado.
- Limites por IP, por conta e por ação; erros genéricos (nada de detalhe interno para fora).
- Cabeçalhos: CSP sem script inline, HSTS, nosniff, sem frame, Permissions-Policy mínima.
- Painel do administrador: e-mail da lista ADMIN_EMAILS + código do app autenticador; sai sozinho após 30 min parado; aparelho lembrado reabre sem o código por 30 dias."""
import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import time
from datetime import timedelta
from collections import defaultdict, deque

from aiohttp import web

import anp
import anuncios
import convites
import banco
import config
import contas
import geo
import leitura
import portal
import precos
import push
import ranking
import termos
from util import PRODUTOS, hoje, texto, so_digitos

log = logging.getLogger("qp")
logging.getLogger("aiohttp.access").setLevel(logging.WARNING)  # não registra IPs nem caminhos
PASTA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "estatico")
CK = {"u": "__Host-qp", "p": "__Host-qpp", "a": "__Host-qpa", "ad": "__Host-qpad"}
_janelas = defaultdict(deque)
_http = None
ESTATICOS = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "application/javascript"),
             "/app.css": ("app.css", "text/css"), "/mapa.js": ("mapa.js", "application/javascript"),
             "/leaflet.css": ("leaflet.css", "text/css"), "/sw.js": ("sw.js", "application/javascript"), "/tema.js": ("tema.js", "application/javascript"),
             "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
             "/icone.svg": ("icone.svg", "image/svg+xml"), "/icone-192.png": ("icone-192.png", "image/png"),
             "/icone-512.png": ("icone-512.png", "image/png"), "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"), "/robots.txt": ("robots.txt", "text/plain"),
             "/compartilhar.jpg": ("compartilhar.jpg", "image/jpeg")}


def _csp():
    ts = "https://challenges.cloudflare.com" if config.TURNSTILE_SITE else ""
    return (f"default-src 'none'; script-src 'self' {ts}; style-src 'self'; img-src 'self' data: blob: https://tile.openstreetmap.org; "
            f"connect-src 'self'; font-src 'self'; manifest-src 'self'; worker-src 'self'; frame-src {ts or chr(39) + 'none' + chr(39)}; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'").replace("  ", " ")


@web.middleware
async def cabecalhos(req, handler):
    try:
        resp = await handler(req)
    except web.HTTPException as e:
        resp = e
    except Exception:  # noqa: BLE001
        log.exception("erro em %s", req.path)
        resp = _json({"erro": "Erro interno. Tente de novo."}, 500)
    h = resp.headers
    h["Content-Security-Policy"] = _csp()
    h["X-Content-Type-Options"] = "nosniff"
    h["X-Frame-Options"] = "DENY"
    h["Referrer-Policy"] = "strict-origin-when-cross-origin"
    h["Permissions-Policy"] = "camera=(self), geolocation=(self), microphone=(), payment=(), usb=(), interest-cohort=()"
    h["Cross-Origin-Opener-Policy"] = "same-origin"
    h["Cross-Origin-Resource-Policy"] = "same-origin"
    h["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    if req.path.startswith("/api"):
        h["Cache-Control"] = "no-store"
    return resp


def _json(d, status=200):
    return web.json_response(d, status=status, dumps=lambda o: json.dumps(o, ensure_ascii=False, default=str))


def _erro(msg, status=400):
    return _json({"erro": msg}, status)


def _ip(req):
    return req.headers.get("CF-Connecting-IP") or req.remote or "?"


def limite(chave, n, janela):
    q = _janelas[chave]
    agora = time.monotonic()
    while q and agora - q[0] > janela:
        q.popleft()
    if len(q) >= n:
        return False
    q.append(agora)
    if len(_janelas) > 50000:
        _janelas.clear()
    return True


def _origem_ok(req):
    if config.TESTE:
        return True
    o = req.headers.get("Origin")
    return o is None or o.rstrip("/") == config.SITE_URL


def _cookie(resp, tipo, tok):
    resp.set_cookie(CK[tipo], tok, max_age=contas.SESSAO_DIAS[tipo] * 86400, path="/", secure=True, httponly=True, samesite="Strict")
    return resp


def _sessao(req, tipo):
    s = contas.ler_sessao(req.cookies.get(CK[tipo]))
    return s if s and s["tipo"] == tipo else None


def api(tipo=None, escrita=False, max_kb=8, lim=None, mfa=False):
    """tipo: None (aberta), 'u' (pessoa), 'p' (posto), 'a' (admin). lim: (n, segundos) por conta/IP para esta ação."""
    def deco(f):
        async def h(req):
            ip = _ip(req)
            if not limite(f"ip:{ip}", 240, 60):
                return _erro("Muitas requisições. Espere um pouco.", 429)
            if escrita and (req.headers.get("X-QP") != "1" or not _origem_ok(req)):
                return _erro("Requisição inválida.", 403)
            s = None
            if tipo:
                s = _sessao(req, tipo)
                if not s:
                    return _erro("Entre para continuar.", 401)
                if tipo == "u":
                    u = banco.q1("SELECT bloqueado FROM usuarios WHERE id=?", s["ref"])
                    if not u or u["bloqueado"]:
                        return _erro("Acesso suspenso.", 403)
                if mfa and not s["mfa"]:
                    return _erro("Ative a verificação em duas etapas.", 403)
            if lim and not limite(f"{f.__name__}:{s['ref'] if s else ip}", *lim):
                return _erro("Muitas tentativas. Espere um pouco.", 429)
            corpo = {}
            if escrita:
                if req.content_type != "application/json":
                    return _erro("Formato inválido.", 415)
                if (req.content_length or 0) > max_kb * 1024:
                    return _erro("Dados grandes demais.", 413)
                # lê o corpo inteiro (read(n) devolve só o que já chegou: fotos grandes vinham cortadas)
                bruto = bytearray()
                while True:
                    pedaco = await req.content.read(65536)
                    if not pedaco:
                        break
                    bruto += pedaco
                    if len(bruto) > max_kb * 1024:
                        return _erro("Dados grandes demais.", 413)
                try:
                    corpo = json.loads(bytes(bruto))
                except ValueError:
                    return _erro("Dados inválidos.")
                if not isinstance(corpo, dict):
                    return _erro("Dados inválidos.")
            try:
                r = f(req, s, corpo)
                if asyncio.iscoroutine(r):
                    r = await r
                return _json(r) if isinstance(r, (dict, list)) else r
            except ValueError as e:
                return _erro(str(e)[:220])
        h.__name__ = f.__name__
        return h
    return deco


def _uid(s):
    return s["ref"] if s else None


def _pesquisa_sessao(req):
    s = _sessao(req, "u")
    if config.PESQUISA_EXIGE_LOGIN and not s:
        raise ValueError("Entre com seu e-mail para ver os preços.")
    return s


# ------------------------------------------------------------------ público / entrar
_visitas_pub = {"ts": 0.0, "n": None}


def visitas_publicas():
    """Pessoas únicas (soma dos dias) nos últimos 30 dias, para o rodapé; None abaixo do mínimo. Cache de 10 min."""
    if time.time() - _visitas_pub["ts"] > 600:
        n = banco.q1("SELECT COALESCE(SUM(n),0) n FROM estat WHERE tipo='visitante' AND ref=0 AND dia>=?",
                     (hoje() - timedelta(days=29)).isoformat())["n"]
        _visitas_pub.update(ts=time.time(), n=n if n >= config.CONTADOR_MINIMO else None)
    return _visitas_pub["n"]


@api()
def publico(req, s, _):
    eu = _sessao(req, "u")
    u = banco.q1("SELECT id, email_h, rep, cidade FROM usuarios WHERE id=?", eu["ref"]) if eu else None
    return {"site": config.SITE_NOME, "turnstile": config.TURNSTILE_SITE, "exige_login": config.PESQUISA_EXIGE_LOGIN,
            "produtos": PRODUTOS, "contato": config.CONTATO, "visitas": visitas_publicas(),
            "eu": {"id": u["id"], "rep": u["rep"], "cidade": u["cidade"], "admin": contas.eh_admin(u["email_h"])} if u else None,
            "posto": bool(_sessao(req, "p")), "push": push.chave_publica() if u else None}


@api(escrita=True, lim=(5, 3600))
async def pedir_codigo(req, s, c):
    if not limite(f"cod_ip:{_ip(req)}", 20, 3600):
        raise ValueError("Muitos pedidos deste lugar. Tente mais tarde.")
    from util import email_ok
    email = email_ok(c.get("email"))
    if contas.descartavel(email):
        raise ValueError("Use um e-mail seu de verdade: e-mail temporário não é aceito.")
    if not await contas.turnstile_ok(_http, c.get("turnstile"), _ip(req)):
        raise ValueError("Confirme que você não é um robô.")
    if not limite(f"cod_email:{email}", 5, 3600):
        raise ValueError("Muitos códigos para esse e-mail. Tente mais tarde.")
    cod = contas.novo_codigo(email)
    await contas.enviar_email(_http, email, f"{cod} é seu código do {config.SITE_NOME}",
                              f"Seu código para entrar no {config.SITE_NOME}: {cod}\n\nVale por 10 minutos. Se não foi você, ignore este e-mail.")
    novo = not banco.q1("SELECT 1 FROM usuarios WHERE email_h=?", __import__("util").email_h(email))
    return {"ok": True, "novo": novo, "mensagem": "Enviamos um código de 6 dígitos para o seu e-mail."}


_tarefas_soltas = set()


def _segundo_plano(coro):
    """create_task guardando a referência (sem isso o Python pode descartar a tarefa no meio)."""
    t = asyncio.create_task(coro)
    _tarefas_soltas.add(t)
    t.add_done_callback(_tarefas_soltas.discard)


@api(escrita=True, lim=(15, 600))
def entrar(req, s, c):
    from util import email_ok
    eh = contas.conferir_codigo(email_ok(c.get("email")), c.get("codigo"))
    email = email_ok(c.get("email"))
    u, novo = contas.entrar_usuario(eh, bool(c.get("aceito")))
    _segundo_plano(ranking.foto_gravatar(_http, u["id"], email))
    tok = contas.criar_sessao("u", u["id"], req.headers.get("User-Agent", ""))
    banco.auditar(f"u:{u['id']}", "entrou_novo" if novo else "entrou")
    return _cookie(_json({"ok": True, "novo": novo}), "u", tok)


async def sair(req):
    if req.headers.get("X-QP") != "1":
        return _erro("Requisição inválida.", 403)
    resp = _json({"ok": True})
    for nome in CK.values():
        if req.cookies.get(nome):
            contas.encerrar(req.cookies.get(nome))
            resp.del_cookie(nome, path="/", secure=True, httponly=True, samesite="Strict")
    return resp


@api("u")
def eu_dados(req, s, _):
    uid = s["ref"]
    return {"aviso": "Guardamos só um código do seu e-mail (não o e-mail em si) e o que você informou.",
            "conta": banco.q1("SELECT criado, rep, termos, apelido, oculto FROM usuarios WHERE id=?", uid),
            "pontos": banco.q("SELECT dia, pts, motivo, cidade FROM pontos WHERE usuario=?", uid),
            "foto": (banco.q1("SELECT origem, versao FROM fotos WHERE usuario=?", uid) or None),
            "precos": banco.q("SELECT posto, produto, preco, dia, origem, status FROM precos WHERE autor=?", uid),
            "votos": banco.q("SELECT preco, voto, criado FROM votos WHERE usuario=?", uid),
            "avaliacoes": banco.q("SELECT posto, nota, atendimento, banheiro, bomba, criado FROM avaliacoes WHERE usuario=?", uid),
            "favoritos": banco.q("SELECT posto FROM favoritos WHERE usuario=?", uid), "alertas": precos.alertas(uid),
            "aparelhos": banco.q("SELECT aparelho, criado, ultimo FROM sessoes WHERE tipo='u' AND ref=?", uid)}


@api("u", escrita=True, lim=(3, 3600))
def eu_apagar(req, s, c):
    if c.get("confirmar") != "APAGAR":
        raise ValueError('Digite APAGAR para confirmar.')
    uid = s["ref"]
    with banco.transacao():
        for sql in ("DELETE FROM votos WHERE usuario=?", "DELETE FROM avaliacoes WHERE usuario=?", "DELETE FROM favoritos WHERE usuario=?",
                    "DELETE FROM alertas WHERE usuario=?", "DELETE FROM push WHERE usuario=?", "DELETE FROM pontos WHERE usuario=?",
                    "DELETE FROM fotos WHERE usuario=?", "UPDATE precos SET autor=NULL WHERE autor=?",
                    "DELETE FROM sessoes WHERE tipo='u' AND ref=?", "DELETE FROM usuarios WHERE id=?"):
            banco._con.execute(sql, (uid,))
    banco.auditar(f"u:{uid}", "apagou_conta")
    resp = _json({"ok": True, "mensagem": "Conta apagada. Os preços que você informou continuam no site, sem ligação com você."})
    resp.del_cookie(CK["u"], path="/", secure=True, httponly=True, samesite="Strict")
    return resp


@api("u")
def eu_aparelhos(req, s, _):
    rs = banco.q("SELECT hash, aparelho, criado, ultimo FROM sessoes WHERE tipo='u' AND ref=? AND expira>? ORDER BY ultimo DESC",
                 s["ref"], time.time())
    return {"itens": [{"id": r["hash"][:16], "aparelho": r["aparelho"], "criado": r["criado"], "ultimo": r["ultimo"],
                       "atual": r["hash"] == s["hash"]} for r in rs]}


@api("u", escrita=True, lim=(20, 3600))
def eu_aparelhos_sair(req, s, c):
    if c.get("outros"):
        n = banco.ex("DELETE FROM sessoes WHERE tipo='u' AND ref=? AND hash!=?", s["ref"], s["hash"])
        banco.auditar(f"u:{s['ref']}", "encerrou_outros")
        return {"ok": True, "mensagem": f"{n} outro(s) aparelho(s) desconectado(s)."}
    alvo = str(c.get("id") or "")
    if not re.fullmatch(r"[0-9a-f]{16}", alvo):
        raise ValueError("Aparelho inválido.")
    r = banco.q1("SELECT hash FROM sessoes WHERE tipo='u' AND ref=? AND substr(hash,1,16)=?", s["ref"], alvo)
    if not r:
        raise ValueError("Aparelho não encontrado.")
    if r["hash"] == s["hash"]:
        raise ValueError("Para sair deste aparelho, use o botão Sair.")
    banco.ex("DELETE FROM sessoes WHERE hash=?", r["hash"])
    return {"ok": True, "mensagem": "Aparelho desconectado."}


@api("u", escrita=True)
def eu_cidade(req, s, c):
    cid = precos.cidade_info(c.get("cidade"))["ibge"]
    banco.ex("UPDATE usuarios SET cidade=? WHERE id=?", cid, s["ref"])
    return {"ok": True}


# ------------------------------------------------------------------ pesquisa
@api(lim=(60, 60))
def cidades(req, s, _):
    _pesquisa_sessao(req)
    return {"itens": precos.buscar_cidades(req.query.get("q", ""))}


@api(lim=(60, 60))
def perto(req, s, _):
    _pesquisa_sessao(req)
    return precos.cidade_perto(req.query.get("lat"), req.query.get("lng"))


@api(lim=(90, 60))
def cidade(req, s, _):
    _pesquisa_sessao(req)
    ibge = int(req.match_info["ibge"])
    geo.pedir_cidade(ibge)
    if req.query.get("produto") == "todos":
        return precos.listar_tudo(ibge)
    # contar=0: a lista só serve para escolher o posto (tela Informar) e não conta como "vista" para os anunciantes
    return precos.listar_cidade(ibge, req.query.get("produto", "gasolina"), contar_aparicao=req.query.get("contar") != "0")


@api(lim=(120, 60))
def posto_ver(req, s, _):
    s = _pesquisa_sessao(req)
    return precos.posto(int(req.match_info["id"]), _uid(s))


@api(escrita=True, lim=(120, 60))
def clique(req, s, c):
    if c.get("tipo") in ("maps", "waze") and str(c.get("posto", "")).isdigit():
        banco.contar(c["tipo"], int(c["posto"]))
    return {"ok": True}


async def redirecionar(req):
    if not limite(f"r:{_ip(req)}", 60, 60):
        return _erro("Muitas requisições.", 429)
    try:
        link = anuncios.clique(int(req.match_info["id"]))
    except ValueError:
        link = None
    raise web.HTTPFound(link or "/")


@api(lim=(30, 60))
async def lugares(req, s, _):
    _pesquisa_sessao(req)
    return {"itens": await geo.lugares(_http, req.query.get("q", ""))}


@api(escrita=True, lim=(20, 600))
async def rota(req, s, c):
    _pesquisa_sessao(req)
    return await geo.rota(_http, c)


# ------------------------------------------------------------------ informar
@api("u", escrita=True, lim=(60, 3600))
def informar(req, s, c):
    import fotos_usadas
    origem = c.get("origem") if c.get("origem") in ("digitado", "foto") else "digitado"
    if origem == "foto" and not fotos_usadas.foto_valida(c.get("foto_id"), s["ref"]):
        raise ValueError("Leia a foto da placa de novo antes de publicar.")
    r = precos.informar(s["ref"], c.get("posto"), c.get("produto"), c.get("preco"), origem)
    if origem == "foto" and r.get("ok"):
        fotos_usadas.confirmar(s["ref"], c.get("foto_id"))
    return r


@api("u", escrita=True, max_kb=2100, lim=(20, 3600))
async def ler_nota(req, s, c):
    chave, nota = await leitura.ler_nota(_http, c.get("img"), c.get("url"))
    return precos.de_nota(s["ref"], nota, chave)


@api("u", escrita=True, max_kb=2100, lim=(15, 3600))
async def ler_placa(req, s, c):
    import base64

    import fotos_usadas
    original = str(c.get("original") or "").lower()
    if original and not re.fullmatch(r"[0-9a-f]{64}", original):
        original = ""
    m = re.fullmatch(r"data:image/(?:jpeg|png|webp);base64,([A-Za-z0-9+/=]{100,})", str(c.get("img") or ""))
    if not m:
        raise ValueError("Envie uma foto (JPG, PNG ou WEBP).")
    try:
        dh = fotos_usadas.dhash(base64.b64decode(m.group(1)))
    except Exception:  # noqa: BLE001
        raise ValueError("Não consegui abrir essa imagem.") from None
    if fotos_usadas.ja_usada(original, dh):
        raise ValueError("Essa foto já foi usada para informar preços. Tire ou escolha uma foto nova da placa.")
    r = await leitura.ler_placa(_http, c.get("img"))
    return {**r, "foto_id": fotos_usadas.registrar_pendente(s["ref"], original, dh)}


@api("u", escrita=True, lim=(120, 3600))
def votar(req, s, c):
    return {"ok": True, **precos.votar(s["ref"], c.get("preco"), c.get("voto"))}


@api("u", escrita=True, lim=(30, 3600))
def avaliar(req, s, c):
    return precos.avaliar(s["ref"], c.get("posto"), c)


@api("u", escrita=True, lim=(60, 3600))
def favoritar(req, s, c):
    return precos.favoritar(s["ref"], c.get("posto"), bool(c.get("ligar")))


@api("u")
def meus(req, s, _):
    return {"ranking": ranking.meu_resumo(s["ref"]),"favoritos": precos.favoritos(s["ref"], req.query.get("produto", "gasolina")), "alertas": precos.alertas(s["ref"]),
            "rep": banco.q1("SELECT rep FROM usuarios WHERE id=?", s["ref"])["rep"],
            "informados": banco.q1("SELECT COUNT(*) n FROM precos WHERE autor=?", s["ref"])["n"]}


@api(lim=(60, 60))
def ranking_ver(req, s, _):
    s = _pesquisa_sessao(req)
    q = req.query
    return ranking.classificacao(q.get("periodo", "mes"), q.get("escopo", "brasil"), q.get("ref"), _uid(s))


@api("u", escrita=True, max_kb=3000, lim=(15, 3600))
def eu_foto(req, s, c):
    if c.get("apagar"):
        ranking.apagar_foto(s["ref"])
        return {"ok": True, "mensagem": "Foto removida.", "foto": ""}
    import base64
    m = re.fullmatch(r"data:image/(?:jpeg|png|webp);base64,([A-Za-z0-9+/=]{100,})", str(c.get("img") or ""))
    if not m:
        raise ValueError("Envie uma foto (JPG, PNG ou WEBP).")
    ranking.guardar_foto(s["ref"], base64.b64decode(m.group(1)), "envio")
    return {"ok": True, "mensagem": "Foto atualizada.", "foto": ranking.foto_url(s["ref"], publico=False)}


async def foto_publica(req):
    tok = req.match_info["tok"]
    if not re.fullmatch(r"[0-9a-f]{20}", tok) or not limite(f"f:{_ip(req)}", 300, 60):
        raise web.HTTPNotFound()
    img = ranking.foto_por_tok(tok)
    if not img:
        raise web.HTTPNotFound()
    return web.Response(body=img, content_type="image/webp", headers={"Cache-Control": "public, max-age=604800"})


@api("u", escrita=True, lim=(10, 3600))
def eu_apelido(req, s, c):
    return ranking.definir_apelido(s["ref"], c.get("apelido"), bool(c.get("oculto")))


@api("u", escrita=True, lim=(30, 3600))
def alerta(req, s, c):
    if c.get("apagar"):
        return precos.alerta_apagar(s["ref"], c["apagar"])
    return precos.alerta_salvar(s["ref"], c)


@api("u", escrita=True, max_kb=4, lim=(10, 3600))
def push_assinar(req, s, c):
    return push.assinar(s["ref"], c)


# ------------------------------------------------------------------ portal do posto
@api(escrita=True, lim=(5, 3600))
async def portal_cadastro(req, s, c):
    if not await contas.turnstile_ok(_http, c.get("turnstile"), _ip(req)):
        raise ValueError("Confirme que você não é um robô.")
    return await portal.cadastro(_http, c)


@api(escrita=True, lim=(10, 900))
async def portal_entrar(req, s, c):
    if not limite(f"pe_ip:{_ip(req)}", 30, 900):
        raise ValueError("Muitas tentativas deste lugar. Espere.")
    if not await contas.turnstile_ok(_http, c.get("turnstile"), _ip(req)):
        raise ValueError("Confirme que você não é um robô.")
    r = await portal.entrar(c)
    if r.get("precisa_codigo"):
        return r
    tok = contas.criar_sessao("p", r["conta"], req.headers.get("User-Agent", ""), r["mfa"])
    return _cookie(_json({"ok": True, "precisa_ativar": not r["mfa"]}), "p", tok)


@api("p")
def portal_painel(req, s, _):
    if not s["mfa"]:
        return {"precisa_ativar": True}
    return portal.painel(s["ref"])


@api("p", escrita=True, lim=(10, 3600))
def portal_totp_iniciar(req, s, _):
    if s["mfa"]:
        raise ValueError("Já ativada.")
    return portal.totp_iniciar(s["ref"])


@api("p", escrita=True, lim=(10, 900))
def portal_totp_ativar(req, s, c):
    r = portal.totp_ativar(s["ref"], c.get("codigo"))
    contas.marcar_mfa(req.cookies.get(CK["p"]))
    return r


@api("p", escrita=True, mfa=True, lim=(60, 3600))
def portal_precos(req, s, c):
    pid = banco.q1("SELECT posto FROM contas_posto WHERE id=? AND status='aprovado'", s["ref"])
    if not pid:
        raise ValueError("Cadastro não aprovado.")
    banco.auditar(f"posto:{s['ref']}", "precos")
    return precos.posto_informa(pid["posto"], c.get("itens"))


@api("p", escrita=True, mfa=True, lim=(30, 3600))
def portal_dados(req, s, c):
    return portal.salvar_dados(s["ref"], c)


@api("p", escrita=True, mfa=True, lim=(5, 3600))
async def portal_senha(req, s, c):
    return await portal.trocar_senha(_http, s["ref"], c)


@api("p", escrita=True, mfa=True, lim=(3, 86400))
async def portal_destaque(req, s, c):
    return await portal.pedir_destaque(_http, s["ref"], c.get("mensagem"))


# ------------------------------------------------------------------ administrador
def _admin_ok(req):
    s = _sessao(req, "u")
    u = banco.q1("SELECT email_h FROM usuarios WHERE id=?", s["ref"]) if s else None
    return u and contas.eh_admin(u["email_h"])


@api("u")
def admin_estado(req, s, _):
    """Já dentro, ou entra direto se este aparelho foi lembrado (código conferido aqui nos últimos 30 dias,
    pela mesma conta). O aparelho lembrado só vale junto com o login normal da conta de admin."""
    if not _admin_ok(req):
        raise ValueError("Sem acesso.")
    est = {"configurado": bool(banco.ajuste("admin_totp")), "dentro": bool(_sessao(req, "a")), "lembrado": False}
    ap = _sessao(req, "ad")
    if ap and ap["ref"] == s["ref"]:
        est["lembrado"] = True
        if not est["dentro"]:
            tok = contas.criar_sessao("a", s["ref"], req.headers.get("User-Agent", ""), 1)
            banco.auditar(f"u:{s['ref']}", "admin_entrou_aparelho_lembrado")
            return _cookie(_json({**est, "dentro": True}), "a", tok)
    return est


@api("u", escrita=True)
def admin_esquecer(req, s, _):
    """Esquece este aparelho: o próximo acesso ao painel volta a pedir o código."""
    resp = _json({"ok": True})
    for tipo in ("ad", "a"):
        if req.cookies.get(CK[tipo]):
            contas.encerrar(req.cookies.get(CK[tipo]))
            resp.del_cookie(CK[tipo], path="/", secure=True, httponly=True, samesite="Strict")
    return resp


@api("u", escrita=True, lim=(5, 900))
def admin_entrar(req, s, c):
    if not _admin_ok(req):
        raise ValueError("Sem acesso.")
    seg = banco.ajuste("admin_totp")
    if not seg:  # primeira vez: gera o segredo e mostra o QR
        pend = banco.ajuste("admin_totp_pend")
        if not c.get("codigo") or not pend:
            novo = contas.novo_totp()
            banco.ajuste_set("admin_totp_pend", contas.cifrar(novo))
            return {"qr": contas.qr_svg(contas.uri_totp(novo, "admin")), "segredo": novo}
        passo = contas.totp_conferir(contas.decifrar(pend), c["codigo"])
        if not passo:
            raise ValueError("Código errado.")
        banco.ajuste_set("admin_totp", pend)
        banco.ajuste_set("admin_totp_ult", str(passo))
        banco.ex("DELETE FROM ajustes WHERE chave='admin_totp_pend'")
    else:
        passo = contas.totp_conferir(contas.decifrar(seg), c.get("codigo"), int(banco.ajuste("admin_totp_ult", "0")))
        if not passo:
            banco.auditar(f"u:{s['ref']}", "admin_codigo_errado")
            raise ValueError("Código errado.")
        banco.ajuste_set("admin_totp_ult", str(passo))
    tok = contas.criar_sessao("a", s["ref"], req.headers.get("User-Agent", ""), 1)
    banco.auditar(f"u:{s['ref']}", "admin_entrou")
    resp = _cookie(_json({"ok": True}), "a", tok)
    if c.get("lembrar"):  # pula o código neste aparelho por 30 dias
        _cookie(resp, "ad", contas.criar_sessao("ad", s["ref"], req.headers.get("User-Agent", ""), 1))
    return resp


def _quem(s):
    return f"admin:{s['ref']}"


@api(escrita=True, max_kb=8, lim=(5, 3600))
async def anuncie(req, s, c):
    """Pedido de anúncio: fica guardado (aparece no painel do administrador) e vai por e-mail para o CONTATO.
    O e-mail e o telefone de quem administra o site não aparecem na tela."""
    if not await contas.turnstile_ok(_http, c.get("turnstile"), _ip(req)):
        raise ValueError("Confirme que você não é um robô.")
    nome, empresa = texto(c.get("nome"), 60), texto(c.get("empresa"), 80)
    cidade, contato = texto(c.get("cidade"), 60), texto(c.get("contato"), 80)
    tipo = c.get("tipo") if c.get("tipo") in ("posto", "empresa", "outro") else "outro"
    msg = texto(c.get("mensagem"), 600)
    if len(nome) < 2 or len(contato) < 6:
        raise ValueError("Diga seu nome e um WhatsApp ou e-mail para a resposta.")
    so_num = re.sub(r"\D", "", contato)
    if not (re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contato) or 10 <= len(so_num) <= 13):
        raise ValueError("Contato inválido: use um e-mail ou um WhatsApp com DDD.")
    banco.ex("INSERT INTO anuncie (criado, nome, empresa, cidade, contato, tipo, mensagem) VALUES (?,?,?,?,?,?,?)",
             time.time(), nome, empresa, cidade, contato, tipo, msg)
    if config.CONTATO:
        try:
            await contas.enviar_email(_http, config.CONTATO, f"Anuncie no {config.SITE_NOME}: {empresa or nome}",
                                      f"Novo pedido de anúncio\n\nNome: {nome}\nEmpresa/posto: {empresa}\nTipo: {tipo}\nCidade: {cidade}\n"
                                      f"Contato: {contato}\n\nMensagem:\n{msg}\n\n(Também está no painel do administrador.)")
        except Exception as e:  # noqa: BLE001
            log.warning("anuncie e-mail: %s", type(e).__name__)
    return {"ok": True, "mensagem": "Recebemos! Vamos responder pelo contato que você deixou."}


@api("a")
def admin_acessos(req, s, _):
    return acessos(30)


@api("a")
def admin_anuncie(req, s, _):
    return {"itens": banco.q("SELECT * FROM anuncie ORDER BY criado DESC LIMIT 200")}


@api("a", escrita=True)
def admin_anuncie_status(req, s, c):
    st = c.get("status") if c.get("status") in ("novo", "respondido", "fechado") else "novo"
    banco.ex("UPDATE anuncie SET status=? WHERE id=?", st, int(c.get("id") or 0))
    return {"ok": True}


@api("a")
def admin_resumo(req, s, _):
    return {**portal.admin_resumo(), "contas": portal.admin_contas(req.query.get("status", "pendente"))}


@api("a", escrita=True)
async def admin_conta(req, s, c):
    return await portal.admin_decidir(_http, _quem(s), c.get("id"), c.get("acao") == "aprovar", c.get("motivo", ""))


@api("a")
def admin_precos(req, s, _):
    return {"itens": portal.admin_precos()}


@api("a", escrita=True)
def admin_preco(req, s, c):
    if c.get("bloquear_autor"):
        return portal.admin_bloquear(_quem(s), c["bloquear_autor"], True)
    return portal.admin_preco(_quem(s), c.get("id"), c.get("acao"))


@api()
def anuncios_tela(req, s, _):
    """Anúncios de marca para as outras telas (posto, ranking, viagem): os da cidade escolhida, senão os do Brasil."""
    try:
        c = precos.cidade_info(int(req.query.get("cidade") or 0)) if req.query.get("cidade") else None
    except (ValueError, TypeError):
        c = None
    tela = req.query.get("tela") if req.query.get("tela") in anuncios.TELAS else "posto"
    return {"itens": anuncios.para_tela(c, tela)}


@api("a")
def admin_anuncios(req, s, _):
    return {"itens": anuncios.listar()}


@api("a", escrita=True, max_kb=3600)
def admin_anuncio(req, s, c):
    banco.auditar(_quem(s), "anuncio", c.get("id") or "novo")
    if c.get("apagar"):
        return anuncios.apagar(c["apagar"])
    return anuncios.salvar(c)


@api("a")
def admin_auditoria(req, s, _):
    return {"itens": portal.admin_auditoria()}


@api("a")
def admin_postos(req, s, _):
    q = texto(req.query.get("q"), 40)
    if len(q) < 3:
        return {"itens": []}
    from util import so_digitos
    d = so_digitos(q)
    rs = banco.q("SELECT p.id, p.cnpj, COALESCE(p.fantasia, p.razao) nome, c.nome cidade, c.uf FROM postos p JOIN cidades c ON c.ibge=p.cidade "
                 "WHERE p.razao LIKE ? OR p.fantasia LIKE ? " + ("OR p.cnpj LIKE ? " if d else "") + "LIMIT 20",
                 f"%{q}%", f"%{q}%", *([d + "%"] if d else []))
    return {"itens": rs}


# ------------------------------------------------------------------ integração Fin.AI
async def interno(req):
    import hmac
    chave = req.headers.get("X-Chave", "")
    if not config.INTERNO_CHAVE or not hmac.compare_digest(chave, config.INTERNO_CHAVE):
        return _erro("Sem acesso.", 401)
    if not limite("interno", 600, 60):
        return _erro("Muitas requisições.", 429)
    try:
        ibge = anp.cidade_por_nome(req.query.get("uf", ""), req.query.get("cidade", ""))
        if not ibge:
            return _json({"postos": []})
        d = precos.listar_cidade(ibge, req.query.get("produto", "gasolina"), contar_aparicao=False)
    except ValueError as e:
        return _erro(str(e))
    # todos os postos da cidade (o Fin.AI mostra no mapa mesmo sem preço); preço só se tiver até 14 dias
    def _p(x):
        v = {k: x[k] for k in ("id", "nome", "bandeira", "endereco", "bairro", "lat", "lng", "preco", "dia", "fonte", "selo")}
        if x["preco"] is None or x["dias"] > 14:
            v.update(preco=None, dia=None, fonte=None, selo="")
        return v
    return _json({"cidade": d["cidade"], "ultima": d["ultima"], "referencia": d.get("referencia"), "postos": [_p(x) for x in d["postos"]]})


# ------------------------------------------------------------------ arquivos
_cache_arq = {}


def _arquivo(nome):
    cam = os.path.join(PASTA, nome)
    m = os.path.getmtime(cam)
    if nome not in _cache_arq or _cache_arq[nome][0] != m:
        with open(cam, "rb") as f:
            dados = f.read()
        _cache_arq[nome] = (m, dados, hashlib.sha256(dados).hexdigest()[:16])
    return _cache_arq[nome]


_visitantes = {"dia": "", "vistos": set()}
_ROBOS = re.compile(r"bot|crawl|spider|slurp|preview|facebookexternalhit|whatsapp|telegram|curl|wget|python|headless|monitor", re.I)


def contar_acesso(req):
    """Contador de acessos (cada abertura do site) e de visitantes únicos por dia. Não guarda IP: só um resumo
    (hash com sal do dia) em memória, para não contar a mesma pessoa duas vezes no mesmo dia. Robôs e prévias de link ficam fora."""
    ua = req.headers.get("User-Agent", "")
    if not ua or _ROBOS.search(ua) or req.headers.get("Purpose") == "prefetch" or req.headers.get("Sec-Purpose", "").startswith("prefetch"):
        return
    dia = hoje().isoformat()
    if _visitantes["dia"] != dia:
        _visitantes["dia"], _visitantes["vistos"] = dia, set()
    banco.contar("acesso", 0, dia)
    h = hashlib.sha256(f"{dia}|{config.SEGREDO}|{_ip(req)}|{ua}".encode()).hexdigest()[:16]
    if h not in _visitantes["vistos"] and len(_visitantes["vistos"]) < 500_000:
        _visitantes["vistos"].add(h)
        banco.contar("visitante", 0, dia)


def acessos(dias=30):
    desde = (hoje() - timedelta(days=dias - 1)).isoformat()
    por = {}
    for r in banco.q("SELECT dia, tipo, n FROM estat WHERE tipo IN ('acesso','visitante') AND ref=0 AND dia>=?", desde):
        por.setdefault(r["dia"], {"acessos": 0, "visitantes": 0})["acessos" if r["tipo"] == "acesso" else "visitantes"] = r["n"]
    linhas = [{"dia": (hoje() - timedelta(days=i)).isoformat(), **por.get((hoje() - timedelta(days=i)).isoformat(), {"acessos": 0, "visitantes": 0})}
              for i in range(dias)]
    soma = lambda k, n: sum(x[k] for x in linhas[:n])  # noqa: E731
    total = banco.q1("SELECT COALESCE(SUM(n),0) n FROM estat WHERE tipo='acesso' AND ref=0")["n"]
    return {"hoje": linhas[0], "d7": {"acessos": soma("acessos", 7), "visitantes": soma("visitantes", 7)},
            "d30": {"acessos": soma("acessos", 30), "visitantes": soma("visitantes", 30)}, "total": total, "dias": linhas}


async def estatico(req):
    nome, tipo = ESTATICOS.get(req.path, ESTATICOS["/"] if not req.path.startswith(("/api", "/img")) else (None, None))
    if not nome:
        raise web.HTTPNotFound()
    # conta só a abertura do site (endereço "/"), não as rotas inventadas por robôs que caem no index
    if nome == "index.html" and req.method == "GET" and req.path == "/" and req.headers.get("Sec-Fetch-Dest", "document") == "document":
        try:
            contar_acesso(req)
        except Exception as e:  # noqa: BLE001
            log.info("contador: %s", type(e).__name__)
    try:
        _, dados, etag = _arquivo(nome)
    except OSError:
        raise web.HTTPNotFound() from None
    if nome in ("index.html", "manifest.webmanifest") and config.SITE_NOME != "Qual Posto?":
        dados = dados.replace("Qual Posto?".encode(), json.dumps(config.SITE_NOME)[1:-1].encode()) if nome == "manifest.webmanifest" else \
            dados.replace("Qual Posto?".encode(), __import__("html").escape(config.SITE_NOME).encode())
        etag = hashlib.sha256(dados).hexdigest()[:16]
    if req.headers.get("If-None-Match") == etag:
        return web.Response(status=304)
    # código e estilo sempre conferidos (ETag → 304 se não mudou): versão nova aparece na hora, sem esperar 1 h
    cache = "no-cache" if nome.endswith((".html", ".js", ".css", ".webmanifest")) else "public, max-age=3600"
    return web.Response(body=dados, content_type=tipo.split(";")[0], charset="utf-8" if "charset" in tipo else None,
                        headers={"ETag": etag, "Cache-Control": cache})


async def img_anuncio(req):
    nome = req.match_info["nome"]
    if not re.fullmatch(r"[0-9a-f]{24}\.webp", nome):
        raise web.HTTPNotFound()
    cam = os.path.join(anuncios.pasta(), nome)
    if not os.path.exists(cam):
        raise web.HTTPNotFound()
    with open(cam, "rb") as f:
        return web.Response(body=f.read(), content_type="image/webp", headers={"Cache-Control": "public, max-age=86400"})


async def convite_abrir(req):
    """Link do convite enviado ao posto: conta como aberto e leva ao cadastro do portal com o CNPJ preenchido."""
    tok = req.match_info["tok"]
    cv = convites.abrir(tok) if re.fullmatch(r"[A-Za-z0-9_-]{8,20}", tok) else None
    raise web.HTTPFound(f"/#/portal/cadastro/{tok}" if cv else "/#/portal")


async def convite_cnpj(req):
    """Link do convite pelo CNPJ (/p/<cnpj>), usado no e-mail automático do Apps Script: cria o convite se faltar,
    marca como aberto e leva ao cadastro do portal com o CNPJ preenchido."""
    cnpj = so_digitos(req.match_info["cnpj"])
    p = banco.q1("SELECT id FROM postos WHERE cnpj=? AND ativo=1", cnpj) if len(cnpj) == 14 else None
    if not p:
        raise web.HTTPFound("/#/portal")
    cv = banco.q1("SELECT token FROM convites WHERE posto=?", p["id"])
    if not cv:
        tok = secrets.token_urlsafe(9)
        banco.ex("INSERT INTO convites (posto, email, telefone, contador, status, canal, token, criado) VALUES (?,?,?,?,?,?,?,?)",
                 p["id"], "", "", 0, "convidado", "email-auto", tok, time.time())
        cv = {"token": tok}
    convites.abrir(cv["token"])
    raise web.HTTPFound(f"/#/portal/cadastro/{cv['token']}")


async def convite_sair(req):
    tok = req.match_info["tok"]
    if re.fullmatch(r"[A-Za-z0-9_-]{8,20}", tok):
        convites.sair(tok)
    html = (f'<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{config.SITE_NOME}</title><link rel="stylesheet" href="/app.css"></head><body class="texto-legal"><main class="legal">'
            f'<h1>Pronto</h1><p>Este posto não vai mais receber convites do {config.SITE_NOME}.</p><p><a href="/">Ir para o site</a></p></main></body></html>')
    return web.Response(text=html, content_type="text/html", charset="utf-8")


@api()
def convite_dados(req, s, _):
    tok = req.query.get("t", "")
    cv = banco.q1("SELECT p.cnpj, COALESCE(p.fantasia, p.razao) nome FROM convites cv JOIN postos p ON p.id=cv.posto WHERE token=?", tok) \
        if re.fullmatch(r"[A-Za-z0-9_-]{8,20}", tok) else None
    if not cv:
        raise ValueError("Convite não encontrado.")
    return {"cnpj": cv["cnpj"], "nome": cv["nome"]}


@api("a")
def admin_convites(req, s, _):
    q = req.query
    return convites.listar(q.get("uf", ""), q.get("cidade", ""), q.get("status", ""), q.get("sem_contador") == "1", q.get("q", ""))


@api("a", escrita=True, max_kb=1500)
def admin_convites_importar(req, s, c):
    banco.auditar(_quem(s), "convites_importar")
    return convites.importar(str(c.get("csv") or ""))


@api("a", escrita=True)
def admin_convites_marcar(req, s, c):
    return convites.marcar(c.get("posto"), c.get("status"), str(c.get("canal") or ""))


@api("a")
def admin_convite_carta(req, s, _):
    cv = banco.q1("SELECT cv.token, COALESCE(p.fantasia, p.razao) nome, p.endereco, ci.nome cidade, ci.uf FROM convites cv "
                  "JOIN postos p ON p.id=cv.posto JOIN cidades ci ON ci.ibge=p.cidade WHERE cv.posto=?", int(req.query.get("posto") or 0))
    if not cv:
        raise ValueError("Posto sem convite.")
    link = f"{config.SITE_URL}/c/{cv['token']}"
    return {**cv, "link": link, "qr": contas.qr_svg(link)}


async def pagina_texto(req):
    return web.Response(text=termos.pagina(req.match_info["nome"]), content_type="text/html", charset="utf-8",
                        headers={"Cache-Control": "public, max-age=600"})


# ------------------------------------------------------------------ tarefas em segundo plano
async def _tarefa(nome, coro):
    try:
        await coro
    except Exception as e:  # noqa: BLE001
        log.warning("tarefa %s: %s %s", nome, type(e).__name__, str(e)[:120])


def _idade(chave):
    return time.time() - float(banco.ajuste(chave, "0") or 0)


async def tarefas():
    await asyncio.sleep(5)
    while True:
        if _idade("municipios_em") > 90 * 86400 or not banco.q1("SELECT 1 FROM cidades LIMIT 1"):
            await _tarefa("municipios", anp.atualizar_municipios(_http))
        if _idade("cadastro_em") > 7 * 86400 and banco.q1("SELECT 1 FROM cidades LIMIT 1"):
            await _tarefa("cadastro", anp.atualizar_cadastro(_http))
        if _idade("levantamento_em") > 24 * 3600 and banco.q1("SELECT 1 FROM postos LIMIT 1"):
            await _tarefa("levantamento", anp.atualizar_levantamento(_http))
        await _tarefa("geo", geo.trabalhar_geo(_http))
        await _tarefa("alertas", asyncio.to_thread(push.verificar_alertas))
        if _idade("limpeza_em") > 86400:
            agora = time.time()
            banco.ex("DELETE FROM sessoes WHERE expira<?", agora)
            banco.ex("DELETE FROM codigos WHERE expira<?", agora)
            banco.ex("DELETE FROM estat WHERE dia<?", (hoje().replace(year=hoje().year - 2)).isoformat())
            banco.ex("DELETE FROM auditoria WHERE quando<?", agora - 400 * 86400)
            banco.ex("DELETE FROM cache WHERE chave LIKE 'nota:%' AND ts<?", agora - 120 * 86400)
            banco.ajuste_set("limpeza_em", str(agora))
        ev = geo.acordador()  # alguém abriu uma cidade com posto sem local: roda logo, sem esperar 2 min
        try:
            await asyncio.wait_for(ev.wait(), 30 if geo._fila_geo else 120)
        except asyncio.TimeoutError:
            pass
        ev.clear()


# ------------------------------------------------------------------ app
def criar_app(http=None, com_tarefas=True):
    global _http
    _http = http
    app = web.Application(middlewares=[cabecalhos], client_max_size=4 * 1024 * 1024)
    r = app.router
    for rota_, f in [("/api/publico", publico), ("/api/eu/dados", eu_dados), ("/api/cidades", cidades), ("/api/perto", perto),
                     ("/api/cidade/{ibge:\\d+}", cidade), ("/api/posto/{id:\\d+}", posto_ver), ("/api/lugares", lugares),
                     ("/api/meus", meus), ("/api/eu/aparelhos", eu_aparelhos), ("/api/ranking", ranking_ver), ("/api/portal", portal_painel), ("/api/admin/estado", admin_estado),
                     ("/api/admin/resumo", admin_resumo), ("/api/admin/precos", admin_precos), ("/api/admin/anuncios", admin_anuncios),
                     ("/api/admin/auditoria", admin_auditoria), ("/api/admin/postos", admin_postos), ("/api/interno/cidade", interno),
                     ("/api/admin/acessos", admin_acessos), ("/api/convite", convite_dados), ("/api/admin/convites", admin_convites),
                     ("/api/admin/convites/carta", admin_convite_carta), ("/api/anuncios", anuncios_tela), ("/api/admin/anuncie", admin_anuncie)]:
        r.add_get(rota_, f)
    for rota_, f in [("/api/entrar/codigo", pedir_codigo), ("/api/entrar", entrar), ("/api/sair", sair), ("/api/eu/apagar", eu_apagar),
                     ("/api/eu/cidade", eu_cidade), ("/api/eu/foto", eu_foto), ("/api/eu/aparelhos/sair", eu_aparelhos_sair), ("/api/eu/apelido", eu_apelido), ("/api/clique", clique), ("/api/rota", rota), ("/api/informar", informar),
                     ("/api/nota", ler_nota), ("/api/placa", ler_placa), ("/api/votar", votar), ("/api/avaliar", avaliar),
                     ("/api/favorito", favoritar), ("/api/alerta", alerta), ("/api/push", push_assinar),
                     ("/api/portal/cadastro", portal_cadastro), ("/api/portal/entrar", portal_entrar),
                     ("/api/portal/totp/iniciar", portal_totp_iniciar), ("/api/portal/totp/ativar", portal_totp_ativar),
                     ("/api/portal/precos", portal_precos), ("/api/portal/dados", portal_dados), ("/api/portal/senha", portal_senha),
                     ("/api/portal/destaque", portal_destaque), ("/api/admin/entrar", admin_entrar), ("/api/admin/conta", admin_conta),
                     ("/api/admin/preco", admin_preco), ("/api/admin/anuncio", admin_anuncio),
                     ("/api/anuncie", anuncie), ("/api/admin/anuncie/status", admin_anuncie_status),
                     ("/api/admin/esquecer", admin_esquecer),
                     ("/api/admin/convites/importar", admin_convites_importar), ("/api/admin/convites/marcar", admin_convites_marcar)]:
        r.add_post(rota_, f)
    r.add_get("/r/{id:\\d+}", redirecionar)
    r.add_get("/img/a/{nome}", img_anuncio)
    r.add_get("/f/{tok}.webp", foto_publica)
    r.add_get("/{nome:termos|privacidade|cookies}", pagina_texto)
    r.add_get("/c/{tok}/sair", convite_sair)
    r.add_get("/c/{tok}", convite_abrir)
    r.add_get("/p/{cnpj}", convite_cnpj)
    r.add_get("/{tail:.*}", estatico)

    async def ligar(app_):
        if com_tarefas:
            app_["tarefas"] = asyncio.create_task(tarefas())

    async def desligar(app_):
        if app_.get("tarefas"):
            app_["tarefas"].cancel()
    app.on_startup.append(ligar)
    app.on_cleanup.append(desligar)
    return app


def main():
    import httpx
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # o httpx registra a URL inteira (com chaves de API na query)
    if len(config.SEGREDO) < 32:
        raise SystemExit("Defina SEGREDO no .env (64 caracteres aleatórios).")
    banco.abrir()
    http = httpx.AsyncClient(headers={"User-Agent": f"{config.SITE_NOME} (+{config.SITE_URL})"})
    web.run_app(criar_app(http), host="127.0.0.1", port=config.PORTA, access_log=None, print=None)


if __name__ == "__main__":
    main()
