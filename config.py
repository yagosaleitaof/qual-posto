"""Configuração do site (tudo vem do .env; nada de segredo no código)."""
import os

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass


def _b(nome, padrao="0"):
    return os.getenv(nome, padrao).strip() == "1"


SITE_NOME = os.getenv("SITE_NOME", "Qual Posto?")
SITE_URL = os.getenv("SITE_URL", "https://qualposto.usefinai.com.br").rstrip("/")
PORTA = int(os.getenv("PORTA", "8090"))
DADOS = os.getenv("DADOS", "dados")
SEGREDO = os.getenv("SEGREDO", "")                  # aleatório, 64 hex: assina e protege (nunca muda depois de criado)
FUSO = os.getenv("FUSO", "America/Fortaleza")

# responsável pelos dados (LGPD) — pessoa física por enquanto
RESPONSAVEL = os.getenv("RESPONSAVEL", "")
CONTATO = os.getenv("CONTATO", "")                  # e-mail para assuntos de dados e anúncios
CIDADE_RESPONSAVEL = os.getenv("CIDADE_RESPONSAVEL", "")

ADMIN_EMAILS = [e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()]
PESQUISA_EXIGE_LOGIN = _b("PESQUISA_EXIGE_LOGIN", "1")  # 1 = só vê preços quem entrou com o e-mail

# e-mail do código de acesso: brevo ou resend (planos grátis); vazio = não envia (só testes)
EMAIL_PROVEDOR = os.getenv("EMAIL_PROVEDOR", "").strip().lower()
EMAIL_CHAVE = os.getenv("EMAIL_CHAVE", "").strip()
EMAIL_REMETENTE = os.getenv("EMAIL_REMETENTE", "").strip()   # ex.: nao-responda@qualposto.com.br

# Cloudflare Turnstile (anti-robô grátis): sem as chaves, a verificação é pulada
TURNSTILE_SITE = os.getenv("TURNSTILE_SITE", "").strip()
TURNSTILE_SEGREDO = os.getenv("TURNSTILE_SEGREDO", "").strip()

# IA (leitura da foto da placa): mesma forma do Fin.AI
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_VIA = (os.getenv("GEMINI_VIA", "gemini") or "gemini").strip().lower()
VERTEX_PROJETO = os.getenv("VERTEX_PROJETO", "").strip()
VERTEX_LOCAL = (os.getenv("VERTEX_LOCAL", "global") or "global").strip()
LIM_IA_DIA = int(os.getenv("LIM_IA_DIA", "500"))        # leituras de placa por dia no site todo (protege o custo)

ORS_CHAVE = os.getenv("ORS_CHAVE", "").strip()          # HeiGIT: rota, endereços e coordenada dos postos

# integração com o Fin.AI (o Fin.AI lê os preços com esta chave)
INTERNO_CHAVE = os.getenv("INTERNO_CHAVE", "").strip()

# anúncio fixo do Fin.AI
FIN_LINK = os.getenv("FIN_LINK", "https://app.usefinai.com.br")

TESTE = _b("QP_TESTE")


def ia_ligada():
    return bool(GEMINI_API_KEY) or GEMINI_VIA == "vertex"

# Google Geocoding API (opcional): localiza os postos pelo endereço com mais acerto. Vazio = usa só OpenStreetMap/Nominatim.
GOOGLE_GEO_CHAVE = os.getenv("GOOGLE_GEO_CHAVE", "").strip()

# Contador público no rodapé: só aparece quando as pessoas únicas dos últimos 30 dias passam deste número (número baixo espanta).
CONTADOR_MINIMO = int(os.getenv("CONTADOR_MINIMO", "300") or 300)
