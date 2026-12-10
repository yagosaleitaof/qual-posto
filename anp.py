"""Dados abertos (grátis, sem chave):
- Municípios do IBGE com coordenadas (lista pública no GitHub, a partir do IBGE).
- Cadastro de revendedores da ANP: todos os postos autorizados do Brasil (CNPJ, razão social, endereço, bandeira).
- Levantamento de preços da ANP (semanal, uma amostra de postos): preço por posto, casado pelo CNPJ.
O preço da ANP vale como ponto de partida; o informado pelas pessoas e pelo posto fica por cima."""
import asyncio
import csv
import io
import logging
import re
import time
from datetime import date, datetime, timedelta
from urllib.parse import urljoin

import banco
import externo
from util import ANP_PRODUTO, chave_nome, fonetica, nome_bonito, num, preco_valido, sem_acento, so_digitos

log = logging.getLogger("qp")
URL_MUNICIPIOS = "https://raw.githubusercontent.com/kelvins/municipios-brasileiros/main/csv/municipios.csv"
URL_CADASTRO = ("https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-dados-cadastrais-dos-"
                "revendedores-varejistas-de-combustiveis-automotivos/dados-cadastrais-revendedores-varejistas-combustiveis-automoveis.csv")
URL_SERIE = "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis"
UF_IBGE = {"11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO", "21": "MA", "22": "PI", "23": "CE",
           "24": "RN", "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP",
           "41": "PR", "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF"}


# ------------------------------------------------------------------ municípios
def ler_municipios(txt):
    out = []
    for x in csv.DictReader(io.StringIO(txt)):
        uf = UF_IBGE.get(str(x.get("codigo_uf") or "").strip())
        try:
            ibge, lat, lng = int(x["codigo_ibge"]), float(x["latitude"]), float(x["longitude"])
        except (KeyError, TypeError, ValueError):
            continue
        nome = (x.get("nome") or "").strip()
        if uf and nome:
            out.append((ibge, uf, nome, chave_nome(nome), fonetica(nome), round(lat, 5), round(lng, 5)))
    return out


async def atualizar_municipios(http):
    txt = externo.decodificar(await externo.baixar(http, URL_MUNICIPIOS, 5 * 1024 * 1024))
    linhas = ler_municipios(txt)
    if len(linhas) < 5000:
        raise ValueError("lista de municípios incompleta")
    banco.muitos("INSERT OR REPLACE INTO cidades VALUES (?,?,?,?,?,?,?)", linhas)
    banco.ajuste_set("municipios_em", str(time.time()))
    _indice.clear()
    return len(linhas)


_indice = {}


def indice_uf(uf):
    """{chave: ibge} e {fonética: ibge} das cidades do estado (para casar os nomes da ANP: 'ACU' = 'Açu')."""
    if uf not in _indice:
        rs = banco.q("SELECT ibge, chave, fon FROM cidades WHERE uf=?", uf)
        _indice[uf] = ({r["chave"]: r["ibge"] for r in rs}, {r["fon"]: r["ibge"] for r in rs})
    return _indice[uf]


def cidade_por_nome(uf, nome):
    uf = (uf or "").upper().strip()
    por_chave, por_fon = indice_uf(uf)
    c = chave_nome(nome)
    if c in por_chave:
        return por_chave[c]
    f = fonetica(nome)
    if f in por_fon:
        return por_fon[f]
    import difflib
    perto = difflib.get_close_matches(c, list(por_chave), n=1, cutoff=0.88)
    return por_chave[perto[0]] if perto else None


# ------------------------------------------------------------------ cadastro de postos
def _col(cab, *partes):
    cab = [sem_acento(c).replace("_", " ") for c in cab]
    for i, c in enumerate(cab):
        if all(p in c for p in partes):
            return i
    return None


def _endereco(e):
    e = re.sub(r"\s+", " ", (e or "").replace(" ,", ",")).strip(" ,")
    return nome_bonito(e).replace(", S/n", ", s/n").replace(", S/N", ", s/n")[:120]


