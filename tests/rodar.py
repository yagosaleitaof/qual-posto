"""Testes de ponta a ponta (servidor real em memória, internet simulada).  Rode:  QP_TESTE=1 python3 tests/rodar.py"""
import asyncio
import base64
import io
import json
import os
import re
import sys
import time
from datetime import timedelta

os.environ["QP_TESTE"] = "1"
os.environ.setdefault("SEGREDO", "t" * 64)
os.environ["ADMIN_EMAILS"] = "dono@exemplo.com"
os.environ["INTERNO_CHAVE"] = "chave-interna-teste"
os.environ["GEMINI_API_KEY"] = "x"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import tempfile  # noqa: E402

os.environ["DADOS"] = tempfile.mkdtemp()

from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import anp  # noqa: E402
import banco  # noqa: E402
import config  # noqa: E402
import contas  # noqa: E402
import precos  # noqa: E402
import push  # noqa: E402
import servidor  # noqa: E402
from util import hoje  # noqa: E402

OK, FALHAS = 0, []


def checa(cond, nome):
    global OK
    if cond:
        OK += 1
    else:
        FALHAS.append(nome)
        print("❌", nome)


# ------------------------------------------------------------------ internet simulada
class Resp:
    def __init__(self, status=200, corpo=None, texto=None, dados=None):
        self.status_code = status
        self._c = corpo
        self.text = texto if texto is not None else (json.dumps(corpo) if corpo is not None else "")
        self._d = dados if dados is not None else self.text.encode()
        self.headers = {}
        self.encoding = "utf-8"
        self.content = self._d

    def json(self):
        return self._c if self._c is not None else json.loads(self.text)

    async def aiter_bytes(self):
        yield self._d

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


CNPJ_A = "11222333000181"
CHAVE = "24261211222333000181650010000012341000012345"
SEFAZ = """<div class="txtTopo">AUTO POSTO TESTE</div><div class="text">CNPJ: 11.222.333/0001-81</div>
<div class="text">Rua A, 10, Centro, Acu, RN</div><table><tr><td><span class="txtTit">GASOLINA COMUM</span>
<span class="Rqtd">Qtde.:20</span><span class="RUN">UN: L</span><span class="RvlUnit">Vl. Unit.: 6,190</span>
<span class="valor">123,80</span></td></tr></table><span class="totalNumb txtMax">123,80</span>
Emissão: </strong> {d}"""


class Http:
    def __init__(self):
        self.chamadas = []

    async def get(self, url, params=None, headers=None, timeout=None):
        self.chamadas.append(url)
        if "brasilapi.com.br/api/cnpj" in url:
            return Resp(200, {"cnpj": url[-14:], "razao_social": "AUTO POSTO TESTE LTDA", "nome_fantasia": "POSTO TESTE",
                              "descricao_situacao_cadastral": "ATIVA" if not url.endswith("0001") else "BAIXADA"})
        if "pwnedpasswords" in url:
            return Resp(200, texto="00000000000000000000000000000000000:0")
        if "gravatar.com/avatar/" in url:
            import hashlib
            from PIL import Image
            if url.endswith(hashlib.sha256(b"foto@exemplo.com").hexdigest()):
                b = io.BytesIO()
                Image.new("RGB", (300, 200), (200, 30, 30)).save(b, "PNG")
                return Resp(200, dados=b.getvalue(), texto="")
            return Resp(404, texto="")
        if "maps.googleapis.com" in url:
            ok = "BR 304" in params.get("address", "")
            return Resp(200, {"status": "OK", "results": [{"types": ["route"], "geometry": {"location_type": "GEOMETRIC_CENTER",
                        "location": {"lat": -5.5801, "lng": -36.9101}}}]} if ok else {"status": "ZERO_RESULTS", "results": []})
        if "overpass-api.de" in url:
            return Resp(200, {"elements": [{"type": "node", "lat": -5.6, "lon": -36.9, "tags": {"amenity": "fuel", "name": "Posto Três"}},
                                           {"type": "way", "center": {"lat": -5.59, "lon": -36.89}, "tags": {"amenity": "fuel", "brand": "Shell"}}]})
        if "nominatim.openstreetmap.org" in url:
            if "city" in params:
                return Resp(200, [{"lat": "-5.6400", "lon": "-36.8700"}])
            return Resp(200, [{"lat": "-5.5770", "lon": "-36.9140"}] if "Rua" in params.get("q", "") else [])
        if "router.project-osrm.org" in url:
            return Resp(200, {"routes": [{"distance": 70000, "duration": 3600,
                                          "geometry": {"coordinates": [[-36.91, -5.57], [-37.1, -5.3], [-37.34, -5.19]]}}]})
        return Resp(404, {})

    async def post(self, url, json=None, data=None, headers=None, timeout=None):
        self.chamadas.append(url)
        if "generativelanguage" in url:
            t = json["contents"][0]["parts"][0]["text"]
            if "placa (totem)" in t:
                return Resp(200, {"candidates": [{"content": {"parts": [{"text": '{"posto":"Teste","precos":[{"produto":"gasolina","preco":"6,29"},'
                                                                                 '{"produto":"etanol","preco":4.59},{"produto":"agua","preco":3}]}'}]}}]})
        if "turnstile" in url:
            return Resp(200, {"success": True})
        return Resp(404, {})

    def stream(self, metodo, url, **kw):
        self.chamadas.append(url)
        if "sefaz" in url:
            return Resp(200, texto=SEFAZ.replace("{d}", hoje().strftime("%d/%m/%Y")))
        return Resp(404, texto="")


# ------------------------------------------------------------------ cliente com cookies manuais (Secure em http de teste)
class Cli:
    def __init__(self, c):
        self.c, self.ck = c, {}

    def _h(self, extra=None):
        h = {"Cookie": "; ".join(f"{k}={v}" for k, v in self.ck.items())} if self.ck else {}
        h.update(extra or {})
        return h

    def _guardar(self, r):
        for v in r.headers.getall("Set-Cookie", []):
            m = re.match(r"([^=]+)=([^;]*)", v)
            if m:
                if m.group(2) in ("", '""') or "Max-Age=0" in v:
                    self.ck.pop(m.group(1), None)
                else:
                    self.ck[m.group(1)] = m.group(2)

    async def get(self, url, **kw):
        r = await self.c.get(url, headers=self._h(kw.pop("headers", None)), allow_redirects=False, **kw)
        self._guardar(r)
        dados = await r.read()
        try:
            return r.status, json.loads(dados), r
        except Exception:  # noqa: BLE001
            return r.status, dados.decode("utf-8", "replace"), r

    async def post(self, url, corpo=None, headers=None):
        h = {"X-QP": "1"} if headers is None else headers
        r = await self.c.post(url, json=corpo or {}, headers=self._h(h))
        self._guardar(r)
        try:
            return r.status, await r.json(), r
        except Exception:  # noqa: BLE001
            return r.status, await r.text(), r


async def login(cli, email, aceito=True):
    servidor._janelas.clear()
    s, j, _ = await cli.post("/api/entrar/codigo", {"email": email})
    assert s == 200, j
    cod = re.search(r"\d{6}", contas.ULTIMO_EMAIL[email]).group(0)
    return await cli.post("/api/entrar", {"email": email, "codigo": cod, "aceito": aceito})


