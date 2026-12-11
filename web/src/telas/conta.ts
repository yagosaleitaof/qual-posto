// Entrar (código no e-mail) e Minha conta (favoritos, alertas, notificações, dados, apagar).
import { get, post } from "../api";
import { add, aviso, botao, campo, cartao, el, entrada, limpar, link, ocupado, reduzirFoto, seletor } from "../dom";
import { E, PRODUTOS, antiRobo, carregarPublico, ir, sessaoMudou } from "../estado";
import type { Cidade, PostoLista } from "../tipos";
import { buscaCidade, cabecalho, cartaoPosto } from "../ui";
import { estrelasTxt } from "./ranking";
import { cartaoAparencia } from "../tema";
import { instalar, podeInstalar } from "../instalar";

export function entrar(main: HTMLElement, voltar = ""): void {
  limpar(main);
  add(main, add(el("div", "entrar"), el("div", "logo-grande", "⛽"), el("h1", null, E.pub?.site || "Qual Posto?"),
    el("p", "sub", "O preço do combustível na sua cidade, informado por quem abastece. Grátis.")));
  const box = cartao();
  main.appendChild(box);
  let email = "";
  passo1();

  function passo1(): void {
    limpar(box);
    const inp = entrada("email", { placeholder: "seu@email.com", autocomplete: "email", inputmode: "email", required: true });
    const ts = el("div", "ts");
    const robo = antiRobo(ts);
    const bt = botao("Receber código", "bt", async () => {
      ocupado(bt, true, "Enviando…");
      try {
        const r = await post<{ novo: boolean; mensagem: string }>("/api/entrar/codigo", { email: inp.value.trim(), turnstile: robo.token() });
        email = inp.value.trim(); aviso(r.mensagem); passo2(r.novo);
      } catch (e) { aviso((e as Error).message, true); robo.reset(); } finally { ocupado(bt, false); }
    });
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") bt.click(); });
    add(box, el("h2", null, "Entrar ou criar conta"), el("p", "dica", "Sem senha: enviamos um código para o seu e-mail."), campo("E-mail", inp), ts, bt);
    inp.focus();
  }

  function passo2(novo: boolean): void {
    limpar(box);
    const cod = entrada("text", { inputmode: "numeric", autocomplete: "one-time-code", maxlength: 6, placeholder: "000000", class: "codigo" });
    const aceito = entrada("checkbox");
    let feito = false;
    const bt = botao(novo ? "Criar conta" : "Entrar", "bt", async () => {
      if (feito || bt.disabled) return;
      ocupado(bt, true);
      try {
        await post("/api/entrar", { email, codigo: cod.value.trim(), aceito: aceito.checked });
        feito = true;
        await carregarPublico();
        sessaoMudou(voltar || "");
      } catch (e) { aviso((e as Error).message, true); } finally { ocupado(bt, false); }
    });
    cod.addEventListener("input", () => { cod.value = cod.value.replace(/\D/g, ""); if (cod.value.length === 6 && (!novo || aceito.checked)) bt.click(); });
    add(box, el("h2", null, "Digite o código"), el("p", "dica", `Enviado para ${email}. Confira também o spam.`), campo("Código de 6 dígitos", cod));
    if (novo) {
      const l = add(el("label", "check"), aceito, el("span", null, "Li e aceito os "), link("termos de uso", "/termos", "", true), el("span", null, " e a "),
        link("política de privacidade", "/privacidade", "", true), el("span", null, "."));
      box.appendChild(l);
    }
    add(box, bt, botao("Trocar e-mail", "link-bt", passo1));
    cod.focus();
  }
}