def ler_cadastro(txt):
    """Linhas do CSV da ANP → tuplas para gravar. Ignora o que não casa com um município do IBGE."""
    r = csv.reader(io.StringIO(txt), delimiter=";")
    cab = next(r, [])
    ic, ir, ie, icp, ib, icep, iu, im, iban = (_col(cab, "CNPJ"), _col(cab, "RAZAO"), _col(cab, "ENDERECO"), _col(cab, "COMPLEMENTO"),
                                               _col(cab, "BAIRRO"), _col(cab, "CEP"), _col(cab, "UF"), _col(cab, "MUNICIPIO"),
                                               _col(cab, "BANDEIRA"))
    if None in (ic, ir, ie, iu, im):
        raise ValueError("formato do cadastro da ANP mudou")
    pega = lambda x, i: (x[i].strip() if i is not None and i < len(x) else "")  # noqa: E731
    out, sem_cidade = [], 0
    for x in r:
        cnpj = so_digitos(pega(x, ic))
        if len(cnpj) != 14:
            continue
        cid = cidade_por_nome(pega(x, iu), pega(x, im))
        if not cid:
            sem_cidade += 1
            continue
        ban = pega(x, iban)
        out.append((cnpj, nome_bonito(pega(x, ir))[:90], nome_bonito(ban)[:40] if ban else "", _endereco(pega(x, ie)),
                    nome_bonito(pega(x, icp))[:60], nome_bonito(pega(x, ib))[:60], so_digitos(pega(x, icep))[:8], cid))
    return out, sem_cidade


def gravar_cadastro(linhas, hoje=None):
    """Insere postos novos e atualiza os dados da ANP dos existentes (sem mexer no que o posto editou).
    Posto que sumiu do cadastro fica inativo (fechou ou perdeu a autorização)."""
    hoje = (hoje or date.today()).isoformat()
    banco.muitos("INSERT INTO postos (cnpj, razao, bandeira, endereco, complemento, bairro, cep, cidade, criado, visto, ativo) "
                 "VALUES (?,?,?,?,?,?,?,?,?,?,1) ON CONFLICT(cnpj) DO UPDATE SET razao=excluded.razao, bandeira=excluded.bandeira, "
                 "endereco=CASE WHEN postos.conta IS NULL THEN excluded.endereco ELSE postos.endereco END, "
                 "complemento=excluded.complemento, bairro=CASE WHEN postos.conta IS NULL THEN excluded.bairro ELSE postos.bairro END, "
                 "cep=excluded.cep, cidade=excluded.cidade, visto=excluded.visto, ativo=1",
                 [(*l, hoje, hoje) for l in linhas])
    if len(linhas) > 20000:  # só desativa com o arquivo completo (nunca com um arquivo cortado)
        banco.ex("UPDATE postos SET ativo=0 WHERE visto<? AND conta IS NULL", hoje)


async def atualizar_cadastro(http):
    txt = externo.decodificar(await externo.baixar(http, URL_CADASTRO, 40 * 1024 * 1024))
    linhas, sem = await asyncio.to_thread(ler_cadastro, txt)
    if len(linhas) < 1000:
        raise ValueError("cadastro da ANP veio incompleto")
    await asyncio.to_thread(gravar_cadastro, linhas)
    banco.ajuste_set("cadastro_em", str(time.time()))
    log.info("cadastro ANP: %d postos (%d sem município)", len(linhas), sem)
    return len(linhas)


# ------------------------------------------------------------------ levantamento de preços (semanal)
def links_serie(html, por_tipo=1):
    hrefs = set(re.findall(r'href="([^"]*/shpc/dsan/(20\d\d)/[^"]+)"', html))
    todos = {}
    for url, ano in hrefs:
        nome = url.rsplit("/", 1)[-1].lower()
        tipo = "gasolina" if "gasolina" in nome else "diesel" if "diesel" in nome else None
        if not tipo:
            continue
        m = re.search(r"(?:^|-)(0[1-9]|1[0-2])(?:-|\.|$)", nome) or re.search(r"20\d\d-(0[1-9]|1[0-2])", nome)
        todos.setdefault(tipo, []).append(((ano, m.group(1) if m else "00"), url))
    out = []
    for tipo in ("gasolina", "diesel"):
        out += [u for _, u in sorted(todos.get(tipo, []), reverse=True)[:por_tipo]]
    return out


def _data(s):
    s = (s or "").strip()
    for f in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:10], f).date()
        except ValueError:
            continue
    return None


