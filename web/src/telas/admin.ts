// Painel do administrador: aprovar postos, moderar preços, anúncios (com imagem), auditoria.
import { get, post } from "../api";
import { add, aviso, botao, campo, cartao, dataBr, el, entrada, limpar, link, litro, ocupado, reduzirFoto, seletor } from "../dom";
import { ir } from "../estado";
import { buscaCidade, cabecalho } from "../ui";

const UFS = "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split(" ");

interface Resumo {
  usuarios: number; novos_7d: number; postos: number; postos_verificados: number; pendentes: number; precos_hoje: number; suspeitos: number; cidades_hoje: number;
  atualizacoes: Record<string, string>;
  contas: { id: number; cnpj: string; razao: string; responsavel: string; email: string; telefone: string; endereco: string; bairro: string; cidade: string; uf: string; criado: number }[];
}

export async function admin(main: HTMLElement): Promise<void> {
  limpar(main);
  let est: { configurado: boolean; dentro: boolean; lembrado?: boolean };
  try { est = await get("/api/admin/estado"); } catch (e) { aviso((e as Error).message, true); ir(""); return; }
  if (!est.dentro) { entrarAdmin(main, est.configurado); return; }
  let r: Resumo;
  try { r = await get<Resumo>("/api/admin/resumo"); } catch { entrarAdmin(main, est.configurado); return; }
  add(main, cabecalho("Administrador", `Dados ANP: cadastro ${r.atualizacoes.cadastro} · pesquisa ${r.atualizacoes.levantamento}`));
  const k = (t: string, v: number | string) => add(el("div", "kpi"), el("small", null, t), el("b", null, String(v)));
  main.appendChild(add(el("div", "resumo"), k("Usuários", `${r.usuarios} (+${r.novos_7d} 7d)`), k("Preços hoje", r.precos_hoje), k("Cidades hoje", r.cidades_hoje),
    k("Postos verificados", r.postos_verificados), k("Pendentes", r.pendentes), k("Suspeitos 7d", r.suspeitos)));
  const abas = el("div", "alterna");
  const corpo = el("div");
  const telas: Record<string, () => Promise<void> | void> = {
    acessos: () => acessos(corpo), convites: () => convitesTela(corpo), postos: () => pendentes(corpo, r), precos: () => precos(corpo), anuncios: () => anuncios(corpo),
    pedidos: () => pedidos(corpo), auditoria: () => auditoria(corpo),
  };
  [["acessos", "Acessos"], ["convites", "Convites"], ["postos", "Postos"], ["precos", "Preços"], ["anuncios", "Anúncios"], ["pedidos", "Pedidos de anúncio"], ["auditoria", "Auditoria"]].forEach(([k2, t]) => {
    const b = botao(t, "", () => { abas.querySelectorAll("button").forEach((x) => x.classList.remove("ativo")); b.classList.add("ativo"); telas[k2](); });
    abas.appendChild(b);
  });
  add(main, abas, corpo);
  if (est.lembrado) main.appendChild(add(el("p", "dica"), "Este aparelho está lembrado: o painel não pede o código aqui por 30 dias. ",
    botao("Esquecer este aparelho", "mini", async () => { await post("/api/admin/esquecer", {}); aviso("Pronto: o próximo acesso pede o código."); ir(""); })));
  (abas.firstChild as HTMLButtonElement).click();
}

async function entrarAdmin(main: HTMLElement, configurado: boolean): Promise<void> {
  limpar(main);
  add(main, cabecalho("Administrador", "Acesso protegido pelo app autenticador."));
  const box = cartao();
  main.appendChild(box);
  if (!configurado) {
    const r = await post<{ qr: string; segredo: string }>("/api/admin/entrar", {});
    add(box, el("p", null, "Primeiro acesso: escaneie com o app autenticador e digite o código."), el("img", "qr", null, { src: r.qr, alt: "QR do autenticador" }),
      el("p", "dica", "Chave: " + r.segredo.replace(/(.{4})/g, "$1 ")));
  }
  const cod = entrada("text", { inputmode: "numeric", maxlength: 6, placeholder: "000000", class: "codigo" });
  const lembrar = entrada("checkbox", {}); lembrar.checked = true;
  add(box, campo("Código do autenticador", cod),
    add(el("label", "chk"), lembrar, " Lembrar este aparelho por 30 dias (não pedir o código de novo aqui)"),
    botao("Entrar", "bt", async () => {
      try { await post("/api/admin/entrar", { codigo: cod.value, lembrar: lembrar.checked }); admin(main); } catch (e) { aviso((e as Error).message, true); }
    }));
}

