"""Controle de foto da placa já usada: a mesma foto não publica preço duas vezes.

Duas marcas por foto:
- o SHA-256 do arquivo original (calculado no aparelho, antes de reduzir), para a cópia exata;
- a "impressão digital" da imagem (dHash de 64 bits, calculado aqui), que reconhece a mesma foto reduzida, reenviada
  por outro aplicativo ou com leve diferença de cor/tamanho (até 5 bits diferentes).
Só vira "usada" quando pelo menos um preço daquela foto é publicado; se deu erro, a pessoa pode tentar de novo."""
import io
import json
import re
import secrets
import time

import banco

LIMIAR = 5
VALIDADE_PENDENTE = 3600


def _tab():
    banco.ex("CREATE TABLE IF NOT EXISTS fotos_usadas (marca TEXT PRIMARY KEY, tipo TEXT, usuario INTEGER, quando REAL)")


def dhash(dados):
    from PIL import Image
    img = Image.open(io.BytesIO(dados)).convert("L").resize((9, 8), Image.LANCZOS)
    px = list(img.getdata())
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (1 if px[y * 9 + x] > px[y * 9 + x + 1] else 0)
    return f"{bits:016x}"


def _distancia(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def ja_usada(original, dh):
    _tab()
    if original and banco.q1("SELECT 1 FROM fotos_usadas WHERE marca=?", "o:" + original):
        return True
    for r in banco.q("SELECT marca FROM fotos_usadas WHERE tipo='d' AND quando>?", time.time() - 180 * 86400):
        if _distancia(r["marca"][2:], dh) <= LIMIAR:
            return True
    return False


def registrar_pendente(uid, original, dh):
    """Guarda as marcas até um preço ser publicado; devolve o código da foto para o informar."""
    fid = secrets.token_hex(12)
    banco.ex("INSERT OR REPLACE INTO cache VALUES (?,?,?)", "fotopend:" + fid,
             json.dumps({"uid": uid, "o": original, "d": dh}), time.time())
    return fid


def confirmar(uid, fid):
    """Chamado depois que um preço daquela foto foi publicado: a foto passa a ser 'usada'."""
    if not fid or not re.fullmatch(r"[0-9a-f]{24}", str(fid)):
        return
    r = banco.q1("SELECT valor, ts FROM cache WHERE chave=?", "fotopend:" + fid)
    if not r or time.time() - r["ts"] > VALIDADE_PENDENTE:
        return
    j = json.loads(r["valor"])
    if j.get("uid") != uid:
        return
    _tab()
    agora = time.time()
    if j.get("o"):
        banco.ex("INSERT OR IGNORE INTO fotos_usadas VALUES (?,?,?,?)", "o:" + j["o"], "o", uid, agora)
    banco.ex("INSERT OR IGNORE INTO fotos_usadas VALUES (?,?,?,?)", "d:" + j["d"], "d", uid, agora)


def foto_valida(fid, uid):
    if not fid or not re.fullmatch(r"[0-9a-f]{24}", str(fid)):
        return False
    r = banco.q1("SELECT valor, ts FROM cache WHERE chave=?", "fotopend:" + fid)
    return bool(r) and time.time() - r["ts"] <= VALIDADE_PENDENTE and json.loads(r["valor"]).get("uid") == uid