def ler_levantamento(txt, desde):
    """Preço de cada posto (pelo CNPJ) por produto e dia de coleta, a partir de 'desde'.
    Devolve {cnpj: {"linha": dados do posto, "precos": {(produto, dia): preco}}}."""
    r = csv.reader(io.StringIO(txt), delimiter=";")
    cab = next(r, [])
    iu, im, irev, ic, irua, inum, ib, icep, ip, idt, iv, iban = (
        _col(cab, "ESTADO"), _col(cab, "MUNICIPIO"), _col(cab, "REVENDA"), _col(cab, "CNPJ"), _col(cab, "RUA"),
        _col(cab, "NUMERO"), _col(cab, "BAIRRO"), _col(cab, "CEP"), _col(cab, "PRODUTO"), _col(cab, "DATA"),
        _col(cab, "VALOR DE VENDA"), _col(cab, "BANDEIRA"))
    if None in (iu, im, ic, ip, idt, iv):
        raise ValueError("formato do levantamento da ANP mudou")
    pega = lambda x, i: (x[i].strip() if i is not None and i < len(x) else "")  # noqa: E731
    out = {}
    for x in r:
        d = _data(pega(x, idt))
        if not d or d < desde:
            continue
        prod = ANP_PRODUTO.get(sem_acento(pega(x, ip)))
        v = num(pega(x, iv))
        cnpj = so_digitos(pega(x, ic))
        if not prod or not preco_valido(prod, v) or len(cnpj) != 14:
            continue
        e = out.setdefault(cnpj, {"linha": (pega(x, iu), pega(x, im), pega(x, irev), pega(x, irua), pega(x, inum),
                                            pega(x, ib), pega(x, icep), pega(x, iban)), "precos": {}})
        e["precos"][(prod, d.isoformat())] = round(v, 3)
    return out


def gravar_levantamento(dados, hoje=None):
    hoje = (hoje or date.today()).isoformat()
    novos, linhas = 0, []
    ids = {r["cnpj"]: r["id"] for r in banco.q("SELECT id, cnpj FROM postos")}
    for cnpj, e in dados.items():
        pid = ids.get(cnpj)
        if not pid:  # posto da pesquisa que não estava no cadastro: entra com os dados da pesquisa
            uf, mun, rev, rua, n, bai, cep, ban = e["linha"]
            cid = cidade_por_nome(uf, mun)
            if not cid:
                continue
            end = _endereco(f"{rua}, {n}" if n else rua)
            pid = banco.ex("INSERT OR IGNORE INTO postos (cnpj, razao, bandeira, endereco, bairro, cep, cidade, criado, visto) "
                           "VALUES (?,?,?,?,?,?,?,?,?)", cnpj, nome_bonito(rev)[:90], nome_bonito(ban)[:40], end,
                           nome_bonito(bai)[:60], so_digitos(cep)[:8], cid, hoje, hoje)
            ids[cnpj] = pid
            novos += 1
        for (prod, dia), v in e["precos"].items():
            linhas.append((pid, prod, v, dia, "anp", "anp", None, time.time()))
    banco.muitos("INSERT INTO precos (posto, produto, preco, dia, fonte, origem, autor, criado) VALUES (?,?,?,?,?,?,?,?) "
                 "ON CONFLICT(posto, produto, dia, fonte) DO UPDATE SET preco=excluded.preco", linhas)
    return len(linhas), novos


async def atualizar_levantamento(http, meses=12):
    """Primeira vez: os últimos 12 meses (cada posto pesquisado fica com o último preço que a ANP coletou).
    Depois: só os 2 arquivos mais recentes de cada tipo (a ANP acrescenta as semanas novas neles).
    Um arquivo que falhar (o site da ANP corta downloads grandes às vezes) é tentado de novo na próxima rodada."""
    import json
    html = externo.decodificar(await externo.baixar(http, URL_SERIE, 5 * 1024 * 1024))
    links = links_serie(html, por_tipo=meses + 1)
    if not links:
        raise ValueError("sem arquivos na página da ANP")
    recentes = set(links_serie(html, por_tipo=2))
    feitos = set(json.loads(banco.ajuste("anp_feitos", "[]")))
    desde = date.today() - timedelta(days=meses * 31 + 10)
    total = novos = falhas = 0
    for url in links:
        if url in feitos and url not in recentes:
            continue
        try:
            txt = externo.decodificar(await externo.baixar(http, urljoin(URL_SERIE, url)))
            dados = await asyncio.to_thread(ler_levantamento, txt, desde)
            t, n = await asyncio.to_thread(gravar_levantamento, dados)
        except Exception as e:  # noqa: BLE001
            falhas += 1
            log.info("levantamento ANP: arquivo falhou (%s), tento de novo depois", type(e).__name__)
            continue
        total, novos = total + t, novos + n
        feitos.add(url)
        banco.ajuste_set("anp_feitos", json.dumps(sorted(feitos)))
    if not falhas:
        banco.ajuste_set("levantamento_em", str(time.time()))
    log.info("levantamento ANP: %d preços, %d postos novos, %d arquivo(s) para tentar de novo", total, novos, falhas)
    return total
