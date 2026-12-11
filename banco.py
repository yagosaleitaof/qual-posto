"""Banco único (SQLite, modo WAL). O site é um catálogo público: não há banco por usuário.
Dados pessoais guardados: só o HMAC do e-mail de quem entra (nem um vazamento do banco revela os e-mails),
os dados de contato dos postos cadastrados e o que cada pessoa informou (sem nome)."""
import os
import sqlite3
import threading

import config

_con = None
_lock = threading.RLock()

ESQUEMA = """
CREATE TABLE IF NOT EXISTS cidades (ibge INTEGER PRIMARY KEY, uf TEXT, nome TEXT, chave TEXT, fon TEXT, lat REAL, lng REAL);
CREATE INDEX IF NOT EXISTS ix_cid ON cidades(uf, chave);
CREATE TABLE IF NOT EXISTS postos (id INTEGER PRIMARY KEY, cnpj TEXT UNIQUE, razao TEXT, fantasia TEXT, bandeira TEXT,
  endereco TEXT, complemento TEXT, bairro TEXT, cep TEXT, cidade INTEGER, lat REAL, lng REAL, geo TEXT DEFAULT '',
  ativo INTEGER DEFAULT 1, telefone TEXT, horario TEXT, servicos TEXT, conta INTEGER, visto TEXT, criado TEXT);
CREATE INDEX IF NOT EXISTS ix_postos_cid ON postos(cidade);
CREATE TABLE IF NOT EXISTS precos (id INTEGER PRIMARY KEY, posto INTEGER, produto TEXT, preco REAL, dia TEXT,
  fonte TEXT, origem TEXT, autor INTEGER, criado REAL, status TEXT DEFAULT 'ok', confirma INTEGER DEFAULT 0,
  contesta INTEGER DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS ux_preco ON precos(posto, produto, dia, fonte);
CREATE INDEX IF NOT EXISTS ix_preco_dia ON precos(dia);
CREATE INDEX IF NOT EXISTS ix_preco_ppfd ON precos(posto, produto, fonte, dia);
CREATE INDEX IF NOT EXISTS ix_preco_autor ON precos(autor);
CREATE TABLE IF NOT EXISTS votos (preco INTEGER, usuario INTEGER, voto INTEGER, criado REAL, PRIMARY KEY(preco, usuario));
CREATE TABLE IF NOT EXISTS usuarios (id INTEGER PRIMARY KEY, email_h TEXT UNIQUE, criado REAL, ultimo REAL,
  rep INTEGER DEFAULT 0, bloqueado INTEGER DEFAULT 0, termos TEXT, cidade INTEGER);
CREATE TABLE IF NOT EXISTS codigos (email_h TEXT PRIMARY KEY, codigo_h TEXT, expira REAL, tentativas INTEGER, criado REAL);
CREATE TABLE IF NOT EXISTS sessoes (hash TEXT PRIMARY KEY, tipo TEXT, ref INTEGER, criado REAL, ultimo REAL, expira REAL,
  aparelho TEXT, mfa INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_sess_ref ON sessoes(tipo, ref);
CREATE TABLE IF NOT EXISTS contas_posto (id INTEGER PRIMARY KEY, cnpj TEXT UNIQUE, posto INTEGER, razao TEXT,
  responsavel TEXT, email TEXT UNIQUE, telefone TEXT, senha_h BLOB, sal BLOB, totp TEXT, totp_ult INTEGER DEFAULT 0,
  status TEXT, motivo TEXT, criado REAL, aprovado REAL, falhas INTEGER DEFAULT 0, travado_ate REAL DEFAULT 0, termos TEXT);
CREATE TABLE IF NOT EXISTS avaliacoes (posto INTEGER, usuario INTEGER, nota INTEGER, atendimento INTEGER, banheiro INTEGER,
  bomba INTEGER, criado REAL, PRIMARY KEY(posto, usuario));
CREATE TABLE IF NOT EXISTS favoritos (usuario INTEGER, posto INTEGER, PRIMARY KEY(usuario, posto));
CREATE TABLE IF NOT EXISTS alertas (id INTEGER PRIMARY KEY, usuario INTEGER, cidade INTEGER, produto TEXT, limite REAL,
  avisado TEXT);
CREATE TABLE IF NOT EXISTS push (endpoint TEXT PRIMARY KEY, usuario INTEGER, p256dh TEXT, auth TEXT, criado REAL);
CREATE TABLE IF NOT EXISTS anuncios (id INTEGER PRIMARY KEY, tipo TEXT, titulo TEXT, texto TEXT, imagem TEXT, link TEXT,
  posto INTEGER, uf TEXT, cidade INTEGER, inicio TEXT, fim TEXT, ativo INTEGER DEFAULT 1, peso INTEGER DEFAULT 1,
  anunciante TEXT, criado REAL);
CREATE TABLE IF NOT EXISTS estat (dia TEXT, tipo TEXT, ref INTEGER, n INTEGER, PRIMARY KEY(dia, tipo, ref));
CREATE TABLE IF NOT EXISTS auditoria (id INTEGER PRIMARY KEY, quando REAL, quem TEXT, acao TEXT, alvo TEXT);
CREATE TABLE IF NOT EXISTS pontos (id INTEGER PRIMARY KEY, usuario INTEGER, quando REAL, dia TEXT, pts INTEGER, motivo TEXT,
  cidade INTEGER);
CREATE INDEX IF NOT EXISTS ix_pontos_dia ON pontos(dia);
CREATE INDEX IF NOT EXISTS ix_pontos_usuario ON pontos(usuario);
CREATE TABLE IF NOT EXISTS fotos (usuario INTEGER PRIMARY KEY, tok TEXT UNIQUE, img BLOB, origem TEXT, versao INTEGER);
CREATE TABLE IF NOT EXISTS cache (chave TEXT PRIMARY KEY, valor TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS ajustes (chave TEXT PRIMARY KEY, valor TEXT);
CREATE TABLE IF NOT EXISTS convites (posto INTEGER PRIMARY KEY, email TEXT, telefone TEXT, contador INTEGER DEFAULT 0,
  status TEXT DEFAULT 'novo', canal TEXT, token TEXT UNIQUE, criado REAL, convidado_em REAL, abriu_em REAL);
CREATE TABLE IF NOT EXISTS anuncie (id INTEGER PRIMARY KEY, criado REAL, nome TEXT, empresa TEXT, cidade TEXT, contato TEXT,
  tipo TEXT, mensagem TEXT, status TEXT DEFAULT 'novo');
"""


