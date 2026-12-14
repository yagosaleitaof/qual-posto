# Qual Posto? — guia do projeto

Catálogo gratuito de preços de combustível, posto a posto, em todo o Brasil. Separado do Fin.AI (outro usuário de sistema,
outra pasta, outro banco, outra porta, outro domínio). Fonte de renda: anúncios. O Fin.AI lê os preços por uma API interna com chave.

## Como funciona
- **Postos**: cadastro oficial da ANP (≈ 46 mil postos, CNPJ, endereço, bandeira), atualizado toda semana.
- **Preços**, do mais forte ao mais fraco no mesmo dia: posto (Portal do posto) > pessoas (nota fiscal, foto da placa, digitado) > ANP (levantamento semanal, casado pelo CNPJ).
- **Um preço por posto, por combustível, por dia** vindo das pessoas. Quem chega depois confirma ou contesta. A nota fiscal substitui um digitado diferente.
- **Suspeito**: mais de 25% longe da mediana da cidade (ou do estado) fica escondido até alguém confirmar. Nota fiscal não passa por isso.
- **Contestado**: contestações ≥ confirmações + 2 escondem o preço.
- **Reputação**: +1 por preço, +2 por nota, +1 por confirmação recebida, −1 por contestação, −2 quando a nota de outra pessoa desmente o digitado. Reputação ≤ −10 → preços entram como suspeitos.
- **Ordem da lista**: atualizados nos últimos 3 dias (do mais barato ao mais caro, empate pela avaliação) → mais antigos → sem preço. Patrocinados ficam num bloco à parte e nunca mudam a ordem.
- **Sem preço de hoje**: a página avisa "O preço de hoje ainda não foi informado nesta cidade. Última atualização: DD/MM/AAAA."

## Arquivos
| Arquivo | O que faz |
|---|---|
| `servidor.py` | aiohttp: rotas, segurança (cabeçalhos, CSRF, limites), arquivos, tarefas em segundo plano |
| `banco.py` | SQLite único (WAL), esquema, auditoria, estatísticas |
| `contas.py` | código por e-mail, sessões, senha (scrypt + pimenta), TOTP, cifra AES-GCM, Turnstile, envio de e-mail (Brevo/Resend) |
| `precos.py` | pesquisa por cidade, informar, votos, reputação, selos, página do posto, avaliação, favoritos, alertas, nota fiscal, preços do posto |
| `anp.py` | municípios (IBGE), cadastro de postos da ANP, levantamento semanal da ANP |
| `leitura.py` | QR da NFC-e + página da Sefaz (só .gov.br), foto da placa (Gemini, teto diário) |
| `geo.py` | coordenada dos postos (Pelias), nome fantasia (BrasilAPI), rota (ORS/OSRM) e cidades no caminho |
| `portal.py` | cadastro/entrada do posto, duas etapas, painel, dados, destaque; funções do administrador |
| `anuncios.py` | banners e destaques, imagem regravada em WEBP, clique por `/r/<id>` |
| `ranking.py` | pontos (tabela `pontos`, por dia e cidade), estrelas, classificação semana/mês/geral e Brasil/UF/cidade, apelido |
| `fotos_usadas.py` | foto da placa já usada: SHA-256 do arquivo original (aparelho) + dHash 64 bits (servidor, distância ≤ 5); só marca depois de publicar |
| `push.py` | Web Push (VAPID) e verificação dos alertas |
| `termos.py` | termos, privacidade (LGPD) e cookies |
| `web/src` | TypeScript (esbuild) → `estatico/app.js` e `estatico/mapa.js` |
| `tests/rodar.py` | 102 testes de ponta a ponta (servidor real, internet simulada) |

