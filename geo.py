"""Mapa e rota.
- Coordenada do posto: endereço do cadastro da ANP → Pelias (HeiGIT, com a chave). Feito aos poucos, para as cidades
  que as pessoas abrem. O posto cadastrado pode corrigir arrastando o pino.
- Nome fantasia: BrasilAPI (dados públicos da Receita pelo CNPJ), aos poucos.
- Rota: openrouteservice (com a chave) ou OSRM público; cidades no caminho e o posto mais barato de cada uma.
Privacidade: para fora só vão endereço de posto, CNPJ de posto e coordenadas de cidade ou lugar escolhido."""
import asyncio
import logging
import re
import time
from datetime import timedelta

import banco
import config
import externo
import precos
from util import PRODUTOS, hav, hoje as _hoje, nome_bonito, texto

log = logging.getLogger("qp")
URL_ORS = "https://api.heigit.org/openrouteservice/v2/directions/driving-car"
URL_GEO = "https://api.heigit.org/pelias/v1/search"
URL_AUTO = "https://api.heigit.org/pelias/v1/autocomplete"
PERTO_KM = 6.0
_fila_geo = []          # cidades abertas recentemente (para geocodificar os postos delas)
_fila_cnpj = []


_acordar = None  # asyncio.Event: acorda a rodada de geocodificação quando alguém abre uma cidade


def acordador():
    global _acordar
    if _acordar is None:
        _acordar = asyncio.Event()
    return _acordar


def pedir_cidade(ibge):
    if not banco.q1("SELECT 1 FROM postos WHERE cidade=? AND ativo=1 AND ((lat IS NULL AND COALESCE(geo,'') <> 'manual')" +
                    (" OR geo='aprox'" if config.GOOGLE_GEO_CHAVE else "") + ") LIMIT 1", ibge):
        return
    if ibge not in _fila_geo:
        _fila_geo.append(ibge)
        del _fila_geo[:-50]
        if _acordar is not None:
            _acordar.set()


URL_NOMINATIM = "https://nominatim.openstreetmap.org/search"
URL_OVERPASS = "https://overpass-api.de/api/interpreter"
_PALAVRAS_VAZIAS = {"posto", "postos", "ltda", "comercial", "comercio", "combustivel", "combustiveis", "de", "do", "da", "dos", "das",
                    "e", "me", "epp", "eireli", "auto", "derivados", "petroleo", "servicos", "rede", "filial", "sa", "s/a", "abastecimento"}


def _palavras(t):
    from util import sem_acento
    return {w for w in re.findall(r"[a-z0-9]+", sem_acento(t or "").lower()) if len(w) >= 4 and w not in _PALAVRAS_VAZIAS}


async def _nom(http, txt, c, raio=25):
    j = await externo.buscar(http, "nom:" + txt[:150], 180 * 86400, URL_NOMINATIM,
                             {"q": txt, "format": "jsonv2", "limit": 1, "countrycodes": "br"},
                             {"User-Agent": f"{config.SITE_NOME} ({config.SITE_URL})", "Accept-Language": "pt-BR"})
    await asyncio.sleep(1.1)  # regra do Nominatim: no máximo 1 pedido por segundo
    try:
        lat, lng = float(j[0]["lat"]), float(j[0]["lon"])
    except (TypeError, KeyError, IndexError, ValueError):
        return None
    if hav((lat, lng), (c["lat"], c["lng"])) > raio:  # caiu em outra cidade
        return None
    return round(lat, 6), round(lng, 6)


async def postos_osm(http, c):
    """Postos (amenity=fuel) do OpenStreetMap perto do centro da cidade. Cache de 30 dias."""
    q = (f'[out:json][timeout:25];(node["amenity"="fuel"](around:12000,{c["lat"]},{c["lng"]});'
         f'way["amenity"="fuel"](around:12000,{c["lat"]},{c["lng"]}););out center 150;')
    j = await externo.buscar(http, f"osmfuel:{c['ibge']}", 30 * 86400, URL_OVERPASS, {"data": q},
                             {"User-Agent": f"{config.SITE_NOME} ({config.SITE_URL})"})
    out = []
    for e in (j or {}).get("elements", []) if isinstance(j, dict) else []:
        t = e.get("tags") or {}
        lat, lng = e.get("lat") or (e.get("center") or {}).get("lat"), e.get("lon") or (e.get("center") or {}).get("lon")
        if lat and lng:
            out.append({"lat": round(float(lat), 6), "lng": round(float(lng), 6),
                        "palavras": _palavras(" ".join(str(t.get(k, "")) for k in ("name", "brand", "operator", "addr:street")))})
    return out