def abrir(caminho=None):
    global _con
    caminho = caminho or os.path.join(config.DADOS, "qp.db")
    if caminho != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(caminho)), exist_ok=True)
    _con = sqlite3.connect(caminho, check_same_thread=False, isolation_level=None)
    _con.row_factory = sqlite3.Row
    _con.execute("PRAGMA journal_mode=WAL")
    _con.execute("PRAGMA foreign_keys=ON")
    _con.execute("PRAGMA busy_timeout=5000")
    _con.executescript(ESQUEMA)
    for tabela, coluna, tipo in (("usuarios", "apelido", "TEXT"), ("usuarios", "oculto", "INTEGER DEFAULT 0"),
                                 ("anuncios", "formato", "TEXT DEFAULT 'largo'"), ("anuncios", "lugar", "TEXT DEFAULT 'lista'"),
                                 ("anuncios", "ordem", "INTEGER DEFAULT 5"), ("anuncios", "telas", "TEXT DEFAULT 'lista,posto,ranking,rota'")):
        if coluna not in {r[1] for r in _con.execute(f"PRAGMA table_info({tabela})")}:
            _con.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")
    _con.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_apelido ON usuarios(lower(apelido)) WHERE apelido IS NOT NULL")
    return _con


def q(sql, *a):
    with _lock:
        return [dict(r) for r in _con.execute(sql, a).fetchall()]


def q1(sql, *a):
    with _lock:
        r = _con.execute(sql, a).fetchone()
        return dict(r) if r else None


def ex(sql, *a):
    with _lock:
        c = _con.execute(sql, a)
        return c.lastrowid if c.lastrowid else c.rowcount


def muitos(sql, linhas):
    with _lock:
        _con.execute("BEGIN")
        try:
            _con.executemany(sql, linhas)
            _con.execute("COMMIT")
        except Exception:
            _con.execute("ROLLBACK")
            raise


class transacao:
    def __enter__(self):
        _lock.acquire()
        _con.execute("BEGIN IMMEDIATE")

    def __exit__(self, tipo, *_):
        try:
            _con.execute("ROLLBACK" if tipo else "COMMIT")
        finally:
            _lock.release()


def ajuste(chave, padrao=None):
    r = q1("SELECT valor FROM ajustes WHERE chave=?", chave)
    return r["valor"] if r else padrao


def ajuste_set(chave, valor):
    ex("INSERT INTO ajustes VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", chave, valor)


def auditar(quem, acao, alvo=""):
    import time
    ex("INSERT INTO auditoria (quando, quem, acao, alvo) VALUES (?,?,?,?)", time.time(), str(quem)[:40], acao[:40], str(alvo)[:200])


def contar(tipo, ref, dia=None, n=1):
    from util import hoje
    ex("INSERT INTO estat VALUES (?,?,?,?) ON CONFLICT(dia, tipo, ref) DO UPDATE SET n=n+excluded.n",
       (dia or hoje()).isoformat() if not isinstance(dia, str) else dia, tipo, int(ref or 0), n)
