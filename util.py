"""Funções pequenas usadas em todo o site."""
import hashlib
import hmac
import math
import re
import unicodedata
from datetime import date, datetime
from zoneinfo import ZoneInfo

import config

PRODUTOS = {"gasolina": "Gasolina comum", "aditivada": "Gasolina aditivada", "etanol": "Etanol",
            "diesel_s10": "Diesel S10", "diesel": "Diesel S500", "gnv": "GNV"}
ANP_PRODUTO = {"GASOLINA": "gasolina", "GASOLINA ADITIVADA": "aditivada", "ETANOL": "etanol", "DIESEL S10": "diesel_s10",
               "DIESEL": "diesel", "GNV": "gnv"}
FAIXA = {"gnv": (2.0, 12.0)}  # preço por litro (m³ no GNV) aceito; fora disso é erro de digitação
FAIXA_PADRAO = (2.0, 15.0)
UFS = ("AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO").split()


def hoje():
    return datetime.now(ZoneInfo(config.FUSO)).date()


def agora_local():
    return datetime.now(ZoneInfo(config.FUSO))


def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", (s or "")) if unicodedata.category(c) != "Mn").upper().strip()


def chave_nome(s):
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", sem_acento(s))).strip()


def fonetica(nome):
    """'Assú' = 'Açu' = 'ACU'; 'Ceará-Mirim' = 'CEARA MIRIM'."""
    t = sem_acento((nome or "").upper().replace("Ç", "S"))
    for a, b in (("PH", "F"), ("TH", "T"), ("Y", "I"), ("W", "V"), ("Z", "S"), ("CH", "X"), ("C", "S")):
        t = t.replace(a, b)
    t = re.sub(r"[^A-Z0-9]", "", t)
    return re.sub(r"(.)\1+", r"\1", t)


def num(v):
    s = str(v if v is not None else "").strip().replace("R$", "").strip()
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def preco_valido(produto, v):
    lo, hi = FAIXA.get(produto, FAIXA_PADRAO)
    return v is not None and lo <= v <= hi


def hav(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def texto(v, n=80):
    """Texto de usuário: sem controle, sem < >, espaços normalizados, cortado."""
    t = re.sub(r"[\x00-\x1f\x7f<>]", " ", str(v or ""))
    return re.sub(r"\s+", " ", t).strip()[:n]


def so_digitos(v):
    return re.sub(r"\D", "", str(v or ""))


def cnpj_valido(c):
    c = so_digitos(c)
    if len(c) != 14 or c == c[0] * 14:
        return False

    def dv(base, pesos):
        s = sum(int(d) * p for d, p in zip(base, pesos))
        r = s % 11
        return "0" if r < 2 else str(11 - r)
    p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    p2 = [6] + p1
    return c[12] == dv(c[:12], p1) and c[13] == dv(c[:13], p2)


def hmac_hex(rotulo, valor, n=32):
    return hmac.new((rotulo + ":" + config.SEGREDO).encode(), str(valor).encode(), hashlib.sha256).hexdigest()[:n]


def email_h(email):
    return hmac_hex("email", (email or "").strip().lower(), 40)


RE_EMAIL = re.compile(r"^[a-z0-9._%+\-]{1,64}@[a-z0-9.\-]{1,190}\.[a-z]{2,24}$")


def email_ok(v):
    e = str(v or "").strip().lower()
    if not RE_EMAIL.match(e) or ".." in e:
        raise ValueError("E-mail inválido.")
    return e


def data_iso(v):
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def br_data(d):
    d = data_iso(d) if not isinstance(d, date) else d
    return d.strftime("%d/%m/%Y") if d else ""


def nome_bonito(s):
    """'AUTO POSTO J P ASSU LTDA' → 'Auto Posto J P Assu Ltda' (siglas curtas ficam em maiúscula)."""
    peq = {"DE", "DA", "DO", "DAS", "DOS", "E"}
    out = []
    for p in re.sub(r"\s+", " ", (s or "").strip()).split(" "):
        u = p.upper()
        if u in ("LTDA", "ME", "EPP", "EIRELI", "SA", "S/A", "BR", "GNV"):
            out.append(u if u != "LTDA" else "Ltda")
        elif u in peq and out:
            out.append(u.lower())
        elif len(u) <= 2 and u.isalpha():
            out.append(u)
        else:
            out.append(p.capitalize())
    return " ".join(out)