def casar_osm(p, osm):
    """O ponto do OSM cujo nome/marca tem palavra em comum com o nome do posto (só se for um único)."""
    w = _palavras(f"{p.get('fantasia') or ''} {p.get('razao') or ''}")
    if not w:
        return None
    achados = [o for o in osm if o["palavras"] & w]
    return (achados[0]["lat"], achados[0]["lng"]) if len(achados) == 1 else None


def _sem_numero(end):
    end = re.sub(r"\b(s/?n|km\s*\d+[\d,.]*)\b", "", end or "", flags=re.I)
    return re.sub(r",?\s*\d+[a-z]?\s*$", "", end.strip(" ,"), flags=re.I).strip(" ,")


def aproximado(p, c):
    """Sem endereço achado: perto do centro da cidade (espalhado pelo id, ~300 m), marcado como aproximado."""
    import math
    a = (p["id"] * 2.399963) % (2 * math.pi)
    r = 0.0012 + (p["id"] % 7) * 0.0004
    return round(c["lat"] + r * math.sin(a), 6), round(c["lng"] + r * math.cos(a), 6)


async def _nominatim(http, p, c):
    """Sem a chave da HeiGIT: Nominatim (OpenStreetMap), grátis. Tenta o endereço inteiro e depois só a rua."""
    end = re.sub(r"\b(s/?n|km\s*\d+[\d,.]*)\b", "", p["endereco"], flags=re.I).strip(" ,")
    ll = await _nom(http, f"{end}, {c['nome']}, {c['uf']}, Brasil", c)
    if ll:
        return ll, "nom"
    rua = _sem_numero(p["endereco"])
    if rua and rua != end:
        ll = await _nom(http, f"{rua}, {c['nome']}, {c['uf']}, Brasil", c)
        if ll:
            return ll, "nom-rua"
    return None, ""


URL_GOOGLE = "https://maps.googleapis.com/maps/api/geocode/json"


async def _google(http, txt, c):
    """Google Geocoding API (com a chave). Aceita só resultado de rua/número, não o centro da cidade."""
    j = await externo.buscar(http, "ggeo:" + txt[:150], 365 * 86400, URL_GOOGLE,
                             {"address": txt, "region": "br", "language": "pt-BR", "components": "country:BR",
                              "key": config.GOOGLE_GEO_CHAVE})
    try:
        if j.get("status") != "OK":
            if j.get("status") not in ("ZERO_RESULTS",):
                log.warning("google geocoding: %s %s", j.get("status"), str(j.get("error_message") or "")[:120])
            return None
        r = j["results"][0]
        tipo = r["geometry"].get("location_type")
        tipos = set(r.get("types") or [])
        if tipo == "APPROXIMATE" or tipos & {"locality", "administrative_area_level_2", "political"} == tipos:
            return None
        lat, lng = float(r["geometry"]["location"]["lat"]), float(r["geometry"]["location"]["lng"])
    except (TypeError, KeyError, IndexError, ValueError, AttributeError):
        return None
    if hav((lat, lng), (c["lat"], c["lng"])) > 25:
        return None
    return round(lat, 6), round(lng, 6)


