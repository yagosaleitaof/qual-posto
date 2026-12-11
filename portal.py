"""Portal do posto e funções do administrador.

Cadastro do posto: CNPJ válido → precisa estar no cadastro de postos autorizados da ANP → conferido na BrasilAPI
(situação ativa na Receita) → fica "pendente" até o administrador aprovar. Entrar: e-mail + senha + código do app
autenticador (obrigatório: o primeiro acesso já pede para ativar)."""
import asyncio
import os
import time
from datetime import timedelta

import banco
import config
import contas
import externo
import precos
from util import PRODUTOS, br_data, cnpj_valido, email_ok, hav, hoje as _hoje, so_digitos, texto

SERVICOS = {"conveniencia": "Loja de conveniência", "calibrador": "Calibrador", "lavagem": "Lavagem", "troca_oleo": "Troca de óleo",
            "banheiro": "Banheiro", "24h": "Aberto 24 h", "pix": "Aceita Pix", "cartao": "Aceita cartão", "restaurante": "Restaurante",
            "eletrico": "Recarga de carro elétrico"}
TRAVA = (5, 15 * 60)


async def _avisar_admin(http, assunto, txt):
    for e in config.ADMIN_EMAILS:
        try:
            await contas.enviar_email(http, e, assunto, txt)
        except Exception:  # noqa: BLE001
            pass


async def cadastro(http, c):
    cnpj = so_digitos(c.get("cnpj"))
    if not cnpj_valido(cnpj):
        raise ValueError("CNPJ inválido.")
    p = banco.q1("SELECT * FROM postos WHERE cnpj=?", cnpj)
    if not p or not p["ativo"]:
        raise ValueError("Esse CNPJ não está no cadastro de postos autorizados da ANP. Confira o número ou fale com o contato.")
    if banco.q1("SELECT 1 FROM contas_posto WHERE cnpj=? AND status IN ('pendente','aprovado')", cnpj):
        raise ValueError("Esse posto já tem cadastro. Use Entrar ou fale com o contato.")
    email = email_ok(c.get("email"))
    if contas.descartavel(email):
        raise ValueError("Use um e-mail de verdade do posto ou do responsável.")
    if banco.q1("SELECT 1 FROM contas_posto WHERE email=? AND status IN ('pendente','aprovado')", email):
        raise ValueError("Esse e-mail já está em uso.")
    resp = texto(c.get("responsavel"), 60)
    if len(resp) < 5 or " " not in resp:
        raise ValueError("Informe o nome completo do responsável.")
    tel = so_digitos(c.get("telefone"))
    if not 10 <= len(tel) <= 11:
        raise ValueError("Telefone inválido (com DDD).")
    if not c.get("aceito"):
        raise ValueError("Aceite os termos para continuar.")
    contas.validar_senha(c.get("senha"), email)
    n = await contas.senha_vazada(http, c["senha"])
    if n:
        raise ValueError("Essa senha já apareceu em vazamentos de dados na internet. Escolha outra.")
    receita = None
    j = await externo.buscar(http, "cnpj:" + cnpj, 30 * 86400, f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}")
    if isinstance(j, dict) and j.get("cnpj"):
        sit = str(j.get("descricao_situacao_cadastral") or "").upper()
        if sit and sit != "ATIVA":
            raise ValueError(f"Na Receita, esse CNPJ está com situação {sit.title()}.")
        receita = texto(j.get("razao_social"), 90)
    sal = os.urandom(16)
    h = await asyncio.get_running_loop().run_in_executor(None, contas.hash_senha, c["senha"], sal)
    banco.ex("DELETE FROM contas_posto WHERE cnpj=? AND status='recusado'", cnpj)
    banco.ex("DELETE FROM contas_posto WHERE email=? AND status='recusado'", email)
    cid = banco.ex("INSERT INTO contas_posto (cnpj, posto, razao, responsavel, email, telefone, senha_h, sal, status, criado, termos) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?)", cnpj, p["id"], receita or p["razao"], resp, email, tel, h, sal, "pendente",
                   time.time(), contas.TERMOS_VERSAO)
    banco.auditar(f"posto:{cid}", "cadastro", cnpj)
    import convites
    convites.cadastrou(p["id"])
    await _avisar_admin(http, f"{config.SITE_NOME}: novo posto para aprovar",
                        f"{p['razao']} (CNPJ {cnpj}) pediu cadastro. Responsável: {resp}. Aprove no painel do administrador.")
    return {"ok": True, "mensagem": "Cadastro enviado. Vamos conferir os dados e você recebe um e-mail quando for aprovado."}