function pendentes(c: HTMLElement, r: Resumo): void {
  limpar(c);
  if (!r.contas.length) { c.appendChild(cartao(el("p", "dica", "Nenhum posto aguardando aprovação."))); return; }
  r.contas.forEach((x) => {
    const motivo = entrada("text", { placeholder: "Motivo (se recusar)" });
    const decidir = (acao: string) => async () => {
      try { aviso((await post<{ mensagem: string }>("/api/admin/conta", { id: x.id, acao, motivo: motivo.value })).mensagem); admin(c.parentElement as HTMLElement); }
      catch (e) { aviso((e as Error).message, true); }
    };
    c.appendChild(cartao(el("h3", null, x.razao), el("p", "dica", `CNPJ ${x.cnpj.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, "$1.$2.$3/$4-$5")} · ${x.cidade}/${x.uf} · ${x.endereco}, ${x.bairro}`),
      el("p", null, `${x.responsavel} · ${x.email} · ${x.telefone}`), el("p", "dica", "Confira o CNPJ e ligue para o telefone do posto antes de aprovar."),
      motivo, add(el("div", "duas"), botao("Aprovar", "bt", decidir("aprovar")), botao("Recusar", "perigo", decidir("recusar")))));
  });
}

async function precos(c: HTMLElement): Promise<void> {
  limpar(c);
  const r = await get<{ itens: { id: number; produto: string; preco: number; dia: string; origem: string; status: string; confirma: number; contesta: number; autor: number; posto: string; cidade: string; uf: string; rep: number }[] }>("/api/admin/precos");
  const box = cartao(el("h2", null, "Preços das pessoas (7 dias)"));
  r.itens.forEach((p) => {
    const acao = (a: Record<string, unknown>) => async () => { try { await post("/api/admin/preco", a); precos(c); } catch (e) { aviso((e as Error).message, true); } };
    box.appendChild(add(el("div", "linha-adm" + (p.status !== "ok" ? " alerta-l" : "")),
      add(el("div", null), el("b", null, `${litro(p.preco)} · ${p.produto} · ${p.posto}`), el("div", "dica", `${p.cidade}/${p.uf} · ${dataBr(p.dia)} · ${p.origem} · ${p.status} · 👍${p.confirma} 👎${p.contesta} · autor #${p.autor} (rep ${p.rep})`)),
      add(el("div", "duas"), botao(p.status === "oculto" ? "Liberar" : "Ocultar", "mini", acao({ id: p.id, acao: p.status === "oculto" ? "liberar" : "ocultar" })),
        p.autor ? botao("Bloquear autor", "mini perigo", acao({ bloquear_autor: p.autor })) : null)));
  });
  c.appendChild(box);
}

interface AnuncioAdm { id: number; tipo: string; titulo: string; texto: string; link: string; posto: number | null; posto_nome: string | null;
  uf: string | null; cidade: number | null; cidade_nome: string | null; inicio: string | null; fim: string | null; ativo: number; peso: number;
  anunciante: string; imagem_url: string; formato: string; lugar: string; ordem: number; telas: string; vistas: number | null; cliques: number | null }