async def coord_cidade(http, c):
    """Centro da cidade (quando a lista de municípios veio sem): Google (com a chave) ou Nominatim."""
    if config.GOOGLE_GEO_CHAVE:
        j = await externo.buscar(http, f"ggeoc:{c['ibge']}", 365 * 86400, URL_GOOGLE,
                                 {"address": f"{c['nome']} - {c['uf']}, Brasil", "region": "br", "components": "country:BR",
                                  "key": config.GOOGLE_GEO_CHAVE})
        try:
            loc = j["results"][0]["geometry"]["location"]
            return round(float(loc["lat"]), 6), round(float(loc["lng"]), 6)
        except (TypeError, KeyError, IndexError, ValueError):
            pass
    j = await externo.buscar(http, f"nomc:{c['ibge']}", 365 * 86400, URL_NOMINATIM,
                             {"city": c["nome"], "state": c["uf"], "country": "Brasil", "format": "jsonv2", "limit": 1},
                             {"User-Agent": f"{config.SITE_NOME} ({config.SITE_URL})", "Accept-Language": "pt-BR"})
    await asyncio.sleep(1.1)
    try:
        return round(float(j[0]["lat"]), 6), round(float(j[0]["lon"]), 6)
    except (TypeError, KeyError, IndexError, ValueError):
        return None


async def localizar_posto(http, p, c, osm=None):
    """Ordem: posto no OpenStreetMap (pelo nome) → endereço (Pelias com a chave, ou Nominatim) → rua → aproximado."""
    if osm:
        ll = casar_osm(p, osm)
        if ll:
            return ll, "osm"
    if config.GOOGLE_GEO_CHAVE and c.get("lat"):
        nome = p.get("fantasia") or p.get("razao") or ""
        for txt in ([f"{p['endereco']}, {p.get('bairro') or ''}, {c['nome']} - {c['uf']}"] if p.get("endereco") else []) + \
                   ([f"{nome}, {c['nome']} - {c['uf']}"] if nome else []):
            ll = await _google(http, txt, c)
            if ll:
                return ll, "google"
    if p.get("endereco"):
        if config.ORS_CHAVE:
            ll = await geocodar_posto(http, p, c)
            if ll:
                return ll, "pelias"
        ll, fonte = await _nominatim(http, p, c)
        if ll:
            return ll, fonte
    if c.get("lat") and c.get("lng"):
        return aproximado(p, c), "aprox"
    return None, "falhou"


async def geocodar_posto(http, p, c):
    if not p.get("endereco"):
        return None
    if not config.ORS_CHAVE:
        ll, _ = await _nominatim(http, p, c)
        return ll
    txt = f"{p['endereco']}, {p.get('bairro') or ''}, {c['nome']}, {c['uf']}"
    j = await externo.buscar(http, "geo:" + txt[:150], 180 * 86400, URL_GEO,
                             {"text": txt, "boundary.country": "BR", "size": 1, "lang": "pt",
                              "focus.point.lat": c["lat"], "focus.point.lon": c["lng"]}, {"Authorization": config.ORS_CHAVE})
    try:
        f = j["features"][0]
        lng, lat = f["geometry"]["coordinates"][:2]
        conf = float((f.get("properties") or {}).get("confidence") or 0)
    except (TypeError, KeyError, IndexError, ValueError):
        return None
    if hav((lat, lng), (c["lat"], c["lng"])) > 40 or conf < 0.5:  # caiu longe da cidade ou com pouca certeza
        return None
    return round(float(lat), 6), round(float(lng), 6)