def semear():
    linhas = [(2400208, "RN", "Açu", "ACU", "ASU", -5.58, -36.91), (2408003, "RN", "Mossoró", "MOSSORO", "MOSORO", -5.19, -37.34),
              (2408102, "RN", "Natal", "NATAL", "NATAL", -5.79, -35.21), (2405306, "RN", "Itajá", "ITAJA", "ITAJA", -5.64, -36.87)]
    banco.muitos("INSERT OR REPLACE INTO cidades VALUES (?,?,?,?,?,?,?)", linhas)
    anp._indice.clear()
    cad = ("CODIGOISIMP;AUTORIZACAO;DATAPUBLICACAO;RAZAOSOCIAL;CNPJ;ENDERECO;COMPLEMENTO;BAIRRO;CEP;UF;MUNICIPIO;BANDEIRA;DATAVINCULACAO\n"
           f"1;X;01/01/2020;AUTO POSTO TESTE LTDA;{CNPJ_A};RUA A,  10;;CENTRO;59650000;RN;ACU;VIBRA;01/01/2020\n"
           "2;X;01/01/2020;POSTO DOIS LTDA;22333444000181;BR 304,  S/N;KM 1;ZONA RURAL;59650000;RN;ASSU;BANDEIRA BRANCA;01/01/2020\n"
           "3;X;01/01/2020;POSTO TRES LTDA;33444555000181;RUA C,  5;;CENTRO;59650000;RN;ACU;IPIRANGA;01/01/2020\n"
           "4;X;01/01/2020;POSTO MOSSORO LTDA;44555666000181;AV X,  1;;CENTRO;59600000;RN;MOSSORO;RAIZEN;01/01/2020\n"
           "5;X;01/01/2020;POSTO FANTASMA;55666777000181;RUA Z,  1;;CENTRO;00000000;RN;CIDADE INEXISTENTE;;01/01/2020\n")
    linhas, sem = anp.ler_cadastro(cad)
    checa(len(linhas) == 4 and sem == 1, "cadastro ANP: casa Açu/Assú/ACU e ignora município inexistente")
    anp.gravar_cadastro(linhas)
    d0 = (hoje() - timedelta(days=5)).strftime("%d/%m/%Y")
    lev = ("Regiao - Sigla;Estado - Sigla;Municipio;Revenda;CNPJ da Revenda;Nome da Rua;Numero Rua;Complemento;Bairro;Cep;Produto;"
           "Data da Coleta;Valor de Venda;Valor de Compra;Unidade de Medida;Bandeira\n"
           f"NE;RN;ACU;POSTO TRES LTDA; 33.444.555/0001-81;RUA C;5;;CENTRO;59650-000;GASOLINA;{d0};6,39;;R$ / litro;IPIRANGA\n"
           f"NE;RN;MOSSORO;POSTO NOVO MOSSORO; 66.777.888/0001-81;RUA N;9;;CENTRO;59600-000;GASOLINA;{d0};6,09;;R$ / litro;SHELL\n"
           f"NE;RN;ACU;POSTO TRES LTDA; 33.444.555/0001-81;RUA C;5;;CENTRO;59650-000;ETANOL;{d0};99,0;;R$ / litro;IPIRANGA\n")
    dados = anp.ler_levantamento(lev, hoje() - timedelta(days=30))
    t, novos = anp.gravar_levantamento(dados)
    checa(t == 2 and novos == 1, f"levantamento ANP: preço pelo CNPJ, posto novo criado, valor absurdo ignorado ({t},{novos})")


def pid(cnpj):
    return banco.q1("SELECT id FROM postos WHERE cnpj=?", cnpj)["id"]