// Dois tipos: "Posto em destaque" (assinatura: o posto fica sempre no bloco Patrocinado da cidade dele)
// e "Anúncio de marca" (logo/banner de qualquer empresa, nas telas como num blog, para Brasil, estado ou cidade).
async function anuncios(c: HTMLElement, editar?: AnuncioAdm): Promise<void> {
  limpar(c);
  const r = await get<{ itens: AnuncioAdm[] }>("/api/admin/anuncios");
  const ed = editar;
  const f = cartao(el("h2", null, ed ? "Editar anúncio" : "Novo anúncio"));
  const tipo = seletor([["destaque", "⭐ Posto em destaque (assinatura do posto)"], ["banner", "🏷️ Anúncio de marca (logo de qualquer empresa)"]], ed?.tipo || "banner");
  const titulo = entrada("text", { maxlength: 60, placeholder: "Nome que aparece (ex.: Arte do Sabor)" });
  const texto = entrada("text", { maxlength: 160, placeholder: "Frase curta (ex.: Bolos e salgados por encomenda)" });
  const linkI = entrada("url", { placeholder: "https://… (site, Instagram ou link do WhatsApp)" });
  const anunciante = entrada("text", { maxlength: 80, placeholder: "Quem paga (só você vê)" });
  const busca = entrada("search", { placeholder: "Posto: nome ou CNPJ" }); const sug = el("div", "sugestoes"); let postoId: number | null = ed?.posto ?? null;
  if (ed?.posto_nome) busca.value = ed.posto_nome;
  busca.addEventListener("input", async () => {
    if (busca.value.length < 3) return;
    const p = await get<{ itens: { id: number; nome: string; cidade: string; uf: string }[] }>("/api/admin/postos?q=" + encodeURIComponent(busca.value));
    limpar(sug); p.itens.forEach((x) => sug.appendChild(botao(`${x.nome} · ${x.cidade}/${x.uf}`, "sug", () => { postoId = x.id; busca.value = `${x.nome} · ${x.cidade}/${x.uf}`; limpar(sug); })));
  });
  // área do anúncio de marca: Brasil, um estado ou uma cidade (escolhida na lista, sem digitar código)
  const area = seletor([["br", "Brasil inteiro"], ["uf", "Um estado"], ["cidade", "Uma cidade"]], ed?.cidade ? "cidade" : ed?.uf ? "uf" : "br");
  const uf = seletor([["", "UF"], ...UFS.map((u) => [u, u] as [string, string])], ed?.uf || "");
  let cidade: { ibge: number; nome: string; uf: string } | null = ed?.cidade ? { ibge: ed.cidade, nome: ed.cidade_nome || "", uf: ed.uf || "" } : null;
  const cidadeEsc = el("div", "dica", cidade ? `Escolhida: ${cidade.nome}/${cidade.uf}` : "Nenhuma cidade escolhida");
  const buscaCid = buscaCidade((x) => { cidade = x; cidadeEsc.textContent = `Escolhida: ${x.nome}/${x.uf}`; }, "Buscar cidade (ex.: Baixa do Meio)");
  const ini = entrada("date"); const fim = entrada("date"); const peso = entrada("number", { min: 1, max: 10, value: 5 });
  if (ed) {
    titulo.value = ed.titulo || ""; texto.value = ed.texto || ""; linkI.value = ed.link || ""; anunciante.value = ed.anunciante || "";
    ini.value = ed.inicio || ""; fim.value = ed.fim || ""; peso.value = String(ed.peso || 5);
  }
  const img = entrada("file", { accept: "image/*" });
  // lado no computador (no celular os anúncios intercalam com os cartões) e ordem
  const lado = seletor([["auto", "Automático (alterna esquerda/direita)"], ["esquerda", "Coluna da esquerda"], ["direita", "Coluna da direita"]],
    ed?.lugar === "esquerda" || ed?.lugar === "direita" ? ed.lugar : "auto");
  const ordem = entrada("number", { min: 1, max: 50, value: ed?.ordem || 5 });
  const telasSel = new Set((ed?.telas || "lista,posto,ranking,rota").split(","));
  const telas = add(el("div", "chat-opcoes"), ...([["lista", "Lista de postos"], ["posto", "Página do posto"], ["ranking", "Ranking"], ["rota", "Viagem"]] as [string, string][]).map(([k, t]) => {
    const cb = entrada("checkbox", {}); cb.checked = telasSel.has(k);
    cb.addEventListener("change", () => { if (cb.checked) telasSel.add(k); else telasSel.delete(k); });
    return add(el("label", "chk"), cb, " " + t);
  }));
  const bt = botao(ed ? "Salvar alterações" : "Salvar anúncio", "bt", async () => {
    ocupado(bt, true);
    try {
      const a = img.files?.[0];
      const marca = tipo.value === "banner";
      if (!marca && !postoId) throw new Error("Escolha o posto na lista.");
      if (marca && area.value === "uf" && !uf.value) throw new Error("Escolha a UF.");
      if (marca && area.value === "cidade" && !cidade) throw new Error("Escolha a cidade na lista.");
      const r2 = await post<{ mensagem: string }>("/api/admin/anuncio", { id: ed?.id, tipo: tipo.value, titulo: titulo.value, texto: texto.value,
        link: linkI.value, anunciante: anunciante.value, posto: marca ? null : postoId, ativo: ed ? !!ed.ativo : true,
        uf: marca ? (area.value === "uf" ? uf.value : area.value === "cidade" ? cidade!.uf : "") : "",
        cidade: marca && area.value === "cidade" ? cidade!.ibge : "",
        inicio: ini.value, fim: fim.value, peso: peso.value, lado: lado.value, ordem: ordem.value, telas: [...telasSel].join(","),
        imagem: a ? await reduzirFoto(a, 1200, 0.9) : null });
      aviso(r2.mensagem); anuncios(c);
    } catch (e) { aviso((e as Error).message, true); } finally { ocupado(bt, false); }
  });
  const blocoPosto = add(el("div"), el("p", "dica", "O posto fica sempre no bloco “Patrocinado” da cidade dele, com pino maior no mapa, enquanto a assinatura vale. Link vazio leva à página do posto."),
    campo("Posto", add(el("div", "busca"), busca, sug)));
  const linhaUf = campo("UF", uf); const linhaCid = add(el("div"), buscaCid, cidadeEsc);
  const blocoMarca = add(el("div"), el("p", "dica", "Aparece como num blog: na lista de postos, na página do posto, no ranking e na viagem. Envie a logo (quadrada) ou um banner largo (1200×400)."),
    campo("Onde aparece", area), linhaUf, linhaCid, campo("Lado no computador", lado, "No celular os anúncios aparecem um entre cada posto; se acabarem os postos, ficam um abaixo do outro."),
    campo("Ordem (1 = aparece primeiro)", ordem), campo("Em quais telas", telas),
    campo("Peso (1-10, desempate quando dois têm a mesma ordem)", peso), campo("Logo ou banner", img));
  const trocar = () => {
    const marca = tipo.value === "banner";
    blocoPosto.hidden = marca; blocoMarca.hidden = !marca;
    linhaUf.hidden = area.value !== "uf"; linhaCid.hidden = area.value !== "cidade";
  };
  tipo.addEventListener("change", trocar); area.addEventListener("change", trocar); trocar();
  add(f, campo("Tipo", tipo), blocoPosto, campo("Nome / título", titulo), campo("Texto", texto), campo("Link (https)", linkI), campo("Anunciante", anunciante),
    blocoMarca, add(el("div", "duas"), campo("Início", ini), campo("Fim", fim)), bt, ed ? botao("Cancelar edição", "bt2", () => anuncios(c)) : null);
  c.appendChild(f);
  const l = cartao(el("h2", null, "Anúncios"));
  if (!r.itens.length) l.appendChild(el("p", "dica", "Nenhum anúncio ainda."));
  r.itens.forEach((a) => {
    const pos: Record<string, string> = { esquerda: "esquerda", direita: "direita" };
    const onde = a.tipo === "destaque" ? `posto ${a.posto_nome || a.posto} · ${a.cidade_nome || ""}/${a.uf || ""}`
      : `${a.cidade ? `${a.cidade_nome}/${a.uf}` : a.uf || "Brasil"} · ${pos[a.lugar] || "lado automático"} · ordem ${a.ordem} · ${(a.telas || "").replace(/,/g, ", ")}`;
    l.appendChild(add(el("div", "linha-adm"),
      add(el("div", "linha-adm-txt"), a.imagem_url ? el("img", "mini-logo", null, { src: a.imagem_url, alt: "" }) : null,
        add(el("div"), el("b", null, `${a.tipo === "banner" ? "🏷️" : "⭐"} ${a.titulo || a.posto_nome || "(sem título)"} ${a.ativo ? "" : "· pausado"}`),
          el("div", "dica", `${a.anunciante || "—"} · ${onde} · ${a.inicio || "…"} a ${a.fim || "…"} · ${a.vistas || 0} vistas · ${a.cliques || 0} cliques`))),
      add(el("div", "duas"), botao("Editar", "mini", () => { anuncios(c, a); window.scrollTo(0, 0); }),
        botao(a.ativo ? "Pausar" : "Ativar", "mini", async () => { await post("/api/admin/anuncio", { ...a, lado: a.lugar, ativo: !a.ativo, imagem: null }); anuncios(c); }),
        botao("Apagar", "mini perigo", async () => { if (confirm("Apagar este anúncio?")) { await post("/api/admin/anuncio", { apagar: a.id }); anuncios(c); } }))));
  });
  c.appendChild(l);
}