## Rotas da API
Públicas: `GET /api/publico`. Entrar: `POST /api/entrar/codigo`, `POST /api/entrar`, `POST /api/sair`.
Pesquisa (com sessão se `PESQUISA_EXIGE_LOGIN=1`): `GET /api/cidades?q`, `GET /api/perto?lat&lng`, `GET /api/cidade/{ibge}?produto`, `GET /api/posto/{id}`,
`GET /api/lugares?q`, `POST /api/rota`, `POST /api/clique`, `GET /r/{id}`.
Pessoa: `POST /api/informar`, `/api/nota`, `/api/placa`, `/api/votar`, `/api/avaliar`, `/api/favorito`, `/api/alerta`, `/api/push`, `GET /api/meus`,
`GET /api/eu/dados`, `POST /api/eu/apagar`, `POST /api/eu/cidade`.
Posto: `POST /api/portal/cadastro`, `/api/portal/entrar`, `/api/portal/totp/iniciar`, `/api/portal/totp/ativar`, `/api/portal/precos`, `/api/portal/dados`,
`/api/portal/senha`, `/api/portal/destaque`, `GET /api/portal`.
Admin (e-mail em `ADMIN_EMAILS` + autenticador): `GET /api/admin/estado`, `POST /api/admin/entrar`, `GET /api/admin/resumo|precos|anuncios|auditoria|postos`,
`POST /api/admin/conta|preco|anuncio`.
Fin.AI: `GET /api/interno/cidade?uf&cidade&produto` com cabeçalho `X-Chave: INTERNO_CHAVE`.

## Segurança
- Escuta só em 127.0.0.1:8090; entrada pelo Cloudflare Tunnel (sem porta aberta).
- E-mail das pessoas não é guardado: só HMAC. Código de 6 dígitos, 10 min, 5 tentativas, limites por e-mail e IP, Turnstile.
- Cookies `__Host-` HttpOnly Secure SameSite=Strict; banco guarda só o SHA-256 do token. Admin sai após 30 min parado.
- Escrita: cabeçalho `X-QP: 1` + Origin do site + JSON pequeno. CSP sem script inline, HSTS, nosniff, sem frame.
- Posto: senha ≥ 10, checagem de senha vazada (HIBP k-anonimato), bloqueio 15 min após 5 erros, TOTP obrigatório (cifrado, sem reuso).
- Cadastro do posto: CNPJ válido + no cadastro da ANP + ativo na Receita (BrasilAPI) + aprovação manual.
- Imagens de anúncio: abertas, verificadas, reduzidas e regravadas em WEBP (tira metadados e conteúdo escondido).
- systemd com isolamento (ProtectSystem=strict, sem privilégios, memória limitada); backup do banco a cada instalação.

## Primeira instalação (na VM)
1. Endereço: subdomínio `qualposto.usefinai.com.br` (outro site para o navegador: sem cookies nem sessão em comum com o Fin.AI).
2. Cloudflare › Zero Trust › Tunnels › o túnel que já existe › **Public Hostname** › adicionar `qualposto.usefinai.com.br` → `http://localhost:8090`.
3. Cloudflare › Turnstile › criar site → copiar as duas chaves.
4. Brevo (ou Resend) › criar conta grátis › verificar o domínio `usefinai.com.br` (remetente ex.: `nao-responda@usefinai.com.br`) › gerar a chave de API.
5. Instalar: `sudo bash ~/qual-posto/deploy/instalar.sh`; depois `sudo nano /opt/qual-posto/.env` (SITE_URL, RESPONSAVEL, CONTATO, ADMIN_EMAILS, EMAIL_*, TURNSTILE_*, GEMINI_API_KEY, ORS_CHAVE).
6. Ligar: `sudo systemctl enable --now qual-posto`. Na primeira hora o site baixa municípios, postos e preços da ANP sozinho.
7. Entrar com o seu e-mail (de ADMIN_EMAILS) → Minha conta → Painel do administrador → escanear o QR no autenticador.
8. Fin.AI: no `.env` do Fin.AI, `PRECOS_URL=http://127.0.0.1:8090` e `PRECOS_CHAVE=` igual à `INTERNO_CHAVE` do site.

Conferir nomes do `.env` sem mostrar valores: `sudo awk -F= '{print $1}' /opt/qual-posto/.env`.

## Operação na VM
| Comando | Para quê |
|---|---|
| `sudo bash ~/qual-posto/deploy/instalar_backup.sh` | liga a cópia diária cifrada (~04:10) fora da VM; usa a mesma chave e o mesmo Drive do Fin.AI, pasta `qualposto-backups` |
| `sudo bash /opt/qual-posto/deploy/conferir.sh` | conferência rápida depois de instalar |
| `sudo bash /opt/qual-posto/deploy/verificar_seguranca.sh` | todas as camadas de segurança (sem mostrar segredo) |
| `sudo bash /opt/qual-posto/deploy/voltar_versao.sh` (`lista`) | volta o código para a versão anterior (dados intactos) |
| `bash testar_restauracao.sh qp-….tar.gz.age chave.txt` | a cada 3 meses: abre a cópia cifrada e confere o banco |