async def entrar(c, ip_ok=True):
    email = email_ok(c.get("email"))
    conta = banco.q1("SELECT * FROM contas_posto WHERE email=?", email)
    agora = time.time()
    if conta and conta["travado_ate"] > agora:
        raise ValueError("Muitas tentativas erradas. Espere 15 minutos.")
    senha = str(c.get("senha") or "")
    if not conta:
        await asyncio.get_running_loop().run_in_executor(None, contas.hash_senha, senha or "x", b"0" * 16)  # mesmo tempo
        raise ValueError("E-mail ou senha errados.")
    h = await asyncio.get_running_loop().run_in_executor(None, contas.hash_senha, senha, conta["sal"])
    import hmac
    if not hmac.compare_digest(h, conta["senha_h"]):
        falhas = conta["falhas"] + 1
        banco.ex("UPDATE contas_posto SET falhas=?, travado_ate=? WHERE id=?", 0 if falhas >= TRAVA[0] else falhas,
                 agora + TRAVA[1] if falhas >= TRAVA[0] else 0, conta["id"])
        raise ValueError("E-mail ou senha errados.")
    if conta["status"] == "pendente":
        raise ValueError("Seu cadastro ainda está em análise. Você recebe um e-mail quando for aprovado.")
    if conta["status"] != "aprovado":
        raise ValueError("Cadastro não aprovado." + (f" Motivo: {conta['motivo']}" if conta["motivo"] else ""))
    mfa = 0
    if conta["totp"] and not conta["totp"].startswith("pend:"):
        passo = contas.totp_conferir(contas.decifrar(conta["totp"]), c.get("codigo"), conta["totp_ult"])
        if not passo:
            if not c.get("codigo"):
                return {"precisa_codigo": True}
            falhas = conta["falhas"] + 1
            banco.ex("UPDATE contas_posto SET falhas=?, travado_ate=? WHERE id=?", 0 if falhas >= TRAVA[0] else falhas,
                     agora + TRAVA[1] if falhas >= TRAVA[0] else 0, conta["id"])
            raise ValueError("Código do autenticador errado.")
        banco.ex("UPDATE contas_posto SET totp_ult=? WHERE id=?", passo, conta["id"])
        mfa = 1
    banco.ex("UPDATE contas_posto SET falhas=0, travado_ate=0 WHERE id=?", conta["id"])
    banco.auditar(f"posto:{conta['id']}", "entrou")
    return {"conta": conta["id"], "mfa": mfa}


def totp_iniciar(cid):
    conta = banco.q1("SELECT * FROM contas_posto WHERE id=?", cid)
    seg = contas.novo_totp()
    banco.ex("UPDATE contas_posto SET totp=? WHERE id=?", "pend:" + contas.cifrar(seg), cid)
    uri = contas.uri_totp(seg, conta["email"])
    return {"qr": contas.qr_svg(uri), "segredo": seg}


def totp_ativar(cid, codigo):
    conta = banco.q1("SELECT * FROM contas_posto WHERE id=?", cid)
    if not conta["totp"] or not conta["totp"].startswith("pend:"):
        raise ValueError("Comece de novo a ativação.")
    seg = contas.decifrar(conta["totp"][5:])
    passo = contas.totp_conferir(seg, codigo)
    if not passo:
        raise ValueError("Código errado. Confira a hora do celular e tente de novo.")
    banco.ex("UPDATE contas_posto SET totp=?, totp_ult=? WHERE id=?", contas.cifrar(seg), passo, cid)
    banco.auditar(f"posto:{cid}", "totp_ativado")
    return {"ok": True, "mensagem": "Verificação em duas etapas ativada."}