async function auditoria(c: HTMLElement): Promise<void> {
  limpar(c);
  const r = await get<{ itens: { quando: number; quem: string; acao: string; alvo: string }[] }>("/api/admin/auditoria");
  const box = cartao(el("h2", null, "Últimas ações"));
  r.itens.forEach((a) => box.appendChild(el("div", "linha-adm dica", `${new Date(a.quando * 1000).toLocaleString("pt-BR")} · ${a.quem} · ${a.acao} ${a.alvo || ""}`)));
  c.appendChild(box);
}

interface Acessos { hoje: { acessos: number; visitantes: number }; d7: { acessos: number; visitantes: number };
  d30: { acessos: number; visitantes: number }; total: number; dias: { dia: string; acessos: number; visitantes: number }[] }

async function acessos(c: HTMLElement): Promise<void> {
  limpar(c);
  const r = await get<Acessos>("/api/admin/acessos");
  const k = (t: string, a: { acessos: number; visitantes: number }) =>
    add(el("div", "kpi"), el("small", null, t), el("b", null, `${a.visitantes} pessoas`), el("small", null, `${a.acessos} acessos`));
  c.appendChild(add(el("div", "resumo"), k("Hoje", r.hoje), k("7 dias", r.d7), k("30 dias", r.d30),
    add(el("div", "kpi"), el("small", null, "Total desde o início"), el("b", null, `${r.total} acessos`))));
  const max = Math.max(1, ...r.dias.map((d) => d.acessos));
  const box = cartao(el("h2", null, "Últimos 30 dias"), el("p", "dica", "Pessoas = aparelhos diferentes no dia (sem guardar IP). Acessos = cada vez que o site foi aberto. Robôs e prévias de link não contam."));
  r.dias.forEach((d) => {
    const barra = el("span", "barra-acesso");
    barra.style.width = `${Math.round((d.acessos / max) * 100)}%`;
    box.appendChild(add(el("div", "linha-acesso"), el("span", "dia", d.dia.slice(8, 10) + "/" + d.dia.slice(5, 7)),
      add(el("span", "trilho"), barra), el("span", "num", `${d.visitantes} · ${d.acessos}`)));
  });
  c.appendChild(box);
}