async def trabalhar_geo(http, por_vez=12):
    """Uma rodada: coordenadas dos postos das cidades abertas e nome fantasia pela BrasilAPI.
    Refaz os que falharam antes (versões antigas só tentavam o endereço inteiro)."""
    feitos = 0
    while _fila_geo and feitos < por_vez:
        ibge = _fila_geo[0]
        c = banco.q1("SELECT * FROM cidades WHERE ibge=?", ibge)
        ps = banco.q("SELECT * FROM postos WHERE cidade=? AND ativo=1 AND (geo='' OR geo IS NULL OR geo LIKE 'falhou:%' OR "
                     "(lat IS NULL AND COALESCE(geo, '') <> 'manual')" + (" OR geo='aprox'" if config.GOOGLE_GEO_CHAVE else "") +
                     ") LIMIT ?", ibge, por_vez - feitos)
        if not ps or not c:
            _fila_geo.pop(0)
            continue
        if not (c.get("lat") and c.get("lng")):  # cidade sem coordenada na lista do IBGE: busca a da cidade primeiro
            ll = await coord_cidade(http, c)
            log.info("geo cidade %s/%s sem coordenada: %s", c["nome"], c["uf"], "achada" if ll else "não achada")
            if ll:
                banco.ex("UPDATE cidades SET lat=?, lng=? WHERE ibge=?", ll[0], ll[1], ibge)
                c = {**c, "lat": ll[0], "lng": ll[1]}
            else:
                _fila_geo.pop(0)
                continue
        osm = await postos_osm(http, c) if c.get("lat") else []
        log.info("geo %s/%s: %d posto(s) a localizar, %d no OpenStreetMap", c["nome"], c["uf"], len(ps), len(osm))
        for p in ps:
            ll, fonte = await localizar_posto(http, p, c, osm)
            log.info("geo posto %s: %s", p["id"], fonte)
            banco.ex("UPDATE postos SET lat=?, lng=?, geo=? WHERE id=?", ll[0] if ll else None, ll[1] if ll else None, fonte, p["id"])
            feitos += 1
            if not p.get("fantasia") and p["cnpj"] not in _fila_cnpj:
                _fila_cnpj.append(p["cnpj"])
    for _ in range(min(6, len(_fila_cnpj))):
        cnpj = _fila_cnpj.pop(0)
        j = await externo.buscar(http, "cnpj:" + cnpj, 365 * 86400, f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}")
        fant = nome_bonito(texto((j or {}).get("nome_fantasia"), 60)) if isinstance(j, dict) else ""
        banco.ex("UPDATE postos SET fantasia=? WHERE cnpj=? AND (fantasia IS NULL OR fantasia='')", fant or "", cnpj)
        await asyncio.sleep(1.5)  # gentil com a BrasilAPI
    return feitos


async def lugares(http, q):
    q = texto(q, 60)
    out = [{"nome": f"{c['nome']}/{c['uf']}", "sub": "cidade", "ibge": c["ibge"],
            **(banco.q1("SELECT lat, lng FROM cidades WHERE ibge=?", c["ibge"]) or {})} for c in precos.buscar_cidades(q, 5)]
    if config.ORS_CHAVE and len(q) >= 3:
        j = await externo.buscar(http, "auto:" + q.lower(), 86400, URL_AUTO, {"text": q, "boundary.country": "BR", "size": 5, "lang": "pt"},
                                 {"Authorization": config.ORS_CHAVE})
        for f in (j or {}).get("features", [])[:5] if isinstance(j, dict) else []:
            try:
                lng, lat = f["geometry"]["coordinates"][:2]
                nome = texto((f.get("properties") or {}).get("label"), 80)
                if nome and not any(abs(o["lat"] - lat) < 0.01 and abs(o["lng"] - lng) < 0.01 for o in out):
                    out.append({"nome": nome, "sub": "lugar", "lat": round(lat, 5), "lng": round(lng, 5)})
            except (KeyError, TypeError, ValueError):
                continue
    return out[:10]


async def rota_entre(http, o, d):
    k = f"rota:{o[0]:.3f},{o[1]:.3f}:{d[0]:.3f},{d[1]:.3f}"
    if config.ORS_CHAVE:
        j = await externo.buscar(http, k + ":ors", 7 * 86400, URL_ORS, {"start": f"{o[1]},{o[0]}", "end": f"{d[1]},{d[0]}"},
                                 {"Authorization": config.ORS_CHAVE, "Accept": "application/geo+json"})
        try:
            f = j["features"][0]
            return {"pontos": [[c[1], c[0]] for c in f["geometry"]["coordinates"]],
                    "km": f["properties"]["summary"]["distance"] / 1000, "horas": f["properties"]["summary"]["duration"] / 3600}
        except (TypeError, KeyError, IndexError):
            pass
    j = await externo.buscar(http, k + ":osrm", 7 * 86400, f"https://router.project-osrm.org/route/v1/driving/{o[1]},{o[0]};{d[1]},{d[0]}",
                             {"overview": "full", "geometries": "geojson"}, {"User-Agent": config.SITE_NOME})
    try:
        r = j["routes"][0]
        return {"pontos": [[c[1], c[0]] for c in r["geometry"]["coordinates"]], "km": r["distance"] / 1000, "horas": r["duration"] / 3600}
    except (TypeError, KeyError, IndexError):
        return None


