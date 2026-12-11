// Informar preço: cidade → posto → digitado, nota fiscal (QR) ou foto da placa (IA lê, você confere).
import { get, post } from "../api";
import { add, aviso, botao, campo, carregando, cartao, el, entrada, limpar, litro, ocupado, reduzirFoto, vazio } from "../dom";
import { E, PRODUTOS, ir, setCidade } from "../estado";
import type { Cidade, ListaCidade, PostoLista } from "../tipos";
import { buscaCidade, cabecalho } from "../ui";

export async function informar(main: HTMLElement, ibge?: number, postoId?: number): Promise<void> {
  limpar(main);
  if (!E.pub?.eu) { ir("entrar"); return; }
  add(main, cabecalho("Informar preço", "Um preço por posto e por combustível, por dia. Seu nome não aparece."));
  const nota = cartao(add(el("div", "atalho"), el("div", "grande", "🧾"), add(el("div", null), el("b", null, "Tem a nota do abastecimento?"),
    el("p", "dica", "Fotografe o QR code: o posto e o preço são lidos da nota (vale como prova)."))));
  nota.appendChild(formNota());
  main.appendChild(nota);

  const passo = cartao();
  main.appendChild(passo);
  const cid = ibge || E.cidade?.ibge;
  if (!cid) { escolherCidade(); return; }
  await escolherPosto(cid);

  function escolherCidade(): void {
    limpar(passo);
    add(passo, el("h2", null, "1. Cidade do posto"), buscaCidade((c: Cidade) => { setCidade(c); escolherPosto(c.ibge); }));
  }

  async function escolherPosto(ib: number): Promise<void> {
    limpar(passo).appendChild(carregando());
    let d: ListaCidade;
    try { d = await get<ListaCidade>(`/api/cidade/${ib}?produto=${E.produto}&contar=0`); } catch (e) { limpar(passo).appendChild(vazio("😕", (e as Error).message)); return; }
    if (postoId) { const p = d.postos.find((x) => x.id === postoId); if (p) { metodo(p, d); return; } }
    limpar(passo);
    add(passo, add(el("div", "cartao-cab"), el("h2", null, `2. Posto em ${d.cidade.nome}/${d.cidade.uf}`), botao("Trocar cidade", "mini", escolherCidade)));
    const filtro = entrada("search", { placeholder: "Filtrar por nome, bandeira ou rua" });
    const lista = el("div", "lista-escolha");
    const mostrar = () => {
      const q = filtro.value.trim().toLowerCase();
      limpar(lista);
      d.postos.filter((p) => !q || `${p.nome} ${p.razao} ${p.bandeira} ${p.endereco} ${p.bairro}`.toLowerCase().includes(q)).slice(0, 80)
        .forEach((p) => lista.appendChild(botao([add(el("div", null), el("b", null, p.nome), el("div", "dica", [p.bandeira, p.endereco, p.bairro].filter(Boolean).join(" · ")))],
          "escolha", () => metodo(p, d))));
      if (!lista.firstChild) lista.appendChild(el("p", "dica", "Nenhum posto com esse nome. Os postos vêm do cadastro oficial da ANP."));
    };
    filtro.addEventListener("input", mostrar);
    add(passo, filtro, lista);
    mostrar();
  }

  function metodo(p: PostoLista, d: ListaCidade): void {
    limpar(passo);
    add(passo, add(el("div", "cartao-cab"), add(el("div", null), el("h2", null, p.nome), el("p", "dica", [p.endereco, p.bairro].filter(Boolean).join(" · "))),
      botao("Trocar posto", "mini", () => { postoId = undefined; escolherPosto(d.cidade.ibge); })));
    const abas = el("div", "alterna");
    const corpo = el("div");
    const abrir = (qual: string) => {
      abas.querySelectorAll("button").forEach((b) => b.classList.toggle("ativo", b.dataset.k === qual));
      limpar(corpo).appendChild(qual === "digitar" ? formDigitar(p) : formPlaca(p));
    };
    [["digitar", "Digitar"], ["foto", "📷 Foto da placa"]].forEach(([k, t]) => { const b = botao(t, "", () => abrir(k)); b.dataset.k = k; abas.appendChild(b); });
    add(passo, abas, corpo);
    abrir("digitar");
  }
}

function inputPreco(): HTMLInputElement {
  return entrada("text", { inputmode: "decimal", placeholder: "0,000", maxlength: 6, autocomplete: "off" });
}

function formDigitar(p: PostoLista): HTMLElement {
  const f = el("div", "form-precos");
  const campos: [string, HTMLInputElement][] = PRODUTOS.map(([k, t]) => {
    const i = inputPreco();
    i.addEventListener("input", () => { i.value = i.value.replace(/[^\d,.]/g, ""); });
    f.appendChild(campo(t, i));
    return [k, i];
  });
  const bt = botao("Publicar preços", "bt", async () => {
    const itens = campos.filter(([, i]) => i.value.trim());
    if (!itens.length) { aviso("Preencha pelo menos um preço.", true); return; }
    ocupado(bt, true, "Publicando…");
    const msgs: string[] = [];
    for (const [k, i] of itens) {
      try { const r = await post<{ mensagem: string }>("/api/informar", { posto: p.id, produto: k, preco: i.value, origem: "digitado" }); msgs.push(r.mensagem); i.value = ""; }
      catch (e) { msgs.push(`${k}: ${(e as Error).message}`); }
    }
    ocupado(bt, false);
    aviso(msgs.join(" "));
    if (msgs.some((m) => m.startsWith("Valeu") || m.includes("confirmação"))) setTimeout(() => ir("posto/" + p.id), 900);
  });
  return add(f, el("p", "dica", "Use o preço por litro da bomba (ex.: 6,19 ou 6,199)."), bt);
}