interface Pedido { id: number; criado: number; nome: string; empresa: string; cidade: string; contato: string; tipo: string; mensagem: string; status: string }

async function pedidos(c: HTMLElement): Promise<void> {
  limpar(c);
  const r = await get<{ itens: Pedido[] }>("/api/admin/anuncie");
  const box = cartao(el("h2", null, "Pedidos de anúncio"));
  if (!r.itens.length) box.appendChild(el("p", "dica", "Nenhum pedido ainda. O formulário fica em Anuncie aqui (rodapé, menu e fim da lista de postos)."));
  r.itens.forEach((p) => {
    const so = p.contato.replace(/\D/g, "");
    const whats = !p.contato.includes("@") && so.length >= 10 ? "https://wa.me/" + (so.length <= 11 ? "55" + so : so) : "";
    const st = seletor([["novo", "Novo"], ["respondido", "Respondido"], ["fechado", "Fechado"]], p.status);
    st.addEventListener("change", async () => { try { await post("/api/admin/anuncie/status", { id: p.id, status: st.value }); aviso("Salvo."); } catch (e) { aviso((e as Error).message, true); } });
    const cont = whats ? el("a", null, "💬 " + p.contato, { href: whats, target: "_blank", rel: "noopener" })
      : p.contato.includes("@") ? el("a", null, "✉️ " + p.contato, { href: "mailto:" + p.contato }) : el("span", null, p.contato);
    box.appendChild(add(el("div", "pedido-anuncio"),
      add(el("div"), el("b", null, `${p.empresa || p.nome}`), el("span", "dica", ` · ${p.tipo} · ${p.cidade || "—"} · ${new Date(p.criado * 1000).toLocaleString("pt-BR")}`)),
      add(el("div"), el("span", null, p.nome + " — "), cont), p.mensagem ? el("p", "dica", p.mensagem) : null, st));
  });
  c.appendChild(box);
}