## Desenvolvimento
- Testes: `QP_TESTE=1 python3 tests/rodar.py`
- Tela: `cd web && npm run build` (roda o `tsc` antes).

## Histórico
- **v1 (dez/2026)**: pesquisa por cidade/localização, lista e mapa, página do posto (histórico, avaliação, favoritos, Maps/Waze), informar (digitado, nota fiscal, foto da placa), confirmar/contestar, reputação e selos, alertas por notificação, rota com o mais barato de cada cidade, portal do posto com duas etapas e estatísticas, painel do admin (aprovação, moderação, anúncios, auditoria), termos/privacidade/cookies, API para o Fin.AI.
- **v5 (dez/2026)**: ranking (pontos, estrelas, apelido, opção de não aparecer, autor ao lado do preço); ANP: importa os últimos 12 meses (arquivo a arquivo, refaz só os 2 mais recentes e os que falharam; preço da ANP vale até 400 dias, com a data); cidade sem preço mostra a média do estado; mapa com todos os postos (cinza = sem preço) e localização pelo Nominatim quando não há `ORS_CHAVE`; botão Sair no topo da Conta; tela de entrar sai sozinha depois do código.
- **v6 (dez/2026)**: cópia diária cifrada fora da VM (age + rclone), voltar versão (o instalador guarda as 5 últimas versões do código), conferir.sh, verificar_seguranca.sh, teste de restauração; aparelhos conectados (desconectar um ou todos os outros); foto do perfil (envio ou Gravatar no primeiro login, 256 px WEBP, rota pública `/f/<tok>.webp`, some se a pessoa escolher não aparecer ou for bloqueada); aparência (tema automático/claro/escuro, 6 cores + cor livre, densidade; `tema.js` aplica antes de desenhar); botão "Instalar app" (Android/computador pelo pedido do navegador, iPhone com o passo a passo).
- **v7 (dez/2026)**: identidade visual aplicada (Azul Estrada #0B3B5B, Âmbar Farol #F5B324, neutros e semânticas do guia, preço em azul, aba ativa em #0284C7, chips em pílula, sombras do guia, números tabulares); ícones refeitos com as cores do guia + apple-touch-icon 180 px; manifest com theme/background do guia; mensagens no tom de voz ("Valeu pelo aviso! Você ganhou +10 pontos no ranking.").
- **v8 (dez/2026)**: foto da placa e da nota pela câmera ou pela galeria; a mesma foto da placa não publica duas vezes (arquivo igual ou mesma imagem reduzida/recomprimida), mas pode ser tentada de novo se nada foi publicado; `/api/informar` com origem "foto" exige o `foto_id` devolvido pela leitura; boas-vindas no primeiro acesso (o que é o app, permissões de localização/câmera/notificações, resumo LGPD com aceite; substitui o aviso de cookies).

## v10
- Corpo das requisições lido até o fim (fotos grandes chegavam cortadas pelo túnel → "Dados inválidos").
- Foto: dois botões (📷 Tirar foto / 🖼️ Da galeria) com prévia; a galeria funciona no celular.
- Posto sem preço mostra "≈ R$ x" = mediana da última pesquisa ANP da cidade (90 dias) ou do estado (45 dias, mín. 3 postos). Só referência; não entra no ranking nem no menor preço.
- Leitura da placa: Diesel S500/comum → "diesel".

## v11
- `/api/interno/cidade` devolve todos os postos (sem preço = null) e a referência ANP, para o Fin.AI desenhar todos no mapa.

## v12
- Tela principal sem os botões por combustível: `GET /api/cidade/{ibge}?produto=todos` (`precos.listar_tudo`) traz todos os postos com todos os combustíveis (preço, data, fonte; vazio = "não informado"; GNV só se houver) e o resumo "menor" por combustível. Card: `ui.cartaoPostoTudo`.
- Localização dos postos (`geo.localizar_posto`): OpenStreetMap pelo nome (Overpass, cache 30 dias) → endereço (Pelias/Nominatim) → só a rua → aproximado no centro da cidade (`geo='aprox'`, avisado no mapa). Refaz os que falharam em versões antigas. Abrir uma cidade com posto sem local acorda a rodada na hora.

## v13
- Google Geocoding opcional (`GOOGLE_GEO_CHAVE`): 1º passo depois do OSM (endereço, depois nome do posto); refaz os aproximados. httpx em WARNING (não registra URL com chave).
- Banner do Fin.AI aponta para https://app.usefinai.com.br (`FIN_LINK`).
- Log `geo ...` mostra cada posto localizado e de onde.

## v14
- Cidade sem coordenada na lista de municípios: `geo.coord_cidade` (Google/Nominatim) grava o centro e então localiza os postos. `falhou` volta a ser tentado.

## v15
- Mapa: pino com bomba de combustível na cor do preço; passar o mouse mostra nome e preço; clicar abre os detalhes com "Ver posto".

## v16
- JS/CSS com Cache-Control no-cache + ETag (antes 1 h de cache: versão nova demorava a aparecer).

## v17
- `/mapa.js?v=BUILD` (BUILD definido no build pelo esbuild): o navegador nunca usa um mapa.js antigo.

## v18
- Prévia de link (WhatsApp/redes): tags Open Graph no index.html e imagem /compartilhar.jpg (1200×630).

## v19
- "Anuncie aqui" (`#/anuncie`, `POST /api/anuncie`, tabela `anuncie`): formulário com Turnstile; vai por e-mail para `CONTATO` e fica no painel (aba Pedidos de anúncio, com link de WhatsApp/e-mail e status). Links: menu, rodapé, fim da lista e "Como funciona".
- Contador de acessos (`contar_acesso`): cada abertura do site (index.html) e aparelhos únicos por dia (hash com sal do dia em memória, sem IP); robôs e prévias de link fora. Painel: aba Acessos (hoje, 7d, 30d, total, barras por dia).

## v20
- Anuncie aqui em formato de chat (`abrirChatAnuncie`): perguntas uma a uma, no fim Turnstile e envio para `/api/anuncie`. O cartão do fim da lista abre o chat sem sair da página.
- Contador público no rodapé ("N visitas nos últimos 30 dias") só quando passa de `CONTADOR_MINIMO` (padrão 300).

## v21 (revisão geral)
- `precos.atuais_varios`: uma consulta para todos os combustíveis, só o último preço de cada posto/combustível/fonte (GROUP BY + MAX(dia)) com índice `ix_preco_ppfd`. Cidade com 2.000 postos: 0,83 s → 0,19 s.
- Tarefas em segundo plano guardam referência (`_segundo_plano`).
- Contador só conta a abertura do endereço "/" (documento), não rotas inventadas por robôs.
- Mapa recarrega no máximo uma vez esperando localização (antes podia recarregar para sempre).
- Tela Informar não conta "aparição" para anunciantes (`contar=0`).
- Imports sem uso removidos.

## v22 — anúncios em dois tipos
- **Posto em destaque** (`tipo=destaque`): assinatura do posto; a cidade vem do posto; aparece sempre no bloco Patrocinado (até 6, ordem sorteada), marcado "⭐ Patrocinado" na lista e com pino maior (borda âmbar) no mapa.
- **Anúncio de marca** (`tipo=banner`): qualquer empresa; área Brasil/UF/cidade (cidade escolhida pela busca; o servidor aceita código IBGE ou nome+UF — corrigia o erro `invalid literal for int()`); imagem quadrada vira `formato=logo` (400×400), larga vira banner (1200×400). Aparece na lista, na página do posto, no ranking e na viagem (`GET /api/anuncios`, `ui.faixaAnuncios`).
- Admin: formulário muda conforme o tipo, botão Editar, nome da cidade/posto na lista.

## v23 — posição dos anúncios de marca
- Colunas `lugar` (topo · lista · lateral · fim), `ordem` (entre os postos: depois do nº) e `telas` (lista, posto, ranking, rota). `anuncios.para_tela(c, tela)`: um anúncio por lugar (peso sorteia quando dois disputam o mesmo lugar); sem nenhum, Fin.AI no fim.
- Lista: topo antes dos postos, "lista" entre os cartões, lateral numa coluna fixa no computador (no celular vai para o fim), fim depois do último posto. Outras telas: topo logo abaixo do título, o resto no fim.

## v24
- Admin: "Lembrar este aparelho por 30 dias" (sessão `ad`, cookie `__Host-qpad`, prazo fixo de 30 dias contado do código). `admin/estado` reabre o painel direto quando o aparelho lembrado é da mesma conta (auditado como `admin_entrou_aparelho_lembrado`). "Esquecer este aparelho" (`/api/admin/esquecer`). Sair da conta também esquece.

## v25 — anúncios: lados no computador, intercalados no celular
- `anuncios.para_tela` devolve todos os anúncios de marca da área (até 12), na `ordem` do painel (empate: peso). Coluna `lugar` agora guarda o **lado** (auto · esquerda · direita).
- Lista: no computador (≥1100 px) duas colunas laterais fixas na rolagem (auto alterna esquerda/direita); no celular um anúncio depois de cada cartão e o resto empilhado no fim. Os dois arranjos estão no HTML e o CSS mostra um. Outras telas: anúncios empilhados no fim.

## v26
- Alerta de preço na tela da cidade ("🔔 Avisar quando baixar"): combustível + valor (sugere o menor − R$ 0,10), cria o alerta e pede a notificação; sem login leva a `#/entrar/cidade/<ibge>` e volta. Aviso para iPhone (só com o app instalado).
- Responsivo: `main` 1080 px; lista com anúncios até 1640 px; colunas laterais de 210 px e só a que tem anúncio aparece (`so-esq`/`so-dir`); lista vira 2 colunas quando ela mesma passa de 1000 px (container query); `.duas` empilha abaixo de 420 px. Conferido em 360, 768, 1024, 1366 e 1920 px sem rolagem lateral.

## v27 — responsivo no site todo
- Varredura automática (servidor de teste + navegador) em todas as telas — início, cidade, mapa, posto, informar, viagem, ranking, conta, entrar, portal, anuncie, sobre, termos, privacidade e as 6 abas do admin — em 360, 768, 1024, 1366 e 1920 px: nenhuma rolagem lateral.
- Corrigido: campos de foto escondidos empurravam a tela (Informar); abas do admin e chips de combustível quebram linha; chat de anúncio fecha ao trocar de tela; classe `.comb` da lista conflitava com a da página do posto (lista usa `.cel-comb`); cartões lado a lado com a mesma altura, botões no rodapé e células de combustível alinhadas (5 por linha quando cabe); `html, body { overflow-x: clip }`.

## v28 — Convites para os postos
- `convites.py` + tabela `convites` (posto, email, telefone, contador, status novo·convidado·abriu·cadastrou·sair, canal, token).
- Admin › Convites: importa a planilha gerada na VM (`contatos_postos_RN*.csv`), filtra por cidade/situação e esconde prováveis contadores (contato repetido em 3+ postos ou e-mail de escritório). Botões: WhatsApp (só celular; texto pronto com o link do posto), Ligar (fixo), E-mail (mailto), Carta para imprimir com QR (`#/admin/carta/<posto>`), Copiar link. Texto do convite editável (fica no navegador).
- `/c/<token>`: marca "abriu" e abre o cadastro do portal com o CNPJ preenchido (`#/portal/cadastro/<token>`, `GET /api/convite?t=`). `/c/<token>/sair`: para de convidar. Cadastro no portal marca "cadastrou".

## v29
- Convites: botão "Gmail" abre o Gmail no navegador já com destinatário, assunto e texto (o mailto não abria nada sem programa de e-mail). "Baixar lista para envio automático": CSV (posto, cidade, e-mail, assunto, mensagem) dos não convidados com e-mail e sem contador, para o Apps Script enviar pelo Gmail; opção de marcar como convidados (canal email-auto).

## v30
- `/p/<cnpj>`: link de convite pelo CNPJ (e-mail automático do Apps Script). Cria o convite se faltar, marca "abriu" e abre o cadastro do portal com o CNPJ. `deploy/appscript/enviar_convites.gs` lê direto a planilha `contatos_postos_RN_emails.csv` (monta assunto e texto, pula prováveis contadores, cria a coluna "enviado", função `testarComigo`).