export async function conta(main: HTMLElement): Promise<void> {
  limpar(main);
  if (!E.pub?.eu) { ir("entrar"); return; }
  const d = await get<{ favoritos: PostoLista[]; alertas: { id: number; nome: string; uf: string; produto: string; limite: number | null }[]; rep: number; informados: number;
    ranking: { pontos: number; estrelas: number; nivel: string; proximo: number | null; apelido: string; nome: string; oculto: boolean; foto: string; posicao_geral: number | null; participantes: number } }>(
    "/api/meus?produto=" + E.produto);
  const rk = d.ranking;
  add(main, cabecalho("Minha conta", `${d.informados} preço(s) informado(s)`,
    botao("Sair", "bt2", async () => { await post("/api/sair"); await carregarPublico(); sessaoMudou(""); })));
  const card = cartao(add(el("div", "meu-rank"), el("div", "pos-grande", rk.posicao_geral ? `${rk.posicao_geral}º` : "—"),
    add(el("div", null), el("b", null, `${rk.nome} · ${rk.nivel}`), el("div", "estrelas-rk", estrelasTxt(rk.estrelas)),
      el("div", "dica", `${rk.pontos.toLocaleString("pt-BR")} pontos` + (rk.proximo ? ` · faltam ${(rk.proximo - rk.pontos).toLocaleString("pt-BR")} para a próxima estrela` : "")))));
  const arq = entrada("file", { accept: "image/*", hidden: true });
  const av = avatar(rk.foto, rk.nome, true);
  arq.addEventListener("change", async () => {
    const f = arq.files?.[0]; if (!f) return;
    try { const r = await post<{ foto: string; mensagem: string }>("/api/eu/foto", { img: await reduzirFoto(f, 800, 0.9) }); aviso(r.mensagem); conta(main); }
    catch (e) { aviso((e as Error).message, true); }
  });
  card.prepend(add(el("div", "foto-linha"), av, add(el("div", "bts"), botao(rk.foto ? "Trocar foto" : "Adicionar foto", "bt2", () => arq.click()),
    rk.foto ? botao("Remover", "mini", async () => { await post("/api/eu/foto", { apagar: true }); conta(main); }) : null), arq));
  const ap = entrada("text", { value: rk.apelido, maxlength: 20, placeholder: "ex.: Caçador de Assú" });
  const oc = entrada("checkbox"); oc.checked = rk.oculto;
  add(card, campo("Apelido no ranking", ap, "Aparece no ranking e ao lado dos preços que você informar. Sem apelido, aparece \"Colaborador\" e um código."),
    add(el("label", "check"), oc, el("span", null, "Não quero aparecer no ranking nem ao lado dos meus preços")),
    add(el("div", "duas"), botao("Salvar", "bt2", async () => {
      try { await post("/api/eu/apelido", { apelido: ap.value, oculto: oc.checked }); aviso("Salvo."); conta(main); } catch (e) { aviso((e as Error).message, true); }
    }), botao("Ver ranking", "bt2", () => ir("ranking"))));
  main.appendChild(card);
  if (E.pub.eu.admin) main.appendChild(cartao(botao("Painel do administrador", "bt2", () => ir("admin"))));

  const fav = cartao(el("h2", null, "Postos favoritos"));
  if (!d.favoritos.length) fav.appendChild(el("p", "dica", "Toque em ☆ Favoritar na página de um posto."));
  d.favoritos.forEach((p) => fav.appendChild(cartaoPosto(p, (id) => ir("posto/" + id), null)));
  main.appendChild(fav);

  const al = cartao(el("h2", null, "Alertas de preço"), el("p", "dica", "Avisamos (1x por dia) quando aparecer preço de hoje na cidade, abaixo do valor que você escolher."));
  d.alertas.forEach((a) => al.appendChild(add(el("div", "linha-al"), el("span", null, `${a.nome}/${a.uf} · ${E.pub?.produtos[a.produto] || a.produto}` + (a.limite ? ` até R$ ${a.limite.toFixed(2).replace(".", ",")}` : "")),
    botao("Apagar", "mini", async () => { await post("/api/alerta", { apagar: a.id }); conta(main); }))));
  let cid: Cidade | null = E.cidade;
  const prod = seletor(PRODUTOS, E.produto);
  const lim = entrada("text", { inputmode: "decimal", placeholder: "ex.: 6,10 (opcional)" });
  add(al, buscaCidade((c) => { cid = c; }, E.cidade ? `${E.cidade.nome}/${E.cidade.uf}` : "Cidade"), add(el("div", "duas"), campo("Combustível", prod), campo("Avisar até", lim)),
    botao("Criar alerta", "bt2", async () => {
      if (!cid) { aviso("Escolha a cidade.", true); return; }
      try { const r = await post<{ mensagem: string }>("/api/alerta", { cidade: cid.ibge, produto: prod.value, limite: lim.value }); aviso(r.mensagem); await ativarPush(); conta(main); }
      catch (e) { aviso((e as Error).message, true); }
    }));
  main.appendChild(al);

  const priv = cartao(el("h2", null, "Privacidade"), el("p", "dica", "Guardamos só um código do seu e-mail (não o e-mail em si) e o que você informou. Seus preços aparecem só com o seu apelido (ou um código)."));
  add(priv, botao("Baixar meus dados", "bt2", async () => {
    const j = await get("/api/eu/dados");
    const a = el("a", null, null, { href: URL.createObjectURL(new Blob([JSON.stringify(j, null, 2)], { type: "application/json" })), download: "meus-dados.json" });
    a.click();
  }), botao("Sair", "bt2", async () => { await post("/api/sair"); await carregarPublico(); sessaoMudou(""); }),
  botao("Apagar minha conta", "perigo", async () => {
    const t = prompt("Isso apaga sua conta, favoritos, alertas e avaliações. Digite APAGAR para confirmar.");
    if (t !== "APAGAR") return;
    try { const r = await post<{ mensagem: string }>("/api/eu/apagar", { confirmar: t }); aviso(r.mensagem); await carregarPublico(); sessaoMudou(""); }
    catch (e) { aviso((e as Error).message, true); }
  }));
  main.appendChild(priv);
  main.appendChild(cartaoAparencia());
  main.appendChild(await cartaoAparelhos(main));
  if (podeInstalar()) {
    const ci = cartao(el("h2", null, "📲 Instalar o app"), el("p", "dica", "Coloque o Qual Posto? na tela inicial e abra como um aplicativo."));
    const div = el("div"); ci.appendChild(div);
    ci.appendChild(botao("Instalar app", "bt", () => instalar(ci)));
    main.appendChild(ci);
  }
}