async def principal():
    banco.abrir(":memory:")
    semear()
    http = Http()
    app = servidor.criar_app(http, com_tarefas=False)
    async with TestClient(TestServer(app)) as c:
        a, b, z = Cli(c), Cli(c), Cli(c)

        # --- cabeçalhos de segurança
        s, txt, r = await a.get("/")
        checa(s == 200 or s == 404, "página inicial responde")
        s, j, r = await a.get("/api/publico")
        h = r.headers
        checa("default-src 'none'" in h.get("Content-Security-Policy", "") and "frame-ancestors 'none'" in h["Content-Security-Policy"],
              "CSP rígida")
        checa(h.get("X-Frame-Options") == "DENY" and "max-age" in h.get("Strict-Transport-Security", "") and h.get("Cache-Control") == "no-store",
              "cabeçalhos de segurança")
        checa(j["eu"] is None and j["exige_login"], "público sem sessão")

        # --- pesquisa exige login
        s, j, _ = await a.get("/api/cidade/2400208")
        checa(s == 400 and "Entre" in j["erro"], "pesquisa exige entrar com e-mail")

        # --- anti-CSRF
        s, j, _ = await a.post("/api/entrar/codigo", {"email": "x@exemplo.com"}, headers={})
        checa(s == 403, "escrita sem X-QP é recusada")

        # --- e-mail temporário recusado
        s, j, _ = await a.post("/api/entrar/codigo", {"email": "x@mailinator.com"})
        checa(s == 400 and "temporário" in j["erro"], "e-mail descartável recusado")

        # --- criar conta exige aceitar termos
        servidor._janelas.clear()
        s, j, _ = await a.post("/api/entrar/codigo", {"email": "ana@exemplo.com"})
        checa(s == 200 and j["novo"], "código enviado (conta nova)")
        cod = re.search(r"\d{6}", contas.ULTIMO_EMAIL["ana@exemplo.com"]).group(0)
        s, j, _ = await a.post("/api/entrar", {"email": "ana@exemplo.com", "codigo": "000000" if cod != "000000" else "111111"})
        checa(s == 400 and "errado" in j["erro"], "código errado recusado")
        s, j, _ = await a.post("/api/entrar", {"email": "ana@exemplo.com", "codigo": cod})
        checa(s == 400 and "termos" in j["erro"], "conta nova exige aceitar os termos")
        s, j, _ = await login(a, "ana@exemplo.com")
        checa(s == 200 and j["novo"] and "__Host-qp" in a.ck, "entrou: cookie __Host- de sessão")
        checa(not banco.q1("SELECT 1 FROM usuarios WHERE email_h LIKE '%ana%'") and
              "ana@exemplo.com" not in json.dumps(banco.q("SELECT * FROM usuarios")), "e-mail não fica guardado (só HMAC)")
        # código não serve duas vezes
        s, j, _ = await b.post("/api/entrar", {"email": "ana@exemplo.com", "codigo": cod, "aceito": True})
        checa(s == 400, "código usado não serve de novo")
        # tentativas demais
        servidor._janelas.clear()
        await b.post("/api/entrar/codigo", {"email": "teste5@exemplo.com"})
        for _ in range(5):
            await b.post("/api/entrar", {"email": "teste5@exemplo.com", "codigo": "999998"})
        s, j, _ = await b.post("/api/entrar", {"email": "teste5@exemplo.com", "codigo": re.search(r"\d{6}", contas.ULTIMO_EMAIL["teste5@exemplo.com"]).group(0)})
        checa(s == 400, "após 5 erros o código é invalidado")

        # --- pesquisa
        s, j, _ = await a.get("/api/cidades?q=assu")
        checa(s == 200 and j["itens"] and j["itens"][0]["nome"] == "Açu", "busca 'assu' acha Açu (fonética)")
        s, j, _ = await a.get("/api/cidades?q=moss/rn")
        checa(j["itens"][0]["nome"] == "Mossoró", "busca com UF")
        s, j, _ = await a.get("/api/perto?lat=-5.6&lng=-36.9")
        checa(j.get("nome") == "Açu", "cidade mais perto pela localização")
        s, j, _ = await a.get("/api/cidade/2400208?produto=gasolina")
        checa(s == 200 and j["total"] == 3 and not j["tem_hoje"] and "ainda não foi informado" in (j["aviso"] or ""),
              "cidade sem preço de hoje avisa a última atualização")
        checa(j["postos"][0]["fonte"] == "anp" and j["postos"][0]["preco"] == 6.39 and j["postos"][-1]["preco"] is None,
              "postos com preço primeiro; ANP como ponto de partida")
        checa(any(x["titulo"] == "Fin.AI" for x in j["banners"]), "banner do Fin.AI aparece")
        checa(j.get("referencia") and j["referencia"]["preco"] == 6.39 and "ANP em Açu" in j["referencia"]["texto"],
              "posto sem preço ganha referência da pesquisa ANP da cidade")
        s, j, _ = await a.get("/api/cidade/2405306?produto=gasolina")
        checa(s == 200 and j.get("referencia") is None or j.get("total") == 0, "cidade sem postos não tem referência")
        r0 = precos.referencia({"nome": "Itajá", "uf": "RN"}, "gasolina", {})
        checa(r0 is None, "estado com menos de 3 postos pesquisados não inventa média")

        # --- informar
        A, D, T = pid(CNPJ_A), pid("22333444000181"), pid("33444555000181")
        s, j, _ = await a.post("/api/informar", {"posto": A, "produto": "gasolina", "preco": "6,19"})
        checa(s == 200 and j["status"] == "ok", "informar preço digitado")
        s, j, _ = await a.post("/api/informar", {"posto": A, "produto": "gasolina", "preco": "6,17"})
        checa(s == 200 and "corrigido" in j["mensagem"], "autor corrige o próprio preço do dia")
        s, j, _ = await a.post("/api/informar", {"posto": A, "produto": "gasolina", "preco": "61,9"})
        checa(s == 400, "preço absurdo recusado")
        s, j, _ = await a.get("/api/cidade/2400208?produto=gasolina")
        checa(j["tem_hoje"] and j["postos"][0]["id"] == A and j["postos"][0]["selo"] == "informado por usuário" and j["aviso"] is None,
              "preço de hoje no topo, com selo")
        await login(b, "bia@exemplo.com")
        s, j, _ = await b.post("/api/informar", {"posto": A, "produto": "gasolina", "preco": "6,29"})
        checa(s == 400 and "Hoje já informaram" in j["erro"], "um preço por posto por dia (segundo recusado)")
        s, j, _ = await b.post("/api/informar", {"posto": A, "produto": "gasolina", "preco": "6,17"})
        checa(s == 200 and "confirmação" in j["mensagem"] and j["confirma"] == 1, "mesmo preço conta como confirmação")
        rep_a = banco.q1("SELECT rep FROM usuarios WHERE id=(SELECT autor FROM precos WHERE posto=? AND fonte='usuario')", A)["rep"]
        checa(rep_a >= 2, "autor ganha reputação com confirmação")
        s, j, _ = await a.get(f"/api/posto/{A}")
        g = next(x for x in j["combustiveis"] if x["produto"] == "gasolina")
        checa(g["confirma"] == 1 and g["meu"] and "confirmado por 1" in g["selo"], "página do posto mostra confirmação")
        s, j, _ = await a.post("/api/votar", {"preco": g["preco_id"], "voto": 1})
        checa(s == 400, "não confirma o próprio preço")
        # suspeito: muito fora do normal
        s, j, _ = await b.post("/api/informar", {"posto": D, "produto": "gasolina", "preco": "8,99"})
        checa(s == 200 and j["status"] == "suspeito", "preço muito fora do normal fica suspeito")
        s, j, _ = await a.get("/api/cidade/2400208?produto=gasolina")
        checa(next(x for x in j["postos"] if x["id"] == D)["preco"] is None, "suspeito não aparece")
        await a.post("/api/votar", {"preco": banco.q1("SELECT id FROM precos WHERE posto=? AND fonte='usuario'", D)["id"], "voto": 1})
        s, j, _ = await a.get("/api/cidade/2400208?produto=gasolina")
        checa(next(x for x in j["postos"] if x["id"] == D)["preco"] == 8.99, "confirmado por outra pessoa, aparece")
        # contestação esconde
        await login(z, "caio@exemplo.com")
        zid = banco.q1("SELECT id FROM precos WHERE posto=? AND fonte='usuario'", D)["id"]
        await z.post("/api/votar", {"preco": zid, "voto": -1})
        cli4 = Cli(c)
        await login(cli4, "davi@exemplo.com")
        await cli4.post("/api/votar", {"preco": zid, "voto": -1})
        cli5 = Cli(c)
        await login(cli5, "eva@exemplo.com")
        r5 = await cli5.post("/api/votar", {"preco": zid, "voto": -1})
        checa(r5[1]["status"] == "contestado", "contestado por mais gente: some da lista")

        # --- nota fiscal (NFC-e)
        s, j, _ = await b.post("/api/nota", {"url": "https://evil.com/nfce?p=" + CHAVE})
        checa(s == 400 and "Sefaz" in j["erro"], "link de nota fora de .gov.br recusado")
        s, j, _ = await z.post("/api/nota", {"url": f"https://www.sefaz.rn.gov.br/nfce?p={CHAVE}|2|1"})
        checa(s == 200 and j["posto"]["id"] == A and j["itens"][0]["preco"] == 6.19 and "nota" in j["itens"][0]["mensagem"],
              f"nota: posto pelo CNPJ da chave, substitui o digitado ({j})")
        s, j, _ = await a.get(f"/api/posto/{A}")
        g = next(x for x in j["combustiveis"] if x["produto"] == "gasolina")
        checa(g["preco"] == 6.19 and g["selo"].startswith("comprovado por nota"), "selo comprovado por nota")
        s, j, _ = await b.post("/api/nota", {"url": f"https://www.sefaz.rn.gov.br/nfce?p={CHAVE}|2|1"})
        checa(s == 400 and "já foi usada" in j["erro"], "a mesma nota não conta duas vezes")
        s, j, _ = await b.post("/api/nota", {"img": "data:image/png;base64," + "A" * 200})
        checa(s == 400, "foto sem QR recusada")

        # --- foto da placa (galeria ou câmera; a mesma foto não publica duas vezes)
        from PIL import Image as _Img, ImageDraw as _Dr

        def placa_img(sem=1, w=640, h=480):
            im = _Img.new("RGB", (w, h), (20, 40, 80))
            d = _Dr.Draw(im)
            for k in range(6):
                d.rectangle([40 + k * 90, 60 + (k * 37 * sem) % 200, 100 + k * 90, 400], fill=(240, 200 - k * 25, 40 * sem % 255))
            bb = io.BytesIO()
            im.save(bb, "JPEG", quality=90)
            return "data:image/jpeg;base64," + base64.b64encode(bb.getvalue()).decode()
        foto1 = placa_img(1)
        s, j, _ = await b.post("/api/placa", {"img": foto1, "original": "a" * 64})
        checa(s == 200 and [p["produto"] for p in j["precos"]] == ["gasolina", "etanol"] and j["precos"][0]["preco"] == 6.29 and j.get("foto_id"),
              "placa: lê só combustíveis válidos e devolve o código da foto")
        fid = j.get("foto_id")
        s, j, _ = await b.post("/api/informar", {"posto": T, "produto": "etanol", "preco": 4.59, "origem": "foto"})
        checa(s == 400, "preço 'da foto' sem foto lida é recusado")
        s, j, _ = await b.post("/api/placa", {"img": foto1, "original": "a" * 64})
        checa(s == 200, "foto lida mas ainda não publicada pode ser lida de novo")
        fid = j.get("foto_id")
        s, j, _ = await b.post("/api/informar", {"posto": T, "produto": "etanol", "preco": 4.59, "origem": "foto", "foto_id": fid})
        checa(s == 200, "publica o preço lido da foto")
        s, j, _ = await z.post("/api/placa", {"img": foto1, "original": "a" * 64})
        checa(s == 400 and "já foi usada" in j["erro"], "a mesma foto (mesmo arquivo) não é aceita de novo, nem por outra pessoa")
        menor = _Img.open(io.BytesIO(base64.b64decode(foto1.split(",")[1]))).resize((320, 240))
        bb = io.BytesIO()
        menor.save(bb, "JPEG", quality=60)
        s, j, _ = await z.post("/api/placa", {"img": "data:image/jpeg;base64," + base64.b64encode(bb.getvalue()).decode(), "original": "b" * 64})
        checa(s == 400 and "já foi usada" in j["erro"], "a mesma foto reduzida ou recomprimida também é reconhecida")
        s, j, _ = await z.post("/api/placa", {"img": placa_img(3), "original": "c" * 64})
        checa(s == 200, "foto diferente é aceita")
        grande = placa_img(5, 2400, 1800)
        grande = grande + "=" * 0
        s, j, _ = await b.post("/api/placa", {"img": grande, "original": "d" * 64, "x": "y" * 900_000})
        checa(s != 400 or "Dados inválidos" not in j.get("erro", ""), "corpo grande (mais de 1 MB) chega inteiro, sem 'Dados inválidos'")
        s, j, _ = await b.post("/api/placa", {"img": "x", "x": "y" * 2_300_000})
        checa(s == 413, "corpo acima do limite: 'grande demais'")
        s, j, _ = await b.post("/api/placa", {"img": "nada"})
        checa(s == 400, "imagem inválida recusada")

        # --- avaliação, favorito, alerta, push
        s, j, _ = await a.post("/api/avaliar", {"posto": A, "nota": 5, "atendimento": 4, "banheiro": 9})
        checa(s == 400, "nota fora de 1-5 recusada")
        await a.post("/api/avaliar", {"posto": A, "nota": 5, "atendimento": 4})
        await b.post("/api/avaliar", {"posto": A, "nota": 3})
        s, j, _ = await a.get(f"/api/posto/{A}")
        checa(j["avaliacao"]["n"] == 2 and j["avaliacao"]["nota"] == 4.0 and j["minha_avaliacao"]["nota"] == 5, "avaliação média do posto")
        await a.post("/api/favorito", {"posto": A, "ligar": True})
        s, j, _ = await a.get("/api/meus")
        checa(len(j["favoritos"]) == 1 and j["favoritos"][0]["preco"] == 6.19, "favoritos com preço")
        s, j, _ = await a.post("/api/alerta", {"cidade": 2400208, "produto": "gasolina", "limite": "6,50"})
        checa(s == 200, "alerta criado")
        await a.post("/api/push", {"endpoint": "https://fcm.googleapis.com/fcm/send/abcdefghijk", "keys": {"p256dh": "x", "auth": "y"}})
        push.ENVIADOS.clear()
        n = push.verificar_alertas()
        checa(n == 1 and "6,19" in push.ENVIADOS[0][2], "alerta de preço enviado")
        checa(push.verificar_alertas() == 0, "alerta só 1x por dia")

        # --- rota
        s, j, _ = await a.post("/api/rota", {"origem": {"ibge": 2400208}, "destino": {"ibge": 2408003}, "produto": "gasolina"})
        checa(s == 200 and j["km"] == 70.0 and any(p["cidade"] == "Açu" for p in j["paradas"]), "rota com o mais barato de cada cidade")

        # --- portal do posto
        p = Cli(c)
        cad = {"cnpj": "11.222.333/0001-81", "responsavel": "João da Silva", "email": "posto@exemplo.com", "telefone": "(84) 99999-0000",
               "senha": "Combustivel#2026x", "aceito": True}
        s, j, _ = await p.post("/api/portal/cadastro", {**cad, "cnpj": "11.222.333/0001-82"})
        checa(s == 400 and "CNPJ inválido" in j["erro"], "CNPJ com dígito errado recusado")
        s, j, _ = await p.post("/api/portal/cadastro", {**cad, "cnpj": "11.444.777/0001-61"})
        checa(s == 400 and "ANP" in j["erro"], "CNPJ fora do cadastro da ANP recusado")
        s, j, _ = await p.post("/api/portal/cadastro", {**cad, "senha": "12345678"})
        checa(s == 400 and "senha" in j["erro"].lower(), "senha fraca recusada")
        s, j, _ = await p.post("/api/portal/cadastro", cad)
        checa(s == 200 and "análise" not in j.get("erro", "") and j.get("ok"), "cadastro do posto enviado")
        checa(any("novo posto" in v or "pediu cadastro" in v for v in contas.ULTIMO_EMAIL.values()), "administrador avisado por e-mail")
        s, j, _ = await p.post("/api/portal/entrar", {"email": "posto@exemplo.com", "senha": cad["senha"]})
        checa(s == 400 and "análise" in j["erro"], "posto pendente não entra")
        senha_bd = banco.q1("SELECT senha_h FROM contas_posto")["senha_h"]
        checa(cad["senha"].encode() not in senha_bd, "senha guardada com hash")

        # admin
        adm = Cli(c)
        await login(adm, "dono@exemplo.com")
        s, j, _ = await a.get("/api/admin/resumo")
        checa(s == 401, "pessoa comum não abre o admin")
        s, j, _ = await a.get("/api/admin/estado")
        checa(s == 400, "pessoa comum não é admin")
        s, j, _ = await adm.get("/api/admin/estado")
        checa(j["configurado"] is False, "admin ainda sem autenticador")
        s, j, _ = await adm.post("/api/admin/entrar", {})
        seg = j["segredo"]
        checa(j["qr"].startswith("data:image/svg+xml"), "admin: QR do autenticador")
        s, j, _ = await adm.post("/api/admin/entrar", {"codigo": contas.totp_codigo(seg, int(time.time() // 30)), "lembrar": True})
        checa(s == 200 and "__Host-qpa" in adm.ck and "__Host-qpad" in adm.ck, "admin entrou com o código do autenticador (aparelho lembrado)")
        s, j, _ = await adm.post("/api/admin/entrar", {"codigo": contas.totp_codigo(seg, int(time.time() // 30))})
        checa(s == 400, "o mesmo código do autenticador não serve duas vezes")
        s, j, _ = await adm.get("/api/admin/resumo")
        checa(s == 200 and j["pendentes"] == 1 and j["contas"][0]["cnpj"] == CNPJ_A, "admin vê o posto pendente")
        s, j, _ = await adm.post("/api/admin/conta", {"id": j["contas"][0]["id"], "acao": "aprovar"})
        checa(s == 200, "admin aprova o posto")
        checa(banco.q1("SELECT conta FROM postos WHERE id=?", A)["conta"], "posto marcado como verificado")
        banco.ex("DELETE FROM sessoes WHERE tipo='a'")  # painel fechou (30 min parado)
        s, j, _ = await adm.get("/api/admin/estado")
        checa(s == 200 and j["dentro"] and j["lembrado"], "aparelho lembrado: volta ao painel sem pedir o código")
        s, j, _ = await adm.get("/api/admin/resumo")
        checa(s == 200, "painel abre direto no aparelho lembrado")
        s, j, _ = await a.get("/api/admin/estado")
        checa(s == 400, "aparelho lembrado não vale para outra conta")
        s, j, _ = await adm.post("/api/admin/esquecer", {})
        banco.ex("DELETE FROM sessoes WHERE tipo='a'")
        s, j, _ = await adm.get("/api/admin/estado")
        checa(s == 200 and not j["dentro"] and not j["lembrado"], "esquecer o aparelho: volta a pedir o código")
        s, j, _ = await adm.post("/api/admin/entrar", {"codigo": contas.totp_codigo(seg, int(time.time() // 30) + 1)})
        checa(s == 200, "admin entra de novo com o código")

        # --- anuncie aqui + contador de acessos
        import config as _cf
        _cf.CONTATO = "contato@teste.com"
        s, j, _ = await a.post("/api/anuncie", {"nome": "Zé", "contato": "abc"})
        checa(s == 400, "anuncie: contato inválido recusado")
        s, j, _ = await a.post("/api/anuncie", {"nome": "Zé do Posto", "empresa": "Posto Sol", "tipo": "posto", "cidade": "Assú/RN",
                                                "contato": "(84) 99999-1234", "mensagem": "Quero destaque"})
        checa(s == 200 and "Recebemos" in j["mensagem"] and "Posto Sol" in contas.ULTIMO_EMAIL.get("contato@teste.com", ""),
              "anuncie: pedido guardado e enviado por e-mail ao contato do site")
        s, j, _ = await adm.get("/api/admin/anuncie")
        checa(s == 200 and j["itens"][0]["empresa"] == "Posto Sol", "admin vê os pedidos de anúncio")
        s, j, _ = await adm.post("/api/admin/anuncie/status", {"id": j["itens"][0]["id"], "status": "respondido"})
        checa(banco.q1("SELECT status FROM anuncie")["status"] == "respondido", "admin marca o pedido como respondido")
        s, j, _ = await a.get("/api/admin/anuncie")
        checa(s in (401, 403), "pedidos de anúncio só para o admin")
        _cf.CONTATO = ""
        servidor._visitantes["dia"] = ""
        nav = {"User-Agent": "Mozilla/5.0 (Android) Chrome/140"}
        for _ in range(3):
            await a.get("/", headers=nav)
        await a.get("/", headers={"User-Agent": "Mozilla/5.0 (Windows) Firefox/140"})
        await a.get("/", headers={"User-Agent": "WhatsApp/2.24"})
        await a.get("/app.js", headers=nav)
        s, j, _ = await adm.get("/api/admin/acessos")
        checa(s == 200 and j["hoje"]["acessos"] == 4 and j["hoje"]["visitantes"] == 2 and len(j["dias"]) == 30,
              f"contador: 4 aberturas de 2 aparelhos; prévia do WhatsApp e arquivos não contam ({j.get('hoje')})")
        servidor._visitas_pub["ts"] = 0
        s, j, _ = await a.get("/api/publico")
        checa(j.get("visitas") is None, "contador público escondido enquanto o número é baixo")
        _cf.CONTADOR_MINIMO, servidor._visitas_pub["ts"] = 2, 0
        s, j, _ = await a.get("/api/publico")
        checa(j.get("visitas") == 2, "contador público aparece ao passar o mínimo")
        _cf.CONTADOR_MINIMO = 300

        # portal: entrar + ativar duas etapas
        s, j, _ = await p.post("/api/portal/entrar", {"email": "posto@exemplo.com", "senha": "errada-123456"})
        checa(s == 400 and "errados" in j["erro"], "senha errada")
        s, j, _ = await p.post("/api/portal/entrar", {"email": "posto@exemplo.com", "senha": cad["senha"]})
        checa(s == 200 and j["precisa_ativar"], "posto entra e precisa ativar as duas etapas")
        s, j, _ = await p.post("/api/portal/precos", {"itens": [{"produto": "gasolina", "preco": 6.09}]})
        checa(s == 403, "sem duas etapas não altera preço")
        s, j, _ = await p.post("/api/portal/totp/iniciar", {})
        seg_p = j["segredo"]
        checa("totp" in banco.q1("SELECT totp FROM contas_posto")["totp"] or banco.q1("SELECT totp FROM contas_posto")["totp"].startswith("pend:"),
              "segredo do autenticador guardado cifrado")
        checa(seg_p not in banco.q1("SELECT totp FROM contas_posto")["totp"], "segredo não fica em texto puro")
        s, j, _ = await p.post("/api/portal/totp/ativar", {"codigo": contas.totp_codigo(seg_p, int(time.time() // 30))})
        checa(s == 200, "duas etapas ativadas")
        s, j, _ = await p.post("/api/portal/precos", {"itens": [{"produto": "gasolina", "preco": 6.09}, {"produto": "etanol", "preco": "4,49"}]})
        checa(s == 200 and "2 preço" in j["mensagem"], "posto informa os preços do dia")
        s, j, _ = await a.get("/api/cidade/2400208?produto=gasolina")
        top = j["postos"][0]
        checa(top["id"] == A and top["preco"] == 6.09 and top["selo"] == "informado pelo posto" and top["verificado"],
              "preço do posto vale sobre o das pessoas no mesmo dia")
        s, j, _ = await p.get("/api/portal")
        checa(s == 200 and j["estatisticas"]["aparicao"] >= 1 and j["precos"][0]["meu"] == 6.09, "painel do posto com estatísticas")
        s, j, _ = await p.post("/api/portal/dados", {"fantasia": "Posto Teste", "servicos": ["pix", "hacker"], "lat": 10, "lng": 10})
        checa(s == 400 and "longe" in j["erro"], "pino do mapa longe da cidade recusado")
        s, j, _ = await p.post("/api/portal/dados", {"fantasia": "Posto Teste <b>", "servicos": ["pix", "hacker"], "lat": -5.581, "lng": -36.912})
        pp = banco.q1("SELECT fantasia, servicos, geo FROM postos WHERE id=?", A)
        checa(s == 200 and pp["servicos"] == "pix" and "<" not in pp["fantasia"] and pp["geo"] == "posto", "dados do posto salvos e limpos")
        # segunda entrada exige código
        p2 = Cli(c)
        s, j, _ = await p2.post("/api/portal/entrar", {"email": "posto@exemplo.com", "senha": cad["senha"]})
        checa(j.get("precisa_codigo"), "depois de ativar, entrar pede o código")
        time.sleep(0)
        s, j, _ = await p2.post("/api/portal/entrar", {"email": "posto@exemplo.com", "senha": cad["senha"], "codigo": "000000"})
        checa(s == 400, "código do autenticador errado recusado")

        # --- anúncios
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (1600, 500), (10, 120, 90)).save(buf, "PNG")
        img = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
        s, j, _ = await adm.post("/api/admin/anuncio", {"tipo": "banner", "titulo": "Oficina Boa", "texto": "Revisão", "link": "javascript:alert(1)", "imagem": img})
        checa(s == 400, "link de anúncio sem https recusado")
        s, j, _ = await adm.post("/api/admin/anuncio", {"tipo": "banner", "titulo": "Oficina Boa", "texto": "Revisão", "link": "https://oficina.com.br", "imagem": img, "uf": "RN"})
        checa(s == 200, "banner criado")
        aid = j["id"]
        s, j, _ = await adm.post("/api/admin/anuncio", {"tipo": "destaque", "posto": T, "titulo": "Posto Três", "cidade": 2400208})
        checa(s == 200, "destaque do posto criado")
        s, j, _ = await a.get("/api/cidade/2400208?produto=gasolina")
        checa(any(x["titulo"] == "Oficina Boa" and x["imagem"].startswith("/img/a/") for x in j["banners"]), "banner aparece com imagem")
        checa(j["patrocinados"] and j["patrocinados"][0]["id"] == T and j["postos"][0]["id"] == A,
              "destaque fica no bloco patrocinado e não muda a ordem dos preços")
        s, _, r = await a.get(f"/r/{aid}")
        checa(s == 302 and r.headers["Location"] == "https://oficina.com.br", "clique no anúncio leva ao link cadastrado")
        nome = banco.q1("SELECT imagem FROM anuncios WHERE id=?", aid)["imagem"]
        s, _, r = await a.get(f"/img/a/{nome}")
        checa(s == 200 and r.headers["Content-Type"] == "image/webp", "imagem regravada em WEBP")
        im = Image.open(os.path.join(os.environ["DADOS"], "anuncios", nome))
        checa(im.size[0] <= 1200, "imagem reduzida")
        s, _, _ = await a.get("/img/a/..%2f..%2fqp.db")
        checa(s == 404, "caminho de imagem malicioso recusado")
        s, j, _ = await adm.get("/api/admin/anuncios")
        checa(any(x["id"] == aid and x["cliques"] == 1 for x in j["itens"]), "admin vê vistas e cliques")
        # anúncio de marca com logo, cidade pelo nome (era o erro "invalid literal for int()")
        buf = io.BytesIO()
        Image.new("RGBA", (800, 800), (200, 30, 30, 255)).save(buf, "PNG")
        logo = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
        s, j, _ = await adm.post("/api/admin/anuncio", {"tipo": "banner", "titulo": "Arte do Sabor", "uf": "RN", "cidade": "Açu",
                                                       "link": "https://api.whatsapp.com/message/N4UDDVQV56HRG1?autoload=1&app_absent=0", "imagem": logo})
        checa(s == 200, f"anúncio de marca: cidade pelo nome e link do WhatsApp aceitos ({j})")
        ad = banco.q1("SELECT * FROM anuncios WHERE titulo='Arte do Sabor'")
        checa(ad["cidade"] == 2400208 and ad["formato"] == "logo", "cidade resolvida pelo nome; imagem quadrada vira logo")
        s, j, _ = await adm.post("/api/admin/anuncio", {"tipo": "banner", "titulo": "X", "uf": "RN", "cidade": "Cidade Que Não Existe"})
        checa(s == 400 and "não encontrada" in j["erro"], "cidade inexistente: mensagem clara")
        s, j, _ = await adm.post("/api/admin/anuncio", {"tipo": "banner", "titulo": "X", "cidade": "Açu"})
        checa(s == 400 and "UF" in j["erro"], "cidade pelo nome sem UF: pede a UF")
        viu = False
        for _ in range(30):  # disputa o mesmo lugar com outro anúncio: o peso sorteia
            s, j, _ = await a.get("/api/anuncios?cidade=2400208&tela=posto")
            viu = viu or any(x["titulo"] == "Arte do Sabor" and x["formato"] == "logo" for x in j["itens"])
        checa(s == 200 and viu, "anúncios de marca para as outras telas")
        ad_id = banco.q1("SELECT id FROM anuncios WHERE titulo='Arte do Sabor'")["id"]
        s, j, _ = await adm.post("/api/admin/anuncio", {"id": ad_id, "tipo": "banner", "titulo": "Arte do Sabor", "uf": "RN", "cidade": 2400208,
                                                       "lado": "direita", "ordem": 1, "telas": "lista,ranking"})
        checa(s == 200, "posição e telas do anúncio salvas")
        s, j, _ = await a.get("/api/cidade/2400208?produto=todos")
        arte = [x for x in j["banners"] if x["titulo"] == "Arte do Sabor"]
        checa(arte and arte[0]["lado"] == "direita" and arte[0]["ordem"] == 1 and j["banners"][0]["titulo"] == "Arte do Sabor",
              "lista traz o lado escolhido e respeita a ordem (1 = primeiro)")
        s, j, _ = await a.get("/api/anuncios?cidade=2400208&tela=posto")
        checa(all(x["titulo"] != "Arte do Sabor" for x in j["itens"]), "anúncio não aparece na tela que foi desmarcada")
        await adm.post("/api/admin/anuncio", {"tipo": "banner", "titulo": "Concorrente", "uf": "RN", "cidade": 2400208, "ordem": 2, "peso": 1})
        s, j, _ = await a.get("/api/cidade/2400208?produto=todos")
        tit = [x["titulo"] for x in j["banners"]]
        checa({"Arte do Sabor", "Concorrente", "Oficina Boa"} <= set(tit) and tit.index("Arte do Sabor") < tit.index("Concorrente"),
              f"todos os anúncios da cidade aparecem, na ordem do painel ({tit})")
        checa(all(x["lado"] in ("auto", "esquerda", "direita") for x in j["banners"]), "cada anúncio diz o lado no computador")
        s, j, _ = await a.get("/api/anuncios")
        checa(s == 200 and all(x["titulo"] != "Arte do Sabor" for x in j["itens"]), "sem cidade: só anúncios do Brasil (ou o do Fin.AI)")
        s, j, _ = await a.get("/api/cidade/2400208?produto=todos")
        checa(any(x["id"] == T and x.get("destaque") for x in j["postos"]) and j["patrocinados"][0]["id"] == T,
              "posto assinante fica no bloco Patrocinado e marcado na lista/mapa")
        dest = banco.q1("SELECT cidade, uf FROM anuncios WHERE tipo='destaque'")
        checa(dest["cidade"] == 2400208 and dest["uf"] == "RN", "destaque usa a cidade do próprio posto")

        # --- convites para os postos
        planilha = ("cidade;posto;razao_social;bandeira;endereco;bairro;cnpj;situacao;email;telefone_1;telefone_2;provavel_contador;consultado\n"
                    "Açu;Posto Dois;POSTO DOIS LTDA;;BR 304;;22333444000181;ATIVA;dono@postodois.com.br;8433310000;84999990000;;sim\n"
                    "Açu;Posto Tres;POSTO TRES LTDA;;RUA C;;33444555000181;ATIVA;contabil@escritorio.com;8433320000;;sim;sim\n"
                    "X;Fantasma;X;;;;99999999000199;ATIVA;;;;;\n")
        s, j, _ = await a.post("/api/admin/convites/importar", {"csv": planilha})
        checa(s in (401, 403), "importar convites só para o admin")
        s, j, _ = await adm.post("/api/admin/convites/importar", {"csv": planilha})
        checa(s == 200 and "2 postos novos" in j["mensagem"] and "1 CNPJ" in j["mensagem"], f"planilha de contatos importada ({j})")
        s, j, _ = await adm.get("/api/admin/convites?uf=RN&sem_contador=1")
        dois = [x for x in j["itens"] if x["cnpj"] == "22333444000181"]
        checa(s == 200 and dois and all(x["cnpj"] != "33444555000181" for x in j["itens"]), "filtro esconde contato de contador")
        checa(dois and dois[0]["telefone"] == "84999990000" and dois[0]["whats"], "prefere o celular (WhatsApp) ao fixo")
        tok = dois[0]["link"].rsplit("/", 1)[1]
        await adm.post("/api/admin/convites/marcar", {"posto": dois[0]["posto"], "status": "convidado", "canal": "whatsapp"})
        s, _, r = await a.get(f"/c/{tok}")
        checa(s == 302 and r.headers["Location"] == f"/#/portal/cadastro/{tok}", "link do convite leva ao cadastro do portal")
        s, j, _ = await a.get(f"/api/convite?t={tok}")
        checa(s == 200 and j["cnpj"] == "22333444000181", "cadastro recebe o CNPJ do convite")
        checa(banco.q1("SELECT status FROM convites WHERE token=?", tok)["status"] == "abriu", "convite marcado como aberto")
        import convites as _cv
        _cv.cadastrou(dois[0]["posto"])
        checa(banco.q1("SELECT status FROM convites WHERE token=?", tok)["status"] == "cadastrou", "cadastro do posto fecha o convite")
        s, txt, _ = await a.get(f"/c/{tok}/sair")
        checa(s == 200 and "não vai mais receber" in txt and banco.q1("SELECT status FROM convites WHERE token=?", tok)["status"] == "sair",
              "link de sair funciona")
        s, _, r = await a.get("/p/33444555000181")
        checa(s == 302 and "/#/portal/cadastro/" in r.headers["Location"], "link pelo CNPJ (e-mail automático) leva ao cadastro")
        s, _, r = await a.get(f"/p/{CNPJ_A}")
        checa(s == 302 and banco.q1("SELECT status FROM convites WHERE posto=?", pid(CNPJ_A))["status"] == "abriu",
              "posto sem convite importado: o link pelo CNPJ cria o convite e marca como aberto")
        s, j, _ = await adm.get(f"/api/admin/convites/carta?posto={dois[0]['posto']}")
        checa(s == 200 and j["qr"].startswith("data:image/svg+xml") and j["link"].endswith(tok), "carta com QR do convite")

        # --- moderação
        s, j, _ = await adm.get("/api/admin/precos")
        checa(s == 200 and j["itens"], "admin lista preços recentes")
        s, j, _ = await adm.post("/api/admin/preco", {"bloquear_autor": banco.q1("SELECT id FROM usuarios WHERE email_h=?", __import__("util").email_h("eva@exemplo.com"))["id"]})
        checa(s == 200, "admin bloqueia usuário")
        s, j, _ = await cli5.get("/api/meus")
        checa(s in (401, 403), "usuário bloqueado perde o acesso")

        # --- integração Fin.AI
        s, j, _ = await a.get("/api/interno/cidade?uf=RN&cidade=Assú&produto=gasolina")
        checa(s == 401, "API interna exige chave")
        s, j, _ = await a.get("/api/interno/cidade?uf=RN&cidade=Assú&produto=gasolina", headers={"X-Chave": "chave-interna-teste"})
        checa(s == 200 and j["postos"][0]["preco"] == 6.09, "API interna devolve os preços da cidade para o Fin.AI")

        # --- LGPD
        s, j, _ = await a.get("/api/eu/dados")
        print(s, str(j)[:300]) if s != 200 else None
        checa(s == 200 and j["avaliacoes"] and j["favoritos"] and "ana@" not in json.dumps(j), "baixar meus dados")
        uid_a = banco.q1("SELECT autor FROM precos WHERE fonte='usuario' AND posto=? AND produto='etanol'", T) or {}
        s, j, _ = await b.post("/api/eu/apagar", {"confirmar": "sim"})
        checa(s == 400, "apagar conta exige digitar APAGAR")
        s, j, _ = await b.post("/api/eu/apagar", {"confirmar": "APAGAR"})
        checa(s == 200 and "__Host-qp" not in b.ck, "conta apagada e sessão encerrada")
        checa(banco.q1("SELECT autor FROM precos WHERE posto=? AND produto='etanol' AND fonte='usuario'", T)["autor"] is None,
              "preços ficam no site sem ligação com a pessoa")
        s, j, _ = await a.get("/termos")
        checa(s == 200 and "pessoa física" in j, "página de termos")
        s, j, _ = await a.get("/privacidade")
        checa("LGPD" in j and "hash" in j, "política de privacidade")

        # --- mapa: localização dos postos sem a chave da HeiGIT (Nominatim)
        import geo
        geo._fila_geo.clear()
        banco.ex("UPDATE postos SET geo='', lat=NULL, lng=NULL WHERE cidade=2400208")
        geo.pedir_cidade(2400208)
        await geo.trabalhar_geo(http)
        g = {r["cnpj"]: (r["geo"], r["lat"]) for r in banco.q("SELECT cnpj, geo, lat FROM postos WHERE cidade=2400208")}
        checa(g[CNPJ_A][0] == "nom" and g[CNPJ_A][1] == -5.577, f"sem chave HeiGIT: endereço vira coordenada pelo Nominatim ({g})")
        checa(g["33444555000181"] == ("osm", -5.6), f"posto achado no OpenStreetMap pelo nome ({g})")
        checa(g["22333444000181"][0] == "aprox" and g["22333444000181"][1] is not None, f"sem endereço achado: ponto aproximado na cidade ({g})")
        checa(geo._sem_numero("Avenida Luiz Gonzaga, 464") == "Avenida Luiz Gonzaga", "endereço sem o número para tentar só a rua")
        banco.ex("UPDATE postos SET geo='falhou:nom', lat=NULL WHERE cnpj=?", CNPJ_A)
        geo.pedir_cidade(2400208)
        await geo.trabalhar_geo(http)
        checa(banco.q1("SELECT geo FROM postos WHERE cnpj=?", CNPJ_A)["geo"] == "nom", "o que falhou em versão antiga é tentado de novo")
        banco.ex("UPDATE cidades SET lat=NULL, lng=NULL WHERE ibge=2405306")
        banco.ex("INSERT INTO postos (cnpj, razao, endereco, cidade, geo, ativo) VALUES ('99888777000181', 'POSTO ITAJA', 'RUA Q, 9', 2405306, 'falhou', 1)")
        geo.pedir_cidade(2405306)
        await geo.trabalhar_geo(http)
        ci = banco.q1("SELECT lat FROM cidades WHERE ibge=2405306")
        pi = banco.q1("SELECT geo, lat FROM postos WHERE cnpj='99888777000181'")
        checa(ci["lat"] == -5.64 and pi["lat"] is not None and pi["geo"] != "falhou",
              f"cidade sem coordenada: acha o centro dela e localiza os postos ({ci}, {pi})")
        import config as _cfg
        _cfg.GOOGLE_GEO_CHAVE = "gkey"
        try:
            geo.pedir_cidade(2400208)
            await geo.trabalhar_geo(http)
            g = {r["cnpj"]: (r["geo"], r["lat"]) for r in banco.q("SELECT cnpj, geo, lat FROM postos WHERE cidade=2400208")}
            checa(g["22333444000181"] == ("google", -5.5801), f"com a chave do Google, o aproximado é refeito pelo endereço ({g})")
        finally:
            _cfg.GOOGLE_GEO_CHAVE = ""
        s, j, _ = await a.get("/api/cidade/2400208?produto=gnv")
        checa(any(x["lat"] and x["preco"] is None for x in j["postos"]), "posto sem preço vem com localização para o mapa")
        s, j, _ = await a.get("/api/cidade/2400208?produto=todos")
        prods = [r["produto"] for r in j["produtos"]]
        checa(s == 200 and prods[:5] == ["gasolina", "aditivada", "etanol", "diesel_s10", "diesel"] and "gnv" not in prods,
              f"lista única: todos os combustíveis no cartão, GNV só se houver ({prods})")
        p0 = j["postos"][0]
        checa(set(p0["combustiveis"]) == set(prods) and p0["combustiveis"]["gasolina"] and "dia" in p0["combustiveis"]["gasolina"]
              and any(v is None for x in j["postos"] for v in x["combustiveis"].values()),
              "cada posto traz preço e data por combustível; o que falta vem vazio (não informado)")
        checa(len(j["postos"]) == j["total"] and all("geo_aprox" in x for x in j["postos"]), "todos os postos da cidade aparecem, com o tipo de localização")

        # --- ranking
        s, j, _ = await z.get("/api/ranking?periodo=mes&escopo=brasil")
        checa(s == 200 and j["lista"] and j["lista"][0]["pontos"] > 0 and j["eu"], f"ranking do mês com pontos ({str(j)[:200]})")
        s, j, _ = await z.post("/api/eu/apelido", {"apelido": "Caçador de Assú", "oculto": False})
        checa(s == 200, "apelido salvo")
        s, j, _ = await a.post("/api/eu/apelido", {"apelido": "caçador de assú"})
        checa(s == 400 and "uso" in j["erro"], "apelido repetido recusado")
        s, j, _ = await a.post("/api/eu/apelido", {"apelido": "www.spam.com"})
        checa(s == 400, "apelido com link recusado")
        s, j, _ = await z.get("/api/ranking?periodo=geral&escopo=cidade&ref=2400208")
        me = j["eu"]
        checa(me and me["nome"] == "Caçador de Assú" and "estrelas" in me, "ranking da cidade mostra o apelido e as estrelas")
        s, j, _ = await a.get("/api/ranking?periodo=semana&escopo=uf&ref=RN")
        checa(s == 200, "ranking da semana no estado")
        await z.post("/api/eu/apelido", {"apelido": "Caçador de Assú", "oculto": True})
        s, j, _ = await a.get("/api/ranking?periodo=geral")
        checa(all(x["nome"] != "Caçador de Assú" for x in j["lista"]), "quem escolhe não aparecer fica como Anônimo")
        s, j, _ = await z.get("/api/meus")
        checa(j["ranking"]["pontos"] > 0 and j["ranking"]["oculto"], "minha conta mostra pontos e nível")
        s, j, _ = await a.get("/api/ranking?periodo=ano")
        checa(s == 400, "período inválido recusado")
        # pesquisa antiga da ANP continua valendo, com a data; cidade sem preço mostra a média do estado
        old = (hoje() - timedelta(days=200)).isoformat()
        banco.ex("INSERT INTO precos (posto, produto, preco, dia, fonte, origem, criado) VALUES (?,?,?,?,?,?,?)",
                 pid("44555666000181"), "diesel", 5.99, old, "anp", "anp", time.time())
        s, j, _ = await a.get("/api/cidade/2408003?produto=diesel")
        x = next(p for p in j["postos"] if p["preco"])
        checa(x["preco"] == 5.99 and x["dia"] == old and x["fonte"] == "anp", "último preço da pesquisa da ANP (meses atrás) aparece com a data")
        s, j, _ = await a.get("/api/cidade/2405306?produto=gasolina")
        checa(j["com_preco"] == 0 and j["media_estado"], f"cidade sem preço mostra a média do estado ({j.get('media_estado')})")

        # --- foto do perfil
        fz = Cli(c)
        await login(fz, "foto@exemplo.com")
        await asyncio.sleep(0.2)
        s, j, _ = await fz.get("/api/meus")
        fu = j["ranking"]["foto"]
        checa(fu.startswith("/f/"), f"foto do Gravatar trazida no primeiro login ({fu})")
        s, _, r = await fz.get(fu)
        from PIL import Image as _I
        im = _I.open(io.BytesIO(await r.read())) if s == 200 else None
        checa(s == 200 and r.headers["Content-Type"] == "image/webp" and im and im.size == (256, 256), "foto quadrada 256 px em WEBP")
        s, j, _ = await a.get("/api/meus")
        checa(j["ranking"]["foto"] == "", "quem não tem Gravatar fica sem foto")
        b2 = io.BytesIO()
        _I.new("RGB", (800, 600), (0, 90, 200)).save(b2, "JPEG")
        s, j, _ = await a.post("/api/eu/foto", {"img": "data:image/jpeg;base64," + base64.b64encode(b2.getvalue()).decode()})
        checa(s == 200 and j["foto"].startswith("/f/"), "envio de foto pelo usuário")
        s, j, _ = await a.post("/api/eu/foto", {"img": "data:image/png;base64," + "A" * 200})
        checa(s == 400, "arquivo que não é imagem recusado")
        s, j, _ = await z.get("/api/ranking?periodo=geral")
        checa(all("foto" in x for x in j["lista"]), "ranking traz a foto")
        s, j, _ = await a.post("/api/eu/foto", {"apagar": True})
        checa(s == 200 and j["foto"] == "", "remover foto")
        s, _, _ = await a.get("/f/123%2F..%2Fqp.webp")
        checa(s == 404, "caminho de foto malicioso recusado")

        # --- aparelhos conectados
        a2 = Cli(c)
        await login(a2, "ana@exemplo.com")
        s, j, _ = await a.get("/api/eu/aparelhos")
        checa(s == 200 and len(j["itens"]) == 2 and sum(x["atual"] for x in j["itens"]) == 1, "lista de aparelhos conectados")
        outro = next(x["id"] for x in j["itens"] if not x["atual"])
        atual = next(x["id"] for x in j["itens"] if x["atual"])
        s, j, _ = await a.post("/api/eu/aparelhos/sair", {"id": atual})
        checa(s == 400, "este aparelho sai pelo botão Sair")
        s, j, _ = await a.post("/api/eu/aparelhos/sair", {"id": outro})
        checa(s == 200, "desconecta outro aparelho")
        s, j, _ = await a2.get("/api/meus")
        checa(s == 401, "aparelho desconectado perde o acesso")
        s, j, _ = await adm.get("/api/admin/resumo")
        checa("backup" in j and j["backup"]["ok"] is False, "painel do admin mostra a situação da cópia diária")

        # --- sair
        s, j, _ = await a.post("/api/sair", {})
        s, j, _ = await a.get("/api/meus")
        checa(s == 401, "depois de sair, sem acesso")

        # --- limite de pedidos de código
        servidor._janelas.clear()
        bloqueou = False
        for i in range(8):
            s, j, _ = await z.post("/api/entrar/codigo", {"email": f"lim{i}@exemplo.com"})
            if s == 429:
                bloqueou = True
        checa(bloqueou, "limite de pedidos de código por IP/ação")

    print(f"✅ {OK} ok · ❌ {len(FALHAS)} falha(s)")
    return not FALHAS


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(principal()) else 1)
