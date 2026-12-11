"""Entrada das pessoas (código no e-mail), contas dos postos (e-mail + senha + verificação em duas etapas) e sessões.

- Sessão: token aleatório só no cookie HttpOnly; no banco fica só o SHA-256 dele.
- Código do e-mail: 6 dígitos, vale 10 min, 5 tentativas; no banco fica só o HMAC. Limite por e-mail e por IP.
- E-mail da pessoa: no banco fica só o HMAC (nem quem tiver o banco descobre os e-mails).
- Senha do posto: scrypt com sal + "pimenta" (SEGREDO); bloqueio após 5 erros; recusa senha vazada (HIBP, k-anonimato).
- Duas etapas (TOTP, app autenticador): segredo guardado cifrado (AES-GCM); um código não serve duas vezes."""
import base64
import hashlib
import hmac
import os
import re
import secrets
import struct
import time

import banco
import config
import externo
from util import email_h

SESSAO_DIAS = {"u": 90, "p": 30, "a": 1, "ad": 30}  # ad = aparelho confiável do admin (pula o código por 30 dias)
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}
TERMOS_VERSAO = "2026-12"
FRACAS = {"12345678", "123456789", "1234567890", "senha123", "senha1234", "password", "qwerty123", "abcd1234", "11111111",
          "postos123", "posto123", "combustivel"}
DESCARTAVEIS = set("""10minutemail.com guerrillamail.com mailinator.com yopmail.com tempmail.com temp-mail.org trashmail.com
getnada.com sharklasers.com dispostable.com maildrop.cc throwawaymail.com fakeinbox.com emailtemporario.com.br mail.tm
tempmail.dev tempmail.plus mohmal.com moakt.com""".split())


def _h(token):
    return hashlib.sha256(token.encode()).hexdigest()


def aparelho(ua):
    ua = ua or ""
    nav = "Edge" if "Edg/" in ua else "Chrome" if "Chrome" in ua else "Firefox" if "Firefox" in ua else "Safari" if "Safari" in ua else "Navegador"
    so = ("Windows" if "Windows" in ua else "Android" if "Android" in ua else "iPhone" if "iPhone" in ua else "Mac" if "Mac OS" in ua
          else "Linux" if "Linux" in ua else "")
    return f"{nav} no {so}" if so else nav


# ------------------------------------------------------------------ sessões
def criar_sessao(tipo, ref, ua="", mfa=0, agora=None):
    agora = agora or time.time()
    tok = secrets.token_hex(32)
    banco.ex("INSERT INTO sessoes VALUES (?,?,?,?,?,?,?,?)", _h(tok), tipo, int(ref), agora, agora,
             agora + SESSAO_DIAS[tipo] * 86400, aparelho(ua)[:40], mfa)
    return tok


def ler_sessao(tok, agora=None):
    if not tok or not re.fullmatch(r"[0-9a-f]{64}", tok):
        return None
    agora = agora or time.time()
    s = banco.q1("SELECT * FROM sessoes WHERE hash=?", _h(tok))
    if not s or s["expira"] < agora:
        return None
    if s["tipo"] == "a" and agora - s["ultimo"] > 30 * 60:  # admin: sai sozinho após 30 min parado
        banco.ex("DELETE FROM sessoes WHERE hash=?", s["hash"])
        return None
    if agora - s["ultimo"] > 60:
        nova = agora + SESSAO_DIAS[s["tipo"]] * 86400 if s["tipo"] == "u" else s["expira"]  # pessoa: janela deslizante
        banco.ex("UPDATE sessoes SET ultimo=?, expira=? WHERE hash=?", agora, nova, s["hash"])
    return s


def encerrar(tok=None, tipo=None, ref=None):
    if tok:
        banco.ex("DELETE FROM sessoes WHERE hash=?", _h(tok))
    elif tipo and ref is not None:
        banco.ex("DELETE FROM sessoes WHERE tipo=? AND ref=?", tipo, int(ref))


def marcar_mfa(tok):
    banco.ex("UPDATE sessoes SET mfa=1 WHERE hash=?", _h(tok))