// ------------------------------------------------------------------ convites para os postos
interface Convite { posto: number; nome: string; razao: string; cnpj: string; bandeira: string; endereco: string; cidade: string; uf: string;
  email: string; telefone: string; contador: number; status: string; canal: string | null; link: string; sair_link: string; whats: boolean }

const TXT_PADRAO = "Olá, equipe do {posto}! Sou o Yago, de Assú, criador do Qual Posto?, site gratuito que mostra o preço do combustível posto a posto no RN. " +
  "O {posto} já aparece lá. Com um cadastro grátis, vocês mesmos informam o preço (quando mudar), ganham o selo de posto verificado e aparecem no mapa " +
  "e na rota de quem procura onde abastecer. Cadastro em 2 minutos: {link}\n\nPeguei este contato no cadastro público do CNPJ. Se não quiser mais mensagens, é só responder \"sair\".";

const ASSUNTO = (c: Convite) => `${c.nome} no Qual Posto? — preço oficial e divulgação grátis`;

function textoConvite(c: Convite): string {
  let t = TXT_PADRAO;
  try { t = localStorage.getItem("qp-convite-txt") || TXT_PADRAO; } catch { /* sem armazenamento */ }
  return t.replace(/\{posto\}/g, c.nome).replace(/\{link\}/g, c.link).replace(/\{sair\}/g, c.sair_link).replace(/\{cidade\}/g, c.cidade);
}