async function cartaoAparelhos(main: HTMLElement): Promise<HTMLElement> {
  const c = cartao(el("h2", null, "🔐 Aparelhos conectados"), el("p", "dica", "Onde sua conta está aberta. Desconecte o que você não reconhece."));
  try {
    const r = await get<{ itens: { id: string; aparelho: string; criado: number; ultimo: number; atual: boolean }[] }>("/api/eu/aparelhos");
    r.itens.forEach((a) => c.appendChild(add(el("div", "aparelho"),
      add(el("div", null), el("b", null, a.aparelho + (a.atual ? " (este)" : "")),
        el("div", "dica", "último acesso " + new Date(a.ultimo * 1000).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }))),
      a.atual ? null : botao("Desconectar", "mini perigo", async () => { await post("/api/eu/aparelhos/sair", { id: a.id }); aviso("Aparelho desconectado."); conta(main); }))));
    if (r.itens.length > 1) c.appendChild(botao("Desconectar todos os outros", "perigo", async () => {
      const x = await post<{ mensagem: string }>("/api/eu/aparelhos/sair", { outros: true }); aviso(x.mensagem); conta(main);
    }));
  } catch { /* sem lista */ }
  return c;
}

export function avatar(foto: string, nome: string, grande = false): HTMLElement {
  if (foto) return el("img", "avatar" + (grande ? " grande" : ""), null, { src: foto, alt: "", loading: "lazy" });
  const ini = (nome || "?").replace(/^Colaborador\s+/, "").trim().slice(0, 1).toUpperCase();
  return el("div", "avatar" + (grande ? " grande" : ""), ini);
}

export async function ativarPush(): Promise<boolean> {
  try {
    if (!("serviceWorker" in navigator) || !("PushManager" in window) || !E.pub?.push) return false;
    if (Notification.permission === "denied") { aviso("As notificações estão bloqueadas no navegador.", true); return false; }
    if ((await Notification.requestPermission()) !== "granted") return false;
    const reg = await navigator.serviceWorker.ready;
    const chave = Uint8Array.from(atob(E.pub.push.replace(/-/g, "+").replace(/_/g, "/") + "==".slice(0, (4 - E.pub.push.length % 4) % 4)), (c) => c.charCodeAt(0));
    const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: chave });
    await post("/api/push", sub.toJSON());
    return true;
  } catch { return false; }
}
