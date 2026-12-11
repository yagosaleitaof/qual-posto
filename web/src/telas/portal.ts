// Portal do posto: entrar (e-mail + senha + autenticador), cadastro com CNPJ, preços do dia, dados, estatísticas.
import { get, post } from "../api";
import { add, aviso, botao, campo, cartao, el, entrada, limpar, link, litro, ocupado } from "../dom";
import { antiRobo, criarMapa } from "../estado";
import { cabecalho, grafico } from "../ui";

interface Painel {
  precisa_ativar?: boolean;
  conta: { razao: string; responsavel: string; email: string };
  posto: { id: number; razao: string; fantasia: string; bandeira: string; endereco: string; bairro: string; telefone: string; horario: string;
    lat: number | null; lng: number | null; servicos: string[]; cidade: { nome: string; uf: string; lat: number; lng: number } };
  precos: { produto: string; nome: string; meu: number | null; meu_dia: string | null; vigente: number | null; fonte: string | null }[];
  ultima_br: string; estatisticas: Record<string, number>; serie: { dia: string; tipo: string; n: number }[];
  avaliacao: { media: number | null; n: number }; servicos_opcoes: Record<string, string>;
}

function cor(c: string): HTMLElement { const i = el("i"); i.style.background = c; return i; }

export async function portal(main: HTMLElement, convite?: string): Promise<void> {
  limpar(main);
  if (convite) { telaCadastro(main, convite); return; }
  let d: Painel | null = null;
  try { d = await get<Painel>("/api/portal"); } catch { d = null; }
  if (!d) { telaEntrar(main); return; }
  if (d.precisa_ativar) { telaAtivar(main); return; }
  painel(main, d);
}

function telaEntrar(main: HTMLElement): void {
  add(main, cabecalho("Portal do posto", "Atualize seus preços todos os dias e apareça para quem procura."));
  const box = cartao();
  main.appendChild(box);
  const email = entrada("email", { autocomplete: "username" });
  const senha = entrada("password", { autocomplete: "current-password" });
  const cod = entrada("text", { inputmode: "numeric", maxlength: 6, autocomplete: "one-time-code", placeholder: "000000" });
  const linhaCod = campo("Código do app autenticador", cod);
  linhaCod.hidden = true;
  const ts = el("div", "ts");
  const robo = antiRobo(ts);
  const bt = botao("Entrar", "bt", async () => {
    ocupado(bt, true);
    try {
      const r = await post<{ precisa_codigo?: boolean }>("/api/portal/entrar", { email: email.value.trim(), senha: senha.value, codigo: cod.value, turnstile: robo.token() });
      if (r.precisa_codigo) { linhaCod.hidden = false; cod.focus(); aviso("Digite o código do app autenticador."); robo.reset(); return; }
      portal(main);
    } catch (e) { aviso((e as Error).message, true); robo.reset(); } finally { ocupado(bt, false); }
  });
  add(box, el("h2", null, "Entrar"), campo("E-mail", email), campo("Senha", senha), linhaCod, ts, bt);
  main.appendChild(cartao(el("h2", null, "Ainda não tem cadastro?"), el("p", "dica", "Grátis. Precisa do CNPJ autorizado pela ANP. Conferimos os dados antes de liberar."),
    botao("Cadastrar meu posto", "bt2", () => telaCadastro(main))));
}