def painel(cid, hoje=None):
    hoje = hoje or _hoje()
    conta = banco.q1("SELECT id, cnpj, posto, razao, responsavel, email, telefone, status FROM contas_posto WHERE id=?", cid)
    p = banco.q1("SELECT * FROM postos WHERE id=?", conta["posto"])
    atuais = []
    for prod, nome in PRODUTOS.items():
        meu = banco.q1("SELECT preco, dia FROM precos WHERE posto=? AND produto=? AND fonte='posto' ORDER BY dia DESC LIMIT 1", p["id"], prod)
        vig = precos.atuais([p["id"]], prod, hoje).get(p["id"])
        atuais.append({"produto": prod, "nome": nome, "meu": meu["preco"] if meu else None, "meu_dia": meu["dia"] if meu else None,
                       "vigente": vig["preco"] if vig else None, "fonte": vig["fonte"] if vig else None})
    desde = (hoje - timedelta(days=29)).isoformat()
    est = {r["tipo"]: r["n"] for r in banco.q("SELECT tipo, SUM(n) n FROM estat WHERE ref=? AND dia>=? AND tipo IN "
                                               "('aparicao','pagina','maps','waze') GROUP BY tipo", p["id"], desde)}
    serie = banco.q("SELECT dia, tipo, n FROM estat WHERE ref=? AND dia>=? AND tipo IN ('aparicao','pagina','maps','waze') ORDER BY dia",
                    p["id"], desde)
    ult = banco.q1("SELECT MAX(dia) d FROM precos WHERE posto=? AND fonte='posto'", p["id"])["d"]
    av = banco.q1("SELECT AVG(nota) m, COUNT(*) n FROM avaliacoes WHERE posto=?", p["id"])
    c = precos.cidade_info(p["cidade"])
    return {"conta": conta, "posto": {**{k: p[k] for k in ("id", "razao", "fantasia", "bandeira", "endereco", "bairro", "telefone",
                                                            "horario", "lat", "lng")},
                                       "servicos": [s for s in (p["servicos"] or "").split(",") if s], "cidade": c},
            "precos": atuais, "ultima_atualizacao": ult, "ultima_br": br_data(ult) if ult else "",
            "estatisticas": {k: est.get(k, 0) for k in ("aparicao", "pagina", "maps", "waze")}, "serie": serie,
            "avaliacao": {"media": round(av["m"], 1) if av["m"] else None, "n": av["n"]}, "servicos_opcoes": SERVICOS}


def salvar_dados(cid, c):
    conta = banco.q1("SELECT posto FROM contas_posto WHERE id=?", cid)
    p = banco.q1("SELECT * FROM postos WHERE id=?", conta["posto"])
    serv = [s for s in (c.get("servicos") or []) if s in SERVICOS][:10]
    lat, lng = c.get("lat"), c.get("lng")
    if lat not in (None, "") and lng not in (None, ""):
        lat, lng = float(lat), float(lng)
        cid_ = precos.cidade_info(p["cidade"])
        if hav((lat, lng), (cid_["lat"], cid_["lng"])) > 40:
            raise ValueError("O ponto no mapa ficou longe da cidade do posto.")
        geo = "posto"
    else:
        lat, lng, geo = p["lat"], p["lng"], p["geo"]
    tel = so_digitos(c.get("telefone"))
    banco.ex("UPDATE postos SET fantasia=?, telefone=?, horario=?, servicos=?, lat=?, lng=?, geo=? WHERE id=?",
             texto(c.get("fantasia"), 60) or p["fantasia"], tel[:11] if tel else "", texto(c.get("horario"), 60), ",".join(serv),
             lat, lng, geo, p["id"])
    banco.auditar(f"posto:{cid}", "dados")
    return {"ok": True, "mensagem": "Dados do posto salvos."}