def _amostrar(pontos, passo=1.5):
    out, km, ult = [], 0.0, None
    for p in pontos:
        if ult is not None:
            km += hav(ult, p)
        if not out or km - out[-1][2] >= passo:
            out.append((p[0], p[1], km))
        ult = p
    return out


def cidades_no_caminho(pontos, perto=PERTO_KM):
    am = _amostrar(pontos)
    if not am:
        return []
    grade = {}
    for la, lo, km in am:
        grade.setdefault((int(la * 10), int(lo * 10)), []).append((la, lo, km))
    la0, la1 = min(p[0] for p in am) - 0.1, max(p[0] for p in am) + 0.1
    lo0, lo1 = min(p[1] for p in am) - 0.1, max(p[1] for p in am) + 0.1
    out = []
    for c in banco.q("SELECT ibge, uf, nome, lat, lng FROM cidades WHERE lat BETWEEN ? AND ? AND lng BETWEEN ? AND ?", la0, la1, lo0, lo1):
        gi, gj = int(c["lat"] * 10), int(c["lng"] * 10)
        melhor = None
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for la, lo, km in grade.get((gi + di, gj + dj), []):
                    dist = hav((c["lat"], c["lng"]), (la, lo))
                    if melhor is None or dist < melhor[0]:
                        melhor = (dist, km)
        if melhor and melhor[0] <= perto:
            out.append({**c, "km": round(melhor[1], 1), "desvio": round(melhor[0], 1)})
    return sorted(out, key=lambda x: x["km"])


def _ponto(c):
    if c.get("ibge"):
        x = precos.cidade_info(c["ibge"])
        return (x["lat"], x["lng"]), f"{x['nome']}/{x['uf']}"
    lat, lng = float(c["lat"]), float(c["lng"])
    if not (-34 <= lat <= 6 and -74 <= lng <= -28):
        raise ValueError("Ponto fora do Brasil.")
    return (lat, lng), texto(c.get("nome"), 60) or "Ponto escolhido"


async def rota(http, c, hoje=None):
    """Rota com o posto mais barato (atualizado nos últimos 7 dias) de cada cidade no caminho."""
    hoje = hoje or _hoje()
    produto = c.get("produto") or "gasolina"
    if produto not in PRODUTOS:
        raise ValueError("Combustível inválido.")
    (o, on), (d, dn) = _ponto(c.get("origem") or {}), _ponto(c.get("destino") or {})
    r = await rota_entre(http, o, d)
    if not r:
        raise ValueError("Não consegui calcular a rota agora. Tente de novo.")
    paradas = []
    for cid in cidades_no_caminho(r["pontos"])[:40]:
        ps = banco.q("SELECT * FROM postos WHERE cidade=? AND ativo=1", cid["ibge"])
        atuais = precos.atuais([p["id"] for p in ps], produto, hoje, 7)
        if not atuais:
            continue
        por = {p["id"]: p for p in ps}
        b = min(atuais.values(), key=lambda x: x["preco"])
        p = por[b["posto"]]
        paradas.append({"cidade": cid["nome"], "uf": cid["uf"], "ibge": cid["ibge"], "km": cid["km"], "desvio": cid["desvio"],
                        "lat": p["lat"] or cid["lat"], "lng": p["lng"] or cid["lng"], "posto_id": p["id"], "posto": precos.nome_posto(p),
                        "endereco": p.get("endereco") or "", "preco": b["preco"], "dia": b["dia"], "selo": precos.selo(b)})
    pts = r["pontos"]
    if len(pts) > 600:  # linha mais leve para o celular
        passo = len(pts) / 600
        pts = [pts[int(i * passo)] for i in range(600)] + [pts[-1]]
    barata = min(paradas, key=lambda x: x["preco"]) if paradas else None
    return {"origem": on, "destino": dn, "km": round(r["km"], 1), "horas": round(r["horas"], 2), "pontos": pts,
            "paradas": paradas, "mais_barata": barata, "produto": produto, "produto_nome": PRODUTOS[produto]}