# ------------------------------------------------------------------ código por e-mail (pessoas)
def descartavel(email):
    dom = email.rsplit("@", 1)[-1]
    partes = dom.split(".")
    return any(".".join(partes[i:]) in DESCARTAVEIS for i in range(len(partes) - 1))


def novo_codigo(email, agora=None):
    """Gera o código (só o HMAC fica guardado). Levanta ValueError se pediu demais."""
    agora = agora or time.time()
    eh = email_h(email)
    r = banco.q1("SELECT criado FROM codigos WHERE email_h=?", eh)
    if r and agora - r["criado"] < 45:
        raise ValueError("Espere alguns segundos para pedir outro código.")
    cod = f"{secrets.randbelow(10 ** 6):06d}"
    banco.ex("INSERT OR REPLACE INTO codigos VALUES (?,?,?,?,?)", eh, _cod_h(eh, cod), agora + 600, 0, agora)
    return cod


def _cod_h(eh, cod):
    return hmac.new(("codigo:" + config.SEGREDO).encode(), f"{eh}:{cod}".encode(), hashlib.sha256).hexdigest()


def conferir_codigo(email, cod, agora=None):
    agora = agora or time.time()
    eh = email_h(email)
    r = banco.q1("SELECT * FROM codigos WHERE email_h=?", eh)
    if not r or r["expira"] < agora:
        raise ValueError("Código vencido ou já usado. Se você já entrou, atualize a página; se não, peça outro código.")
    if r["tentativas"] >= 5:
        banco.ex("DELETE FROM codigos WHERE email_h=?", eh)
        raise ValueError("Tentativas demais. Peça outro código.")
    if not re.fullmatch(r"\d{6}", str(cod or "")) or not hmac.compare_digest(r["codigo_h"], _cod_h(eh, str(cod))):
        banco.ex("UPDATE codigos SET tentativas=tentativas+1 WHERE email_h=?", eh)
        raise ValueError("Código errado.")
    banco.ex("DELETE FROM codigos WHERE email_h=?", eh)
    return eh


def entrar_usuario(eh, aceitou_termos, agora=None):
    agora = agora or time.time()
    u = banco.q1("SELECT * FROM usuarios WHERE email_h=?", eh)
    if u and u["bloqueado"]:
        raise ValueError("Acesso suspenso. Fale com o contato nos termos.")
    if not u:
        if not aceitou_termos:
            raise ValueError("Para criar a conta, aceite os termos e a política de privacidade.")
        uid = banco.ex("INSERT INTO usuarios (email_h, criado, ultimo, termos) VALUES (?,?,?,?)", eh, agora, agora, TERMOS_VERSAO)
        return banco.q1("SELECT * FROM usuarios WHERE id=?", uid), True
    banco.ex("UPDATE usuarios SET ultimo=? WHERE id=?", agora, u["id"])
    return u, False


def eh_admin(eh):
    return any(hmac.compare_digest(eh, email_h(e)) for e in config.ADMIN_EMAILS)


# ------------------------------------------------------------------ senha (postos)
def hash_senha(senha, sal):
    pim = hmac.new(("senha:" + config.SEGREDO).encode(), senha.encode(), hashlib.sha256).digest()
    return hashlib.scrypt(pim, salt=sal, **SCRYPT)


def validar_senha(senha, email=""):
    if not isinstance(senha, str) or len(senha) < 10:
        raise ValueError("A senha precisa de pelo menos 10 caracteres.")
    if len(senha) > 128:
        raise ValueError("Senha longa demais.")
    if senha.lower() in FRACAS or len(set(senha)) < 5 or (email and email.split("@")[0].lower() in senha.lower()):
        raise ValueError("Senha fácil de adivinhar. Misture letras, números e símbolos.")


