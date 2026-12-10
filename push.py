"""Notificações (Web Push com VAPID): alerta de preço baixo na cidade escolhida.
A chave privada fica só na VM (pasta de dados, 0600). O endereço de push do navegador é o único dado guardado."""
import json
import logging
import os
import re
import time
from datetime import timedelta

import banco
import config
import precos
from util import PRODUTOS, hoje as _hoje

log = logging.getLogger("qp")


def _vapid():
    from py_vapid import Vapid
    cam = os.path.join(config.DADOS, "vapid_privada.pem")
    if not os.path.exists(cam):
        v = Vapid()
        v.generate_keys()
        v.save_key(cam)
        os.chmod(cam, 0o600)
    return Vapid.from_file(cam)


def chave_publica():
    import base64

    from cryptography.hazmat.primitives import serialization
    pub = _vapid().public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(pub).decode().rstrip("=")


def assinar(uid, sub):
    ep = str((sub or {}).get("endpoint") or "")
    k = (sub or {}).get("keys") or {}
    if not re.fullmatch(r"https://[A-Za-z0-9.\-]+/[^\s]{10,800}", ep) or not k.get("p256dh") or not k.get("auth"):
        raise ValueError("Assinatura inválida.")
    if banco.q1("SELECT COUNT(*) n FROM push WHERE usuario=?", uid)["n"] >= 5:
        banco.ex("DELETE FROM push WHERE endpoint IN (SELECT endpoint FROM push WHERE usuario=? ORDER BY criado LIMIT 1)", uid)
    banco.ex("INSERT OR REPLACE INTO push VALUES (?,?,?,?,?)", ep, uid, str(k["p256dh"])[:200], str(k["auth"])[:60], time.time())
    return {"ok": True}


def enviar(uid, titulo, corpo, url="/"):
    if config.TESTE:
        ENVIADOS.append((uid, titulo, corpo))
        return 1
    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        return 0
    n = 0
    for s in banco.q("SELECT * FROM push WHERE usuario=?", uid):
        try:
            webpush({"endpoint": s["endpoint"], "keys": {"p256dh": s["p256dh"], "auth": s["auth"]}},
                    json.dumps({"titulo": titulo, "corpo": corpo, "url": url}), vapid_private_key=_vapid(),
                    vapid_claims={"sub": "mailto:" + (config.CONTATO or "contato@example.com")}, timeout=10)
            n += 1
        except WebPushException as e:
            if getattr(e, "response", None) is not None and e.response.status_code in (404, 410):
                banco.ex("DELETE FROM push WHERE endpoint=?", s["endpoint"])
        except Exception:  # noqa: BLE001
            log.info("push falhou")
    return n


ENVIADOS = []


def verificar_alertas(hoje=None):
    """Para cada alerta: o menor preço de hoje na cidade (que não seja da ANP). Avisa no máximo 1x por dia."""
    hoje = hoje or _hoje()
    h = hoje.isoformat()
    enviados = 0
    for a in banco.q("SELECT a.*, c.nome, c.uf FROM alertas a JOIN cidades c ON c.ibge=a.cidade WHERE COALESCE(a.avisado,'')<?", h):
        ids = [r["id"] for r in banco.q("SELECT id FROM postos WHERE cidade=? AND ativo=1", a["cidade"])]
        hoje_precos = [r for r in precos.atuais(ids, a["produto"], hoje, 0).values() if r["dia"] == h and r["fonte"] != "anp"]
        if not hoje_precos:
            continue
        b = min(hoje_precos, key=lambda r: r["preco"])
        if a["limite"] and b["preco"] > a["limite"]:
            continue
        p = banco.q1("SELECT fantasia, razao FROM postos WHERE id=?", b["posto"])
        txt = f"{PRODUTOS[a['produto']]} a R$ {b['preco']:.2f} em {precos.nome_posto(p)}".replace(".", ",", 1)
        if enviar(a["usuario"], f"⛽ Preço em {a['nome']}/{a['uf']}", txt, f"/#/posto/{b['posto']}"):
            enviados += 1
        banco.ex("UPDATE alertas SET avisado=? WHERE id=?", h, a["id"])
    return enviados