function telaCadastro(main: HTMLElement, convite?: string): void {
  limpar(main);
  add(main, cabecalho("Cadastrar posto", "O CNPJ precisa estar no cadastro de postos autorizados da ANP."));
  const cnpj = entrada("text", { inputmode: "numeric", placeholder: "00.000.000/0000-00" });
  if (convite) {
    // veio pelo link do convite: CNPJ já preenchido e o que o posto ganha
    get<{ cnpj: string; nome: string }>("/api/convite?t=" + encodeURIComponent(convite)).then((c) => {
      cnpj.value = c.cnpj.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, "$1.$2.$3/$4-$5");
      main.insertBefore(cartao(el("h3", null, `Convite para ${c.nome}`),
        add(el("ul", "lista-simples"), el("li", null, "Grátis: vocês mesmos informam o preço, quando mudar."),
          el("li", null, "Selo de posto verificado e preço oficial no lugar do informado por terceiros."),
          el("li", null, "Aparece no mapa e na rota de quem procura onde abastecer.")),
        el("p", "dica", "Preencha abaixo. Conferimos os dados e liberamos o acesso por e-mail.")), main.children[1] || null);
    }).catch(() => undefined);
  }
  const resp = entrada("text", { autocomplete: "name" });
  const email = entrada("email", { autocomplete: "email" });
  const tel = entrada("tel", { autocomplete: "tel", placeholder: "(84) 99999-0000" });
  const senha = entrada("password", { autocomplete: "new-password" });
  const aceito = entrada("checkbox");
  const ts = el("div", "ts");
  const robo = antiRobo(ts);
  const bt = botao("Enviar cadastro", "bt", async () => {
    ocupado(bt, true);
    try {
      const r = await post<{ mensagem: string }>("/api/portal/cadastro", { cnpj: cnpj.value, responsavel: resp.value, email: email.value.trim(), telefone: tel.value,
        senha: senha.value, aceito: aceito.checked, turnstile: robo.token() });
      limpar(main).appendChild(cartao(el("div", "grande", "✅"), el("h2", null, "Cadastro enviado"), el("p", null, r.mensagem)));
    } catch (e) { aviso((e as Error).message, true); robo.reset(); } finally { ocupado(bt, false); }
  });
  main.appendChild(cartao(campo("CNPJ do posto", cnpj), campo("Nome completo do responsável", resp), campo("E-mail", email), campo("Telefone com DDD", tel),
    campo("Senha", senha, "Mínimo 10 caracteres. Misture letras, números e símbolos."),
    add(el("label", "check"), aceito, el("span", null, "Li e aceito os "), link("termos de uso", "/termos", "", true), el("span", null, " e a "),
      link("política de privacidade", "/privacidade", "", true), el("span", null, ".")), ts, bt,
    botao("Já tenho cadastro", "link-bt", () => portal(main))));
}

async function telaAtivar(main: HTMLElement): Promise<void> {
  limpar(main);
  add(main, cabecalho("Verificação em duas etapas", "Obrigatória para proteger os preços do seu posto."));
  const box = cartao(el("p", null, "1. Instale um app autenticador (Google Authenticator, Microsoft Authenticator ou Authy)."),
    el("p", null, "2. Escaneie o QR code abaixo com o app."), el("p", null, "3. Digite o código de 6 dígitos que aparecer."));
  main.appendChild(box);
  try {
    const r = await post<{ qr: string; segredo: string }>("/api/portal/totp/iniciar");
    add(box, el("img", "qr", null, { src: r.qr, alt: "QR code do autenticador" }), el("p", "dica", "Não consegue escanear? Digite a chave: " + r.segredo.replace(/(.{4})/g, "$1 ")));
  } catch (e) { aviso((e as Error).message, true); }
  const cod = entrada("text", { inputmode: "numeric", maxlength: 6, placeholder: "000000", class: "codigo" });
  const bt = botao("Ativar", "bt", async () => {
    try { await post("/api/portal/totp/ativar", { codigo: cod.value }); aviso("Pronto! Duas etapas ativadas."); portal(main); } catch (e) { aviso((e as Error).message, true); }
  });
  add(box, campo("Código", cod), bt);
}