async def senha_vazada(http, senha):
    """Quantas vezes aparece em vazamentos (Pwned Passwords, só os 5 primeiros caracteres do SHA-1 saem). None = sem resposta."""
    if http is None:
        return None
    h = hashlib.sha1(senha.encode()).hexdigest().upper()  # noqa: S324 (exigido pelo serviço)
    try:
        r = await http.get("https://api.pwnedpasswords.com/range/" + h[:5], headers={"Add-Padding": "true"}, timeout=5)
        if r.status_code != 200:
            return None
        for linha in r.text.splitlines():
            suf, _, n = linha.strip().partition(":")
            if suf.upper() == h[5:]:
                return int(n or 0)
        return 0
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ duas etapas (TOTP, RFC 6238)
def _chave_cifra():
    return hashlib.sha256(("cifra:" + config.SEGREDO).encode()).digest()


def cifrar(txt):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    n = os.urandom(12)
    return base64.b64encode(n + AESGCM(_chave_cifra()).encrypt(n, txt.encode(), None)).decode()


def decifrar(blob):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    raw = base64.b64decode(blob)
    return AESGCM(_chave_cifra()).decrypt(raw[:12], raw[12:], None).decode()


def novo_totp():
    return base64.b32encode(os.urandom(20)).decode().rstrip("=")


def totp_codigo(segredo, passo):
    k = base64.b32decode(segredo + "=" * (-len(segredo) % 8))
    d = hmac.new(k, struct.pack(">Q", passo), hashlib.sha1).digest()  # noqa: S324 (RFC 6238)
    o = d[-1] & 15
    return f"{(struct.unpack('>I', d[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** 6:06d}"


def totp_conferir(segredo, codigo, ultimo_passo=0, agora=None):
    """Devolve o passo usado (para impedir reuso) ou None. Aceita 30 s antes/depois (relógio do celular)."""
    codigo = re.sub(r"\D", "", str(codigo or ""))
    if len(codigo) != 6:
        return None
    p = int((agora or time.time()) // 30)
    for passo in (p - 1, p, p + 1):
        if passo > ultimo_passo and hmac.compare_digest(totp_codigo(segredo, passo), codigo):
            return passo
    return None


def uri_totp(segredo, conta):
    from urllib.parse import quote
    emissor = quote(config.SITE_NOME)
    return f"otpauth://totp/{emissor}:{quote(conta)}?secret={segredo}&issuer={emissor}&digits=6&period=30"


def qr_svg(texto):
    import io

    import qrcode
    import qrcode.image.svg
    buf = io.BytesIO()
    qrcode.make(texto, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2).save(buf)
    return "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()


# ------------------------------------------------------------------ anti-robô (Cloudflare Turnstile)
async def turnstile_ok(http, token, ip):
    if not config.TURNSTILE_SEGREDO:
        return True
    if not token or len(str(token)) > 2048:
        return False
    try:
        j = await externo.post_json(http, "https://challenges.cloudflare.com/turnstile/v0/siteverify",
                                    form={"secret": config.TURNSTILE_SEGREDO, "response": str(token), "remoteip": ip}, timeout=8)
        return bool(j.get("success"))
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ envio do e-mail
ULTIMO_EMAIL = {}  # só nos testes


async def enviar_email(http, para, assunto, texto):
    if config.TESTE:
        ULTIMO_EMAIL[para] = texto
        return True
    if not config.EMAIL_CHAVE or not config.EMAIL_REMETENTE:
        raise ValueError("O envio de e-mail ainda não foi configurado.")
    rem = {"name": config.SITE_NOME, "email": config.EMAIL_REMETENTE}
    if config.EMAIL_PROVEDOR == "resend":
        await externo.post_json(http, "https://api.resend.com/emails", {
            "from": f"{config.SITE_NOME} <{config.EMAIL_REMETENTE}>", "to": [para], "subject": assunto, "text": texto},
            {"Authorization": "Bearer " + config.EMAIL_CHAVE})
    else:
        await externo.post_json(http, "https://api.brevo.com/v3/smtp/email", {
            "sender": rem, "to": [{"email": para}], "subject": assunto, "textContent": texto},
            {"api-key": config.EMAIL_CHAVE, "accept": "application/json"})
    return True
