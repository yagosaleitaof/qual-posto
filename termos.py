"""Termos de uso, política de privacidade e aviso de cookies (páginas simples, sem script)."""
from html import escape

import config

ATUALIZADO = "dezembro de 2026"


def _resp():
    nome = escape(config.RESPONSAVEL or "o responsável pelo site")
    contato = escape(config.CONTATO or "o e-mail de contato do site")
    return nome, contato


def _termos():
    nome, contato = _resp()
    s = escape(config.SITE_NOME)
    return f"""
<h1>Termos de uso</h1><p class="d">Atualizado em {ATUALIZADO}.</p>
<h2>1. O que é o {s}</h2>
<p>Um catálogo gratuito de preços de combustível, mantido por pessoas que informam o que viram nos postos, pelos próprios
postos e pela pesquisa semanal da ANP. O site é mantido por {nome} (pessoa física) e se paga com anúncios.</p>
<h2>2. Os preços são informativos</h2>
<p>O preço na bomba pode mudar a qualquer hora. Cada preço mostra a data e a origem (nota fiscal, foto, usuário, posto ou ANP).
Confira no posto antes de abastecer. O site não vende combustível e não responde pelo preço cobrado pelo posto.</p>
<h2>3. Sua conta</h2>
<p>Você entra com um código enviado ao seu e-mail. Use um e-mail seu; a conta é pessoal. Podemos suspender quem informar preços
falsos de propósito, usar robôs ou tentar atrapalhar o site.</p>
<h2>4. O que você informa</h2>
<p>Ao informar um preço, você declara que o viu de verdade. O preço aparece para todos, <b>sem o seu nome nem e-mail</b>: só o apelido que você escolher (ou um código). Outras pessoas
podem confirmar ou contestar. Preços muito fora do normal ficam escondidos até alguém confirmar.</p>
<h2>4a. Ranking</h2>
<p>Quem informa preços ganha pontos e estrelas e entra no ranking. Pontos vêm de preços publicados e confirmados por outras
pessoas; preço contestado tira pontos. Contas falsas, preços inventados ou combinação para ganhar pontos levam à suspensão e
à perda dos pontos. O ranking não dá prêmio em dinheiro. Apelido ou foto ofensivos são removidos.</p>
<h2>5. Postos</h2>
<p>O posto pode se cadastrar com o CNPJ autorizado pela ANP. O cadastro é conferido e aprovado manualmente. O posto responde
pelos preços que informa. Avaliações são opiniões das pessoas, com notas de 1 a 5.</p>
<h2>6. Anúncios</h2>
<p>Anúncios e postos em destaque aparecem sempre marcados como <b>Patrocinado</b> e nunca mudam a ordem dos preços na lista.</p>
<h2>7. Uso aceitável</h2>
<p>É proibido copiar os dados em massa por robôs, tentar invadir, sobrecarregar ou burlar as proteções do site.</p>
<h2>8. Contato</h2><p>Dúvidas, pedidos e anúncios: {contato}.</p>
"""


