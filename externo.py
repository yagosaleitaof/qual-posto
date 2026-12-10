"""Chamadas para fora (só de saída; a VM não abre porta). Só fala com os sites da lista e guarda em cache.
Nunca manda dado pessoal: só CNPJ de posto, nome de cidade, endereço do posto e coordenadas."""
import json
import logging
import time
from urllib.parse import urlparse

import banco

log = logging.getLogger("qp")
PERMITIDOS = {"www.gov.br", "raw.githubusercontent.com", "brasilapi.com.br", "api.heigit.org", "router.project-osrm.org",
              "challenges.cloudflare.com", "api.brevo.com", "api.resend.com", "generativelanguage.googleapis.com",
              "aiplatform.googleapis.com", "api.pwnedpasswords.com", "nominatim.openstreetmap.org", "overpass-api.de", "maps.googleapis.com", "gravatar.com"}
_mem = {}


def cache_get(chave, max_idade):
    if chave in _mem and time.time() - _mem[chave][1] < max_idade:
        return _mem[chave][0]
    r = banco.q1("SELECT valor, ts FROM cache WHERE chave=?", chave)
    if r and time.time() - r["ts"] < max_idade:
        v = json.loads(r["valor"])
        _mem[chave] = (v, r["ts"])
        return v
    return None


def cache_velho(chave):
    r = banco.q1("SELECT valor FROM cache WHERE chave=?", chave)
    return json.loads(r["valor"]) if r else None


def cache_set(chave, valor):
    banco.ex("INSERT OR REPLACE INTO cache VALUES (?,?,?)", chave, json.dumps(valor), time.time())
    if len(_mem) > 2000:
        _mem.clear()
    _mem[chave] = (valor, time.time())


def permitido(url):
    p = urlparse(url)
    host = p.hostname or ""
    return p.scheme == "https" and (host in PERMITIDOS or host.endswith("-aiplatform.googleapis.com"))


async def get_json(http, url, params=None, headers=None, timeout=20):
    if not permitido(url):
        raise ValueError("site não permitido")
    r = await http.get(url, params=params, headers=headers or {}, timeout=timeout)
    if r.status_code != 200:
        raise ValueError(f"HTTP {r.status_code}")
    return r.json()


async def post_json(http, url, corpo=None, headers=None, timeout=20, form=None):
    if not permitido(url):
        raise ValueError("site não permitido")
    if form is not None:
        r = await http.post(url, data=form, headers=headers or {}, timeout=timeout)
    else:
        r = await http.post(url, json=corpo, headers=headers or {}, timeout=timeout)
    if r.status_code not in (200, 201, 202):
        raise ValueError(f"HTTP {r.status_code}")
    try:
        return r.json()
    except Exception:  # noqa: BLE001
        return {}


async def buscar(http, chave, max_idade, url, params=None, headers=None):
    """Cache → site → cache vencido (melhor que nada se o site cair)."""
    v = cache_get(chave, max_idade)
    if v is not None:
        return v
    try:
        v = await get_json(http, url, params, headers)
        cache_set(chave, v)
        return v
    except Exception as e:  # noqa: BLE001
        log.info("externo %s: %s", chave[:40], type(e).__name__)
        return cache_velho(chave)


async def baixar(http, url, max_bytes=60 * 1024 * 1024, timeout=120):
    if not permitido(url):
        raise ValueError("site não permitido")
    dados = bytearray()
    async with http.stream("GET", url, timeout=timeout, follow_redirects=False,
                           headers={"User-Agent": "Mozilla/5.0 (catalogo de precos de combustivel)"}) as r:
        if r.status_code != 200:
            raise ValueError(f"HTTP {r.status_code}")
        async for p in r.aiter_bytes():
            dados += p
            if len(dados) > max_bytes:
                raise ValueError("arquivo grande demais")
    return bytes(dados)


def decodificar(dados):
    for enc in ("utf-8-sig", "latin-1"):
        try:
            return dados.decode(enc)
        except UnicodeDecodeError:
            continue
    return dados.decode("utf-8", "ignore")
