// Painel do administrador: aprovar postos, moderar preços, anúncios (com imagem), auditoria.
import { get, post } from "../api";
import { add, aviso, botao, campo, cartao, dataBr, el, entrada, limpar, litro, ocupado, reduzirFoto, seletor } from "../dom";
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
    acessos: () => acessos(corpo), postos: () => pendentes(corpo, r), precos: () => precos(corpo), anuncios: () => anuncios(corpo),
    pedidos: () => pedidos(corpo), auditoria: () => auditoria(corpo),
  };
  [["acessos", "Acessos"], ["postos", "Postos"], ["precos", "Preços"], ["anuncios", "Anúncios"], ["pedidos", "Pedidos de anúncio"], ["auditoria", "Auditoria"]].forEach(([k2, t]) => {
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
  // posição e telas do anúncio de marca
  const lugar = seletor([["lista", "Entre os postos"], ["topo", "No topo, antes dos postos"], ["lateral", "Na lateral (computador; no celular vai para o fim)"],
    ["fim", "No fim da lista"]], ed?.lugar || "lista");
  const ordem = entrada("number", { min: 1, max: 50, value: ed?.ordem || 3 });
  const linhaOrdem = campo("Depois de qual posto (nº)", ordem, "Ex.: 3 = entre o 3º e o 4º posto. Se a cidade tiver menos postos, vai para o fim.");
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
        inicio: ini.value, fim: fim.value, peso: peso.value, lugar: lugar.value, ordem: ordem.value, telas: [...telasSel].join(","),
        imagem: a ? await reduzirFoto(a, 1200, 0.9) : null });
      aviso(r2.mensagem); anuncios(c);
    } catch (e) { aviso((e as Error).message, true); } finally { ocupado(bt, false); }
  });
  const blocoPosto = add(el("div"), el("p", "dica", "O posto fica sempre no bloco “Patrocinado” da cidade dele, com pino maior no mapa, enquanto a assinatura vale. Link vazio leva à página do posto."),
    campo("Posto", add(el("div", "busca"), busca, sug)));
  const linhaUf = campo("UF", uf); const linhaCid = add(el("div"), buscaCid, cidadeEsc);
  const blocoMarca = add(el("div"), el("p", "dica", "Aparece como num blog: na lista de postos, na página do posto, no ranking e na viagem. Envie a logo (quadrada) ou um banner largo (1200×400)."),
    campo("Onde aparece", area), linhaUf, linhaCid, campo("Posição na tela", lugar), linhaOrdem, campo("Em quais telas", telas),
    campo("Peso (1-10, desempate quando dois anúncios pedem o mesmo lugar)", peso), campo("Logo ou banner", img));
  const trocar = () => {
    const marca = tipo.value === "banner";
    blocoPosto.hidden = marca; blocoMarca.hidden = !marca;
    linhaUf.hidden = area.value !== "uf"; linhaCid.hidden = area.value !== "cidade"; linhaOrdem.hidden = lugar.value !== "lista";
  };
  tipo.addEventListener("change", trocar); area.addEventListener("change", trocar); lugar.addEventListener("change", trocar); trocar();
  add(f, campo("Tipo", tipo), blocoPosto, campo("Nome / título", titulo), campo("Texto", texto), campo("Link (https)", linkI), campo("Anunciante", anunciante),
    blocoMarca, add(el("div", "duas"), campo("Início", ini), campo("Fim", fim)), bt, ed ? botao("Cancelar edição", "bt2", () => anuncios(c)) : null);
  c.appendChild(f);
  const l = cartao(el("h2", null, "Anúncios"));
  if (!r.itens.length) l.appendChild(el("p", "dica", "Nenhum anúncio ainda."));
  r.itens.forEach((a) => {
    const pos: Record<string, string> = { topo: "topo", lista: `depois do ${a.ordem}º posto`, lateral: "lateral", fim: "fim" };
    const onde = a.tipo === "destaque" ? `posto ${a.posto_nome || a.posto} · ${a.cidade_nome || ""}/${a.uf || ""}`
      : `${a.cidade ? `${a.cidade_nome}/${a.uf}` : a.uf || "Brasil"} · ${pos[a.lugar] || "lista"} · ${(a.telas || "").replace(/,/g, ", ")}`;
    l.appendChild(add(el("div", "linha-adm"),
      add(el("div", "linha-adm-txt"), a.imagem_url ? el("img", "mini-logo", null, { src: a.imagem_url, alt: "" }) : null,
        add(el("div"), el("b", null, `${a.tipo === "banner" ? "🏷️" : "⭐"} ${a.titulo || a.posto_nome || "(sem título)"} ${a.ativo ? "" : "· pausado"}`),
          el("div", "dica", `${a.anunciante || "—"} · ${onde} · ${a.inicio || "…"} a ${a.fim || "…"} · ${a.vistas || 0} vistas · ${a.cliques || 0} cliques`))),
      add(el("div", "duas"), botao("Editar", "mini", () => { anuncios(c, a); window.scrollTo(0, 0); }),
        botao(a.ativo ? "Pausar" : "Ativar", "mini", async () => { await post("/api/admin/anuncio", { ...a, ativo: !a.ativo, imagem: null }); anuncios(c); }),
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
