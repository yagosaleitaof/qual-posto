"""Nota fiscal do consumidor (NFC-e) e foto da placa do posto.

NFC-e: lê o QR code da foto (ou o link colado), busca a nota no site da Sefaz e pega os itens de combustível.
A chave da nota traz o CNPJ do posto, então o preço cai no posto certo sem a pessoa escolher.
Segurança (o QR vem de fora): só http/https em domínios .gov.br, sem IP, porta ou usuário na URL; redirecionamentos
checados um a um (máx. 3); resposta até 2 MB; 20 s no máximo. A foto não é guardada.

Placa: a IA (Gemini) lê os preços da foto; a pessoa confere antes de publicar. Limite diário no site todo."""
import base64
import io
import ipaddress
import json
import re
from html import unescape
from urllib.parse import urljoin, urlsplit

import banco
import config
from util import PRODUTOS, hoje as _hoje, preco_valido


# ------------------------------------------------------------------ QR code
def _versoes(img):
    """Variações da foto (cinza) do mais barato ao mais caro: celular tira foto grande e às vezes tremida."""
    from PIL import ImageFilter, ImageOps
    lado = max(img.size)
    tamanhos = [t for t in (1600, 1000, 600) if t < lado]
    if lado <= 2500:
        tamanhos.insert(0, lado)
    for t in tamanhos:
        f = t / lado
        v = img if f == 1 else img.resize((max(1, int(img.width * f)), max(1, int(img.height * f))))
        yield v
        yield ImageOps.autocontrast(v, cutoff=2)
        yield v.filter(ImageFilter.SHARPEN)
        yield v.point(lambda x: 255 if x > 110 else 0)  # preto e branco: cupom térmico apagado


def _abrir(imagem):
    from PIL import Image, ImageOps
    img = Image.open(io.BytesIO(imagem))
    img.load()
    if img.width * img.height > 40_000_000:  # imagem absurda: ignora
        return None
    try:
        img = ImageOps.exif_transpose(img)  # foto deitada pelo sensor do celular
    except Exception:  # noqa: BLE001
        pass
    return img.convert("L")


def _zbar(v):
    try:
        from pyzbar.pyzbar import ZBarSymbol, decode
    except ImportError:
        return None
    for r in decode(v, symbols=[ZBarSymbol.QRCODE]):
        return r.data.decode("utf-8", "ignore") or None
    return None


def _cv2(v):
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    txt, _, _ = cv2.QRCodeDetector().detectAndDecode(np.array(v))
    return txt or None