// Dois botões: câmera (capture) e galeria (sem capture). Alguns celulares só abrem a câmera
// quando há um único campo; com dois, a galeria sempre funciona. Mostra a prévia do que foi escolhido.
interface Foto { box: HTMLElement; arquivo(): File | null }
function escolherFoto(rotulo: string): Foto {
  let atual: File | null = null;
  let url = "";
  const previa = el("div", "foto-previa");
  const mk = (cap: boolean) => {
    const i = entrada("file", Object.assign({ accept: "image/*", class: "oculto-acess", tabindex: "-1", "aria-hidden": "true" }, cap ? { capture: "environment" } : {}));
    i.addEventListener("change", () => {
      const f = i.files?.[0]; if (!f) return;
      atual = f; i.value = "";
      if (url) URL.revokeObjectURL(url);
      url = URL.createObjectURL(f);
      limpar(previa).appendChild(add(el("div", "foto-ok"), el("img", null, null, { src: url, alt: "Foto escolhida" }),
        el("span", null, "Foto escolhida ✔")));
    });
    return i;
  };
  const cam = mk(true), gal = mk(false);
  const bts = add(el("div", "foto-bts"),
    botao("📷 Tirar foto", "bt2", () => cam.click()),
    botao("🖼️ Da galeria", "bt2", () => gal.click()));
  const box = add(el("div", "campo"), el("span", null, rotulo), bts, cam, gal, previa);
  return { box, arquivo: () => atual };
}

async function sha256(arq: File): Promise<string> {
  try {
    const h = await crypto.subtle.digest("SHA-256", await arq.arrayBuffer());
    return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("");
  } catch { return ""; }
}

function formPlaca(p: PostoLista): HTMLElement {
  const f = el("div");
  const arq = escolherFoto("Foto da placa");
  const res = el("div");
  const bt = botao("Ler a foto", "bt", async () => {
    const a = arq.arquivo(); if (!a) { aviso("Escolha ou tire a foto da placa.", true); return; }
    ocupado(bt, true, "Lendo a placa…");
    try {
      const r = await post<{ precos: { produto: string; nome: string; preco: number }[]; foto_id: string }>("/api/placa",
        { img: await reduzirFoto(a, 1600), original: await sha256(a) });
      limpar(res).appendChild(el("p", "dica", "Confira e corrija se precisar:"));
      const campos = r.precos.map((x) => { const i = inputPreco(); i.value = x.preco.toFixed(3).replace(".", ","); res.appendChild(campo(x.nome, i)); return [x.produto, i] as [string, HTMLInputElement]; });
      const pub = botao("Publicar", "bt", async () => {
        ocupado(pub, true);
        const msgs: string[] = [];
        for (const [k, i] of campos) {
          if (!i.value.trim()) continue;
          try { msgs.push((await post<{ mensagem: string }>("/api/informar", { posto: p.id, produto: k, preco: i.value, origem: "foto", foto_id: r.foto_id })).mensagem); }
          catch (e) { msgs.push((e as Error).message); }
        }
        ocupado(pub, false); aviso(msgs.join(" ")); setTimeout(() => ir("posto/" + p.id), 900);
      });
      res.appendChild(pub);
    } catch (e) { aviso((e as Error).message, true); } finally { ocupado(bt, false); }
  });
  return add(f, el("p", "dica", "Tire na hora ou escolha da galeria: de perto, com a placa inteira e boa luz. A foto não fica guardada; cada foto só publica preço uma vez."), arq.box, bt, res);
}

function formNota(): HTMLElement {
  const f = el("div", "form-nota");
  const arq = escolherFoto("Foto do QR code da nota");
  const url = entrada("url", { placeholder: "ou cole o link do QR (https://…gov.br/…)" });
  const res = el("div", "nota-res");
  const bt = botao("Ler a nota", "bt2", async () => {
    const a = arq.arquivo();
    if (!a && !url.value.trim()) { aviso("Tire a foto do QR code ou cole o link.", true); return; }
    ocupado(bt, true, "Consultando a Sefaz…");
    try {
      const r = await post<{ posto: { id: number; nome: string }; itens: { nome: string; preco: number; mensagem?: string; erro?: string }[] }>("/api/nota",
        a ? { img: await reduzirFoto(a, 2000, 0.9) } : { url: url.value.trim() });
      limpar(res).appendChild(el("b", null, "⛽ " + r.posto.nome));
      r.itens.forEach((i) => res.appendChild(el("div", i.erro ? "erro" : "", `${i.nome}: ${litro(i.preco)} — ${i.erro || i.mensagem}`)));
      res.appendChild(botao("Ver o posto", "mini", () => ir("posto/" + r.posto.id)));
    } catch (e) { aviso((e as Error).message, true); } finally { ocupado(bt, false); }
  });
  return add(f, arq.box, url, bt, res);
}