function painel(main: HTMLElement, d: Painel): void {
  add(main, cabecalho(d.posto.fantasia || d.posto.razao, `${d.posto.cidade.nome}/${d.posto.cidade.uf} · ${d.ultima_br ? "seus preços: " + d.ultima_br : "você ainda não informou preços"}`,
    botao("Sair", "bt2", async () => { await post("/api/sair"); portal(main); })));
  const est = d.estatisticas;
  main.appendChild(add(el("div", "resumo"), add(el("div", "kpi"), el("small", null, "Apareceu em buscas (30 dias)"), el("b", null, String(est.aparicao))),
    add(el("div", "kpi"), el("small", null, "Visitas na página"), el("b", null, String(est.pagina))),
    add(el("div", "kpi"), el("small", null, "Rotas (Maps + Waze)"), el("b", null, String(est.maps + est.waze))),
    add(el("div", "kpi"), el("small", null, "Avaliação"), el("b", null, d.avaliacao.media ? `★ ${d.avaliacao.media} (${d.avaliacao.n})` : "—"))));

  const pr = cartao(el("h2", null, "Preços de hoje"), el("p", "dica", "Atualize quando mudar. Se não atualizar, o preço anterior continua, com a data dele."));
  const campos: [string, HTMLInputElement][] = d.precos.map((p) => {
    const i = entrada("text", { inputmode: "decimal", placeholder: p.meu ? p.meu.toFixed(3).replace(".", ",") : "não vende" });
    pr.appendChild(campo(`${p.nome}${p.meu_dia ? ` (último: ${litro(p.meu)} em ${p.meu_dia.slice(8, 10)}/${p.meu_dia.slice(5, 7)})` : ""}`, i));
    return [p.produto, i];
  });
  const bt = botao("Publicar preços de hoje", "bt", async () => {
    const itens = campos.filter(([, i]) => i.value.trim()).map(([k, i]) => ({ produto: k, preco: i.value }));
    if (!itens.length) { aviso("Preencha os preços que mudaram.", true); return; }
    ocupado(bt, true);
    try { aviso((await post<{ mensagem: string }>("/api/portal/precos", { itens })).mensagem); portal(main); } catch (e) { aviso((e as Error).message, true); } finally { ocupado(bt, false); }
  });
  pr.appendChild(bt);
  main.appendChild(pr);

  const tipos: [string, string][] = [["aparicao", "#0e7490"], ["pagina", "#d97706"], ["maps", "#16a34a"]];
  const series = tipos.map(([t, cor]) => ({ nome: t, cor, pts: d.serie.filter((s) => s.tipo === t).map((s) => [s.dia, s.n] as [string, number]) })).filter((s) => s.pts.length);
  if (series.length) {
    const g = cartao(el("h2", null, "Movimento (30 dias)"), grafico(series, 130));
    g.appendChild(add(el("div", "legenda"), ...series.map((s) => add(el("span", null), cor(s.cor),
      ({ aparicao: "Buscas", pagina: "Visitas", maps: "Rotas no Maps" } as Record<string, string>)[s.nome]))));
    main.appendChild(g);
  }

  const dd = cartao(el("h2", null, "Dados do posto"));
  const fant = entrada("text", { value: d.posto.fantasia || "", maxlength: 60 });
  const tel = entrada("tel", { value: d.posto.telefone || "" });
  const hor = entrada("text", { value: d.posto.horario || "", placeholder: "ex.: todos os dias, 6h às 22h", maxlength: 60 });
  const serv = el("div", "chips leve");
  const marcados = new Set(d.posto.servicos);
  Object.entries(d.servicos_opcoes).forEach(([k, t]) => {
    const b = botao(t, "chip" + (marcados.has(k) ? " ativo" : ""), () => { if (marcados.has(k)) marcados.delete(k); else marcados.add(k); b.classList.toggle("ativo"); });
    serv.appendChild(b);
  });
  let ll: [number, number] | null = d.posto.lat && d.posto.lng ? [d.posto.lat, d.posto.lng] : null;
  const caixa = el("div", "mapa pequeno");
  add(dd, campo("Nome no site (fantasia)", fant), campo("Telefone", tel), campo("Horário", hor), el("span", "rotulo", "Serviços"), serv,
    el("span", "rotulo", "Localização: arraste o pino ou toque no mapa"), caixa);
  criarMapa(caixa, ll ? ll[0] : d.posto.cidade.lat, ll ? ll[1] : d.posto.cidade.lng, ll ? 17 : 14)
    .then((m) => m.pino(ll ? ll[0] : d.posto.cidade.lat, ll ? ll[1] : d.posto.cidade.lng, (a, b) => { ll = [a, b]; })).catch(() => undefined);
  const bs = botao("Salvar dados", "bt2", async () => {
    try { aviso((await post<{ mensagem: string }>("/api/portal/dados", { fantasia: fant.value, telefone: tel.value, horario: hor.value, servicos: [...marcados],
      lat: ll ? ll[0] : null, lng: ll ? ll[1] : null })).mensagem); } catch (e) { aviso((e as Error).message, true); }
  });
  dd.appendChild(bs);
  main.appendChild(dd);

  const ds = cartao(el("h2", null, "Quer aparecer em destaque?"), el("p", "dica", "Seu posto no topo da cidade, marcado como Patrocinado. Mande uma mensagem e retornamos."));
  const msg = el("textarea", null, null, { rows: 3, maxlength: 500, placeholder: "Conte o que você quer (cidade, período…)" });
  add(ds, msg, botao("Pedir destaque", "bt2", async () => {
    try { aviso((await post<{ mensagem: string }>("/api/portal/destaque", { mensagem: msg.value })).mensagem); msg.value = ""; } catch (e) { aviso((e as Error).message, true); }
  }));
  main.appendChild(ds);

  const sg = cartao(el("h2", null, "Trocar senha"));
  const at = entrada("password", { autocomplete: "current-password" }); const nv = entrada("password", { autocomplete: "new-password" });
  add(sg, campo("Senha atual", at), campo("Nova senha", nv), botao("Trocar", "bt2", async () => {
    try { aviso((await post<{ mensagem: string }>("/api/portal/senha", { atual: at.value, nova: nv.value })).mensagem); portal(main); } catch (e) { aviso((e as Error).message, true); }
  }));
  main.appendChild(sg);
}