async def trocar_senha(http, cid, c):
    conta = banco.q1("SELECT * FROM contas_posto WHERE id=?", cid)
    import hmac
    h = await asyncio.get_running_loop().run_in_executor(None, contas.hash_senha, str(c.get("atual") or ""), conta["sal"])
    if not hmac.compare_digest(h, conta["senha_h"]):
        raise ValueError("Senha atual errada.")
    contas.validar_senha(c.get("nova"), conta["email"])
    if await contas.senha_vazada(http, c["nova"]):
        raise ValueError("Essa senha já apareceu em vazamentos. Escolha outra.")
    sal = os.urandom(16)
    nh = await asyncio.get_running_loop().run_in_executor(None, contas.hash_senha, c["nova"], sal)
    banco.ex("UPDATE contas_posto SET senha_h=?, sal=? WHERE id=?", nh, sal, cid)
    contas.encerrar(tipo="p", ref=cid)
    banco.auditar(f"posto:{cid}", "senha")
    return {"ok": True, "mensagem": "Senha trocada. Entre de novo."}


async def pedir_destaque(http, cid, msg):
    conta = banco.q1("SELECT * FROM contas_posto WHERE id=?", cid)
    await _avisar_admin(http, f"{config.SITE_NOME}: posto quer destaque",
                        f"{conta['razao']} (CNPJ {conta['cnpj']}) quer anunciar.\nContato: {conta['responsavel']}, {conta['email']}, "
                        f"{conta['telefone']}\nMensagem: {texto(msg, 500)}")
    return {"ok": True, "mensagem": "Pedido enviado. Entraremos em contato pelo seu e-mail."}


# ------------------------------------------------------------------ administrador
def backup_status():
    import json
    import os
    try:
        with open(os.path.join(config.DADOS, ".backup_externo")) as f:
            j = json.load(f)
        horas = int((time.time() - j.get("quando", 0)) / 3600)
        return {"ok": bool(j.get("ok")) and horas <= 36, "horas": horas, "fora": bool(j.get("fora")), "erro": j.get("erro")}
    except (OSError, ValueError):
        return {"ok": False, "horas": None, "fora": False, "erro": "cópia diária ainda não instalada"}


def admin_resumo(hoje=None):
    hoje = hoje or _hoje()
    h = hoje.isoformat()
    n = lambda sql, *a: banco.q1(sql, *a)["n"]  # noqa: E731
    return {"usuarios": n("SELECT COUNT(*) n FROM usuarios"), "novos_7d": n("SELECT COUNT(*) n FROM usuarios WHERE criado>?", time.time() - 7 * 86400),
            "postos": n("SELECT COUNT(*) n FROM postos WHERE ativo=1"), "postos_verificados": n("SELECT COUNT(*) n FROM contas_posto WHERE status='aprovado'"),
            "pendentes": n("SELECT COUNT(*) n FROM contas_posto WHERE status='pendente'"),
            "precos_hoje": n("SELECT COUNT(*) n FROM precos WHERE dia=? AND fonte!='anp'", h),
            "suspeitos": n("SELECT COUNT(*) n FROM precos WHERE status IN ('suspeito','contestado') AND dia>=?", (hoje - timedelta(days=7)).isoformat()),
            "cidades_hoje": n("SELECT COUNT(DISTINCT po.cidade) n FROM precos pr JOIN postos po ON po.id=pr.posto WHERE pr.dia=? AND pr.fonte!='anp'", h),
            "backup": backup_status(),
            "atualizacoes": {k: br_data(__import__("datetime").datetime.fromtimestamp(float(banco.ajuste(k + "_em", "0"))).date())
                             if float(banco.ajuste(k + "_em", "0") or 0) else "nunca" for k in ("cadastro", "levantamento", "municipios")}}