async function convitesTela(c: HTMLElement): Promise<void> {
  limpar(c);
  const filtroCid = entrada("text", { placeholder: "Cidade (ex.: Assú)" });
  const filtroSt = seletor([["", "Todas as situações"], ["novo", "Não convidados"], ["convidado", "Convidados"], ["abriu", "Abriram o link"],
    ["cadastrou", "Cadastraram"], ["sair", "Pediram para sair"]], "novo");
  const semCont = entrada("checkbox", {}); semCont.checked = true;
  const lista = el("div");
  const resumo = el("div", "resumo");
  // importar a planilha gerada na VM
  const arq = entrada("file", { accept: ".csv,text/csv" });
  const btImp = botao("Importar planilha", "bt2", async () => {
    const f = arq.files?.[0]; if (!f) { aviso("Escolha o arquivo contatos_postos_RN….csv", true); return; }
    ocupado(btImp, true);
    try { const r = await post<{ mensagem: string }>("/api/admin/convites/importar", { csv: await f.text() }); aviso(r.mensagem); await carregar(); }
    catch (e) { aviso((e as Error).message, true); } finally { ocupado(btImp, false); }
  });
  const txt = el("textarea", null, null, { rows: "6" }) as HTMLTextAreaElement;
  try { txt.value = localStorage.getItem("qp-convite-txt") || TXT_PADRAO; } catch { txt.value = TXT_PADRAO; }
  txt.addEventListener("change", () => { try { localStorage.setItem("qp-convite-txt", txt.value); } catch { /* */ } });
  const det = add(el("details", "cartao"), el("summary", null, "✏️ Texto do convite e importar planilha"),
    el("p", "dica", "Use {posto}, {cidade} e {link}. O texto fica salvo neste navegador."), txt,
    el("p", "dica", "Planilha: o arquivo contatos_postos_RN_emails.csv (ou contatos_postos_RN.csv) gerado na VM."), add(el("div", "duas"), arq, btImp));
  // envio automático por e-mail: baixa a lista (só quem tem e-mail, não convidado, sem contador) para o Apps Script
  const btExp = botao("⬇️ Baixar lista para envio automático (e-mail)", "bt2", async () => {
    const r = await get<{ itens: Convite[] }>(`/api/admin/convites?uf=RN&status=novo&sem_contador=1&cidade=${encodeURIComponent(filtroCid.value)}`);
    const lin = r.itens.filter((x) => x.email);
    if (!lin.length) { aviso("Nenhum posto com e-mail para convidar nesse filtro.", true); return; }
    const esc = (v: string) => `"${String(v).replace(/"/g, '""')}"`;
    const csv = ["posto_id;posto;cidade;email;assunto;mensagem;enviado"].concat(lin.map((x) =>
      [x.posto, x.nome, x.cidade, x.email, ASSUNTO(x), textoConvite(x), ""].map((v) => esc(String(v))).join(";"))).join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8" }));
    a.download = `convites-email-${new Date().toISOString().slice(0, 10)}.csv`; a.click();
    if (confirm(`Lista com ${lin.length} postos baixada. Marcar esses postos como "convidado por e-mail"? (faça isso quando for rodar o envio)`)) {
      for (const x of lin) await post("/api/admin/convites/marcar", { posto: x.posto, status: "convidado", canal: "email-auto" });
      aviso("Marcados."); await carregar();
    }
  });
  det.appendChild(add(el("div"), el("p", "dica", "Envio automático: baixe a lista, cole numa planilha do Google e rode o script do Apps Script (até ~90 por dia pelo seu Gmail)."), btExp));
  add(c, resumo, det, cartao(add(el("div", "duas"), filtroCid, filtroSt),
    add(el("label", "chk"), semCont, " Esconder contatos que parecem ser de contador (repetidos ou de escritório)"),
    botao("Filtrar", "bt2", () => carregar())), lista);

  async function carregar(): Promise<void> {
    limpar(lista);
    const r = await get<{ itens: Convite[]; resumo: Record<string, number>; total: number }>(
      `/api/admin/convites?uf=RN&cidade=${encodeURIComponent(filtroCid.value)}&status=${filtroSt.value}&sem_contador=${semCont.checked ? 1 : 0}`);
    const k = (t: string, v: number) => add(el("div", "kpi"), el("small", null, t), el("b", null, String(v)));
    limpar(resumo).append(k("Postos na lista", r.total), k("Convidados", r.resumo.convidado + r.resumo.abriu + r.resumo.cadastrou),
      k("Abriram o link", r.resumo.abriu + r.resumo.cadastrou), k("Cadastraram", r.resumo.cadastrou));
    if (!r.total) { lista.appendChild(cartao(el("p", "dica", "Importe a planilha de contatos para começar."))); return; }
    if (!r.itens.length) { lista.appendChild(cartao(el("p", "dica", "Nenhum posto com esse filtro."))); return; }
    const box = cartao(el("p", "dica", `${r.itens.length} posto(s). Envie um por um: o botão abre o WhatsApp ou o e-mail com o texto pronto e marca como convidado.`));
    r.itens.forEach((cv) => {
      const marcar = (canal: string) => post("/api/admin/convites/marcar", { posto: cv.posto, status: "convidado", canal }).catch(() => undefined);
      const fone = cv.telefone ? `(${cv.telefone.slice(0, 2)}) ${cv.telefone.slice(2, -4)}-${cv.telefone.slice(-4)}` : "";
      const bts = el("div", "duas-bts");
      if (cv.whats) bts.appendChild(link("💬 WhatsApp", `https://wa.me/55${cv.telefone}?text=${encodeURIComponent(textoConvite(cv))}`, "mini", true));
      else if (cv.telefone) bts.appendChild(link("📞 Ligar (fixo)", `tel:+55${cv.telefone}`, "mini"));
      // Gmail no navegador (o "mailto" não abre nada quando o computador não tem programa de e-mail)
      if (cv.email) bts.appendChild(link("✉️ Gmail", `https://mail.google.com/mail/?view=cm&fs=1&to=${encodeURIComponent(cv.email)}&su=${encodeURIComponent(ASSUNTO(cv))}&body=${encodeURIComponent(textoConvite(cv))}`, "mini", true));
      bts.appendChild(link("🖨️ Carta", `#/admin/carta/${cv.posto}`, "mini"));
      bts.querySelectorAll("a").forEach((a) => a.addEventListener("click", () => { if (!a.textContent?.includes("Carta")) void marcar(a.textContent?.includes("Gmail") ? "email" : "whatsapp"); }));
      const st = seletor([["novo", "Não convidado"], ["convidado", "Convidado"], ["abriu", "Abriu o link"], ["cadastrou", "Cadastrou"], ["sair", "Pediu para sair"]], cv.status);
      st.addEventListener("change", async () => { await post("/api/admin/convites/marcar", { posto: cv.posto, status: st.value }); aviso("Salvo."); });
      const lk = botao("Copiar link", "mini", async () => { try { await navigator.clipboard.writeText(cv.link); aviso("Link copiado."); } catch { aviso(cv.link); } });
      bts.appendChild(lk);
      box.appendChild(add(el("div", "pedido-anuncio" + (cv.contador ? " contador" : "")),
        add(el("div"), el("b", null, cv.nome), el("span", "dica", ` · ${cv.cidade} · ${cv.bandeira || ""}`)),
        el("div", "dica", [fone, cv.email, cv.contador ? "⚠️ parece contador" : "", cv.canal ? `enviado por ${cv.canal}` : ""].filter(Boolean).join(" · ") || "sem contato"),
        bts, st));
    });
    lista.appendChild(box);
  }
  await carregar();
}