def _recorte(img):
    """Acha onde está o QR (OpenCV, numa cópia pequena) e devolve o pedaço da foto original ampliado.
    Resolve o caso comum: QR pequeno e meio desfocado numa foto grande."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return []
    from PIL import Image
    lado = max(img.size)
    pts = None
    for alvo in dict.fromkeys(min(lado, x) for x in (1200, 2400, 4000)):
        f = alvo / lado
        peq = img if f == 1 else img.resize((int(img.width * f), int(img.height * f)))
        ok, p = cv2.QRCodeDetector().detect(np.array(peq))
        if ok and p is not None:
            pts = p
            break
    if pts is None:
        return []
    pts = pts.reshape(-1, 2) / f
    x0, y0 = pts.min(axis=0)
    x1, y1 = pts.max(axis=0)
    m = 0.25 * max(x1 - x0, y1 - y0)
    c = img.crop((max(0, int(x0 - m)), max(0, int(y0 - m)), min(img.width, int(x1 + m)), min(img.height, int(y1 + m))))
    out = []
    for k in (2, 3):
        if max(c.size) * k <= 3000:
            out.append(c.resize((c.width * k, c.height * k), Image.LANCZOS))
    return out or [c]


def ler_qr(imagem: bytes):
    """Devolve o texto do QR (ou None). pyzbar em várias versões da foto; depois OpenCV (recorte ampliado do QR)."""
    try:
        img = _abrir(imagem)
    except Exception:  # noqa: BLE001
        return None
    if img is None:
        return None
    try:
        for v in _versoes(img):
            if (t := _zbar(v)):
                return t
        for v in _recorte(img):
            if (t := _zbar(v) or _cv2(v)):
                return t
        if max(img.size) <= 2000:  # sem OpenCV: ampliar a foto inteira (só se não for enorme)
            if (t := _zbar(img.resize((img.width * 2, img.height * 2)))):
                return t
        f = min(1.0, 1600 / max(img.size))
        return _cv2(img if f == 1 else img.resize((int(img.width * f), int(img.height * f))))
    except Exception as e:  # noqa: BLE001
        log_qr(e)
        return None


def log_qr(e):
    import logging
    logging.getLogger("qp").warning("QR: %s", type(e).__name__)


def url_segura(url):
    try:
        p = urlsplit(url.strip())
    except ValueError:
        return False
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password or p.port:
        return False
    try:
        ipaddress.ip_address(p.hostname)
        return False  # IP direto: não
    except ValueError:
        pass
    return p.hostname.lower().endswith(".gov.br")


def chave_da_url(url):
    m = re.search(r"[?&]p=([0-9A-Za-z]{44})", url) or re.search(r"(\d{44})", url)
    return m.group(1) if m else None


async def baixar(http, url):
    for _ in range(4):
        if not url_segura(url):
            raise ValueError("endereço da nota não é de uma Sefaz (.gov.br)")
        async with http.stream("GET", url, timeout=20, follow_redirects=False,
                               headers={"User-Agent": "Mozilla/5.0 (consulta NFC-e)"}) as r:
            if r.status_code in (301, 302, 303, 307, 308):
                url = urljoin(url, r.headers.get("location", ""))
                continue
            if r.status_code != 200:
                raise ValueError(f"Sefaz respondeu {r.status_code}")
            dados = b""
            async for pedaco in r.aiter_bytes():
                dados += pedaco
                if len(dados) > 2_000_000:
                    raise ValueError("página da nota grande demais")
            return dados.decode(r.encoding or "utf-8", "ignore")
    raise ValueError("redirecionamentos demais")


# ------------------------------------------------------------------ leitura da página
def _num(s):
    m = re.search(r"\d[\d.]*(?:,\d+)?", s or "")
    s = m.group(0) if m else ""
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _texto(html):
    html = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html))).strip()


def ler_pagina(html):
    """Layout padrão do portal NFC-e (usado pela maioria das Sefaz). Devolve dict ou None."""
    itens = []
    for bloco in re.findall(r'(?is)<span class="txtTit[^"]*">(.*?)</span>(.*?)(?=<span class="txtTit[^"]*">(?!Vl)|</table>)',
                            html):
        nome = _texto(bloco[0])
        if not nome or nome.lower().startswith("vl"):
            continue
        resto = bloco[1]
        qtd = _num(_texto(m.group(1))) if (m := re.search(r'(?is)class="Rqtd"[^>]*>(.*?)</span>', resto)) else 1
        un = _texto(m.group(1)).replace("UN:", "").strip() if (m := re.search(r'(?is)class="RUN"[^>]*>(.*?)</span>', resto)) else ""
        unit = _num(_texto(m.group(1))) if (m := re.search(r'(?is)class="RvlUnit"[^>]*>(.*?)</span>', resto)) else None
        tot = _num(_texto(m.group(1))) if (m := re.search(r'(?is)class="valor"[^>]*>(.*?)</span>', resto)) else None
        if tot is None:
            continue
        itens.append({"descricao": nome[:60], "qtd": qtd or 1, "unidade": un[:6], "unit": unit or tot / (qtd or 1),
                      "total": tot})
    if not itens:
        return None
    total = _num(m.group(1)) if (m := re.search(r'(?is)class="totalNumb txtMax"[^>]*>(.*?)<', html)) else \
        round(sum(i["total"] for i in itens), 2)
    loja = _texto(m.group(1)) if (m := re.search(r'(?is)class="txtTopo"[^>]*>(.*?)</div>', html)) else ""
    data = None
    if (m := re.search(r"Emiss[ãa]o:?\s*(?:</?\w+[^>]*>\s*)*(\d{2})/(\d{2})/(\d{4})", html)):
        data = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    cidade = uf = None  # endereço do emitente: "Rua X, 123, Bairro, Cidade, UF"
    for t in re.findall(r'(?is)<div class="text"[^>]*>(.*?)</div>', html)[:4]:
        partes = [p.strip() for p in _texto(t).split(",") if p.strip()]
        if len(partes) >= 3 and re.fullmatch(r"[A-Z]{2}", partes[-1]) and "CNPJ" not in partes[0].upper():
            cidade, uf = partes[-2][:40], partes[-1]
    return {"loja": loja[:40] or "Mercado", "total": total, "data": data, "itens": itens, "cidade": cidade, "uf": uf}


async def ler_pagina_ia(html, http, gemini):
    """Plano B para Sefaz com layout diferente: a IA extrai os itens do texto da página."""
    txt = _texto(html)[:9000]
    resp = await gemini([{"text": "Texto da consulta de uma NFC-e. Responda SÓ JSON: {\"loja\": str, \"data\": "
                                  "\"AAAA-MM-DD\" ou null, \"total\": número, \"cidade\": \"cidade do emitente\" ou null, \"uf\": \"UF\" ou null, \"itens\": [{\"descricao\": str, \"qtd\": "
                                  "número, \"unidade\": str, \"unit\": número, \"total\": número}]}\n\n" + txt}],
                         http, json_out=True)
    d = json.loads(re.search(r"\{.*\}", resp, re.S).group(0))
    return d if d.get("itens") and d.get("total") else None




# ------------------------------------------------------------------ IA (Gemini) com teto diário no site todo
def _pode_ia():
    dia = _hoje().isoformat()
    r = banco.ajuste("ia_uso", "")
    d, n = (r.split(":") + ["0"])[:2] if r else (dia, "0")
    n = int(n) if d == dia else 0
    if n >= config.LIM_IA_DIA:
        return False
    banco.ajuste_set("ia_uso", f"{dia}:{n + 1}")
    return True


def _url_modelo():
    m = re.sub(r"[^\w.\-]", "", config.GEMINI_MODEL)
    if config.GEMINI_VIA == "vertex":
        loc = re.sub(r"[^\w\-]", "", config.VERTEX_LOCAL) or "global"
        host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
        proj = re.sub(r"[^\w\-]", "", config.VERTEX_PROJETO)
        return f"https://{host}/v1/projects/{proj}/locations/{loc}/publishers/google/models/{m}:generateContent"
    return f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"


async def _cabecalho(http):
    if config.GEMINI_VIA != "vertex" or config.GEMINI_API_KEY:
        return {"x-goog-api-key": config.GEMINI_API_KEY}
    r = await http.get("http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                       headers={"Metadata-Flavor": "Google"}, timeout=5)
    return {"Authorization": "Bearer " + r.json()["access_token"]}


async def gemini_json(partes, http):
    import externo
    if not config.ia_ligada():
        raise ValueError("A leitura por foto não está ligada agora.")
    if not _pode_ia():
        raise ValueError("A leitura por foto atingiu o limite de hoje. Digite os preços.")
    corpo = {"contents": [{"role": "user", "parts": partes}],
             "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}}
    url = _url_modelo()
    if not externo.permitido(url):
        raise ValueError("IA indisponível.")
    try:
        r = await http.post(url, json=corpo, headers=await _cabecalho(http), timeout=40)
        j = r.json() if r.status_code == 200 else {}
        txt = "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"])
        return json.loads(re.search(r"\{.*\}", txt, re.S).group(0))
    except Exception:  # noqa: BLE001
        raise ValueError("Não consegui ler a foto agora. Tente de novo ou digite os preços.") from None


def _dataurl(v):
    m = re.fullmatch(r"data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=]{100,})", str(v or ""))
    if not m:
        raise ValueError("Envie uma foto (JPG, PNG ou WEBP).")
    dados = base64.b64decode(m.group(2), validate=True)
    if len(dados) > 2_000_000:
        raise ValueError("Foto grande demais.")
    return m.group(1), dados


PROMPT_PLACA = ("Foto da placa (totem) de preços de um posto de combustível no Brasil. Responda SÓ JSON: "
                '{"posto": "nome/bandeira se aparecer" ou null, "precos": [{"produto": "gasolina" | "aditivada" | "etanol" | '
                '"diesel_s10" | "diesel" | "gnv", "preco": número em reais por litro (Diesel S500 ou comum = "diesel"; Diesel S10 = "diesel_s10") (ex.: 6.19; 6,199 vira 6.199)}]}. '
                "Use só o que estiver legível; não invente. Se não for uma placa de preços, devolva precos vazio.")


async def ler_placa(http, dataurl):
    tipo, dados = _dataurl(dataurl)
    j = await gemini_json([{"text": PROMPT_PLACA}, {"inline_data": {"mime_type": "image/" + tipo,
                                                                    "data": base64.b64encode(dados).decode()}}], http)
    out = []
    for p in (j or {}).get("precos", [])[:8] if isinstance((j or {}).get("precos"), list) else []:
        try:
            v = round(float(str(p.get("preco")).replace(",", ".")), 3)
        except (TypeError, ValueError):
            continue
        if p.get("produto") in PRODUTOS and preco_valido(p["produto"], v) and p["produto"] not in {x["produto"] for x in out}:
            out.append({"produto": p["produto"], "nome": PRODUTOS[p["produto"]], "preco": v})
    if not out:
        raise ValueError("Não consegui ler preços nessa foto. Tente mais perto da placa, com boa luz.")
    return {"precos": out}


async def ler_nota(http, dataurl="", url=""):
    """Foto do QR ou link → (chave, nota). A nota traz itens, data e loja."""
    url = str(url or "").strip()
    if not url:
        _, dados = _dataurl(dataurl)
        url = ler_qr(dados) or ""
        if not url:
            raise ValueError("Não achei o QR code nessa foto. Tente mais perto, só o QR, com boa luz.")
    if not url.lower().startswith("http"):
        raise ValueError("Esse QR não é de uma nota fiscal (NFC-e).")
    if not url_segura(url):
        raise ValueError("Esse QR não é de uma Sefaz (.gov.br), então não abro o endereço.")
    chave = chave_da_url(url)
    if not chave:
        raise ValueError("Não achei a chave da nota nesse QR.")
    try:
        html = await baixar(http, url)
    except Exception:  # noqa: BLE001
        raise ValueError("O site da Sefaz não respondeu agora. Tente mais tarde ou digite o preço.") from None
    nota = ler_pagina(html)
    if not nota and config.ia_ligada():
        async def _g(partes, http_, json_out=True):
            return json.dumps(await gemini_json(partes, http_))
        try:
            nota = await ler_pagina_ia(html, http, _g)
        except Exception:  # noqa: BLE001
            nota = None
    if not nota:
        raise ValueError("Não consegui ler os itens nesse site da Sefaz. Digite o preço.")
    return chave, nota