def admin_contas(status="pendente"):
    return banco.q("SELECT c.id, c.cnpj, c.razao, c.responsavel, c.email, c.telefone, c.status, c.criado, c.motivo, p.endereco, p.bairro, "
                   "ci.nome cidade, ci.uf FROM contas_posto c JOIN postos p ON p.id=c.posto JOIN cidades ci ON ci.ibge=p.cidade "
                   "WHERE c.status=? ORDER BY c.criado DESC LIMIT 200", status)


async def admin_decidir(http, quem, cid, aprovar, motivo=""):
    conta = banco.q1("SELECT * FROM contas_posto WHERE id=?", int(cid))
    if not conta:
        raise ValueError("Cadastro não encontrado.")
    if aprovar:
        banco.ex("UPDATE contas_posto SET status='aprovado', aprovado=?, motivo='' WHERE id=?", time.time(), conta["id"])
        banco.ex("UPDATE postos SET conta=? WHERE id=?", conta["id"], conta["posto"])
        txt = (f"O cadastro do seu posto no {config.SITE_NOME} foi aprovado. Entre em {config.SITE_URL}/#/portal com seu e-mail e senha "
               "e ative a verificação em duas etapas.")
    else:
        banco.ex("UPDATE contas_posto SET status='recusado', motivo=? WHERE id=?", texto(motivo, 200), conta["id"])
        banco.ex("UPDATE postos SET conta=NULL WHERE id=? AND conta=?", conta["posto"], conta["id"])
        contas.encerrar(tipo="p", ref=conta["id"])
        txt = f"O cadastro do seu posto no {config.SITE_NOME} não foi aprovado." + (f" Motivo: {texto(motivo, 200)}" if motivo else "")
    banco.auditar(quem, "aprovou" if aprovar else "recusou", f"conta {conta['id']} {conta['cnpj']}")
    try:
        await contas.enviar_email(http, conta["email"], f"{config.SITE_NOME}: cadastro do posto", txt)
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "mensagem": "Aprovado." if aprovar else "Recusado."}


def admin_precos(hoje=None):
    hoje = hoje or _hoje()
    return banco.q("SELECT pr.id, pr.produto, pr.preco, pr.dia, pr.origem, pr.status, pr.confirma, pr.contesta, pr.autor, "
                   "COALESCE(po.fantasia, po.razao) posto, ci.nome cidade, ci.uf, u.rep FROM precos pr JOIN postos po ON po.id=pr.posto "
                   "JOIN cidades ci ON ci.ibge=po.cidade LEFT JOIN usuarios u ON u.id=pr.autor WHERE pr.fonte='usuario' AND pr.dia>=? "
                   "ORDER BY (pr.status='ok'), pr.criado DESC LIMIT 200", (hoje - timedelta(days=7)).isoformat())


def admin_preco(quem, pid, acao):
    st = {"ocultar": "oculto", "liberar": "ok"}.get(acao)
    if not st:
        raise ValueError("Ação inválida.")
    banco.ex("UPDATE precos SET status=? WHERE id=?", st, int(pid))
    banco.auditar(quem, f"preco_{acao}", pid)
    return {"ok": True}


def admin_bloquear(quem, uid, bloquear=True):
    banco.ex("UPDATE usuarios SET bloqueado=? WHERE id=?", 1 if bloquear else 0, int(uid))
    if bloquear:
        contas.encerrar(tipo="u", ref=int(uid))
        banco.ex("DELETE FROM fotos WHERE usuario=?", int(uid))
        banco.ex("UPDATE precos SET status='oculto' WHERE autor=? AND dia>=?", int(uid), (_hoje() - timedelta(days=7)).isoformat())
    banco.auditar(quem, "bloqueou" if bloquear else "desbloqueou", f"usuario {uid}")
    return {"ok": True}


def admin_auditoria():
    return banco.q("SELECT quando, quem, acao, alvo FROM auditoria ORDER BY id DESC LIMIT 200")