// Carta para imprimir (Ctrl+P) e entregar no posto, com QR code do link de convite.
export async function cartaConvite(main: HTMLElement, posto: number): Promise<void> {
  limpar(main);
  let d: { nome: string; endereco: string; cidade: string; uf: string; link: string; qr: string };
  try { d = await get("/api/admin/convites/carta?posto=" + posto); } catch (e) { aviso((e as Error).message, true); return; }
  add(main, add(el("div", "carta-convite"),
    el("p", "carta-de", "Qual Posto? · qualposto.usefinai.com.br"),
    el("h1", null, `Convite para ${d.nome}`), el("p", "dica", `${d.endereco} · ${d.cidade}/${d.uf}`),
    el("p", null, "O Qual Posto? é um site gratuito que mostra o preço do combustível posto a posto no RN. O seu posto já aparece lá."),
    el("p", null, "Com um cadastro grátis, vocês mesmos informam o preço (quando mudar), ganham o selo de posto verificado e aparecem no mapa e na rota de quem procura onde abastecer."),
    add(el("div", "carta-qr"), el("img", null, null, { src: d.qr, alt: "QR code do cadastro" }),
      add(el("div"), el("b", null, "Aponte a câmera do celular"), el("p", null, "ou acesse:"), el("code", null, d.link))),
    el("p", "dica", "Dúvidas: responda pelo site, em Anuncie aqui."),
    add(el("div", "nao-imprimir"), botao("🖨️ Imprimir", "bt", () => window.print()), botao("Voltar", "bt2", () => ir("admin")))));
}