def _privacidade():
    nome, contato = _resp()
    s = escape(config.SITE_NOME)
    return f"""
<h1>Política de privacidade</h1><p class="d">Atualizado em {ATUALIZADO}. Segue a Lei Geral de Proteção de Dados (LGPD, Lei 13.709/2018).</p>
<h2>Quem cuida dos dados</h2><p>{nome} (pessoa física), controlador dos dados do {s}. Contato do encarregado: {contato}.</p>
<h2>O que guardamos de quem usa</h2>
<ul><li><b>E-mail</b>: usado só para enviar o código de acesso. No banco fica apenas um código embaralhado (hash) do e-mail,
que não permite descobrir o endereço. Não mandamos propaganda.</li>
<li><b>O que você informa</b>: preços, confirmações, avaliações, favoritos e alertas, ligados a um número interno da conta.
Para os outros, os preços aparecem sem nome.</li>
<li><b>Apelido e pontos</b>: se você escolher um apelido, ele aparece no ranking e ao lado dos preços que você informou,
com suas estrelas. Sem apelido, aparece "Colaborador" e um código. Em "Minha conta" você pode escolher não aparecer.</li>
<li><b>Foto do perfil</b> (opcional): a que você enviar ou, no primeiro acesso, a do Gravatar ligada ao seu e-mail, se existir
(para isso o site consulta o Gravatar com um código embaralhado do e-mail). A foto é reduzida, sem metadados, e aparece no
ranking ao lado do apelido. Você pode trocar ou remover em "Minha conta".</li>
<li><b>Aparelho conectado</b>: tipo de navegador e quando entrou, para você ver e encerrar as sessões.</li>
<li><b>Localização</b>: só se você permitir, e só no seu aparelho, para achar a cidade mais perto. Não guardamos.</li>
<li><b>Notificações</b>: se você ativar, guardamos o endereço técnico de envio do navegador.</li></ul>
<h2>Contador de visitas</h2><p>Contamos quantas vezes o site é aberto e quantos aparelhos diferentes o abrem por dia. Não guardamos IP nem
identificamos ninguém: só um resumo embaralhado (que muda todo dia) fica na memória do servidor até o fim do dia, e no banco ficam apenas os totais.</p>
<h2>Pedido de anúncio</h2><p>Quem preenche "Anuncie aqui" informa nome, empresa, cidade e um contato. Usamos só para responder sobre o anúncio.</p>
<h2>Dos postos</h2><p>CNPJ, razão social, nome e e-mail do responsável e telefone, para conferir e falar com o posto.
A senha fica guardada de forma que nem nós conseguimos ler.</p>
<h2>Base legal</h2><p>Execução do serviço que você pediu (conta e alertas) e legítimo interesse (segurança e prevenção de fraude).</p>
<h2>Com quem compartilhamos</h2>
<ul><li><b>Cloudflare</b>: protege a conexão e verifica que você não é um robô.</li>
<li><b>Serviço de e-mail</b> (Brevo ou Resend): só para entregar o código.</li>
<li><b>Gravatar</b>: só no primeiro acesso, para buscar a foto ligada ao seu e-mail (recebe um código embaralhado do e-mail).</li>
<li><b>Google Gemini</b>: só a foto da placa de preços que você enviar, para ler os valores. A foto não fica guardada; guardamos
apenas uma "impressão digital" dela (um código calculado da imagem), para que a mesma foto não publique preço duas vezes.</li>
<li><b>Mapas e rotas</b> (OpenStreetMap, openrouteservice/OSRM): só coordenadas de cidades e lugares escolhidos.</li>
<li><b>Sefaz</b>: o link do QR da nota que você enviar, para ler os itens.</li>
<li>Nunca vendemos dados. Anunciantes não recebem dados de quem usa.</li></ul>
<h2>Por quanto tempo</h2><p>Enquanto a conta existir. Códigos de acesso somem em 10 minutos; registros de segurança, em até 400 dias.</p>
<h2>Seus direitos</h2><p>Na página "Minha conta" você baixa seus dados e apaga a conta a qualquer momento. Ao apagar, os preços
informados continuam no site, sem ligação com você. Outros pedidos: {contato}. Você também pode procurar a ANPD.</p>
<h2>Segurança</h2><p>Conexão sempre criptografada, servidor sem portas abertas, senhas e segredos protegidos, limites contra
robôs e tentativas, registro de ações administrativas.</p>
"""


def _cookies():
    return """
<h1>Cookies</h1><p class="d">Usamos apenas o essencial para o site funcionar.</p>
<ul><li><b>__Host-qp</b>: mantém você conectado (até 90 dias sem uso). Necessário.</li>
<li><b>__Host-qpp</b> e <b>__Host-qpa</b>: sessão do portal do posto e do administrador. Necessários.</li>
<li><b>Preferências no aparelho</b> (tema, última cidade, aviso de cookies): ficam só no seu navegador.</li>
<li>Cloudflare pode usar um cookie técnico de segurança na verificação anti-robô.</li></ul>
<p>Não usamos cookies de rastreamento, análise ou publicidade de terceiros.</p>
"""


PAGINAS = {"termos": ("Termos de uso", _termos), "privacidade": ("Privacidade", _privacidade), "cookies": ("Cookies", _cookies)}


def pagina(nome):
    titulo, f = PAGINAS[nome]
    links = " · ".join(f'<a href="/{k}">{escape(t)}</a>' for k, (t, _) in PAGINAS.items())
    return (f'<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(titulo)} · {escape(config.SITE_NOME)}</title><link rel="stylesheet" href="/app.css"></head>'
            f'<body class="texto-legal"><main class="legal"><p><a href="/">← {escape(config.SITE_NOME)}</a></p>{f()}'
            f'<p class="d">{links}</p></main></body></html>')
