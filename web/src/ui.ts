// Peças repetidas: chips de combustível, busca de cidade, cartão de posto, banners, botões de mapa, gráfico simples.
import { get, post } from "./api";
import { add, botao, el, estrelas, limpar, link, litro, quando } from "./dom";
import { E, PRODUTOS, setProduto } from "./estado";
import type { Anuncio, Cidade, PostoLista, PostoTudo, ResumoComb } from "./tipos";

export function chipsProduto(aoMudar: (p: string) => void, atual = E.produto): HTMLElement {
  const box = el("div", "chips", null, { role: "tablist", "aria-label": "Combustível" });
  PRODUTOS.forEach(([v, t]) => {
    const b = botao(t, "chip" + (v === atual ? " ativo" : ""), () => {
      box.querySelectorAll(".chip").forEach((x) => x.classList.remove("ativo")); b.classList.add("ativo");
      setProduto(v); aoMudar(v);
    }, { role: "tab", "aria-selected": v === atual ? "true" : "false" });
    box.appendChild(b);
  });
  return box;
}

export function buscaCidade(aoEscolher: (c: Cidade) => void, placeholder = "Buscar cidade (ex.: Mossoró/RN)"): HTMLElement {
  const box = el("div", "busca");
  const inp = el("input", null, null, { type: "search", placeholder, autocomplete: "off", "aria-label": "Cidade", enterkeyhint: "search" });
  const lista = el("div", "sugestoes", null, { role: "listbox" });
  let t: ReturnType<typeof setTimeout> | undefined; let ultimo = "";
  inp.addEventListener("input", () => {
    clearTimeout(t);
    t = setTimeout(async () => {
      const q = inp.value.trim(); if (q.length < 2 || q === ultimo) { if (q.length < 2) limpar(lista); return; }
      ultimo = q;
      try {
        const r = await get<{ itens: Cidade[] }>("/api/cidades?q=" + encodeURIComponent(q));
        limpar(lista);
        r.itens.forEach((c) => lista.appendChild(botao([el("b", null, c.nome), " ", el("span", "uf", c.uf)], "sug", () => {
          inp.value = `${c.nome}/${c.uf}`; limpar(lista); aoEscolher(c);
        }, { role: "option" })));
        if (!r.itens.length) lista.appendChild(el("div", "sug nada", "Nenhuma cidade com esse nome."));
      } catch { /* silencioso */ }
    }, 220);
  });
  return add(box, inp, lista);
}

export function abrirMapa(p: { nome: string; endereco: string; bairro?: string; lat: number | null; lng: number | null; cidade?: string }, onde: "maps" | "waze", id: number): void {
  post("/api/clique", { tipo: onde, posto: id }).catch(() => undefined);
  const q = encodeURIComponent([p.nome, p.endereco, p.bairro, p.cidade].filter(Boolean).join(", "));
  const url = onde === "maps"
    ? (p.lat && p.lng ? `https://www.google.com/maps/dir/?api=1&destination=${p.lat},${p.lng}` : `https://www.google.com/maps/search/?api=1&query=${q}`)
    : (p.lat && p.lng ? `https://waze.com/ul?ll=${p.lat},${p.lng}&navigate=yes` : `https://waze.com/ul?q=${q}&navigate=yes`);
  window.open(url, "_blank", "noopener,noreferrer");
}

export function botoesRota(p: PostoLista, cidade?: string): HTMLElement {
  const box = el("div", "rota-bts");
  add(box, botao("Google Maps", "mini", (e) => { e.stopPropagation(); abrirMapa({ ...p, cidade }, "maps", p.id); }),
    botao("Waze", "mini", (e) => { e.stopPropagation(); abrirMapa({ ...p, cidade }, "waze", p.id); }));
  return box;
}

export function corPreco(v: number | null, menor: number | null, maior: number | null): string {
  if (v === null || menor === null || maior === null) return "#94a3b8";
  if (maior - menor < 0.02) return "#16a34a";
  const f = (v - menor) / (maior - menor);
  return f < 0.34 ? "#16a34a" : f < 0.67 ? "#d97706" : "#dc2626";
}

export function cartaoPosto(p: PostoLista, ir: (id: number) => void, menor: number | null, cidade?: string, pos?: number,
  ref?: { preco: number; texto: string } | null): HTMLElement {
  const c = el("article", "posto" + (p.anuncio ? " patro" : ""), null, { tabindex: "0" });
  c.addEventListener("click", () => ir(p.id));
  c.addEventListener("keydown", (e) => { if (e.key === "Enter") ir(p.id); });
  const esq = el("div", "p-esq");
  const t = add(el("div", "p-nome"), pos ? el("span", "pos", String(pos)) : null, p.nome);
  if (p.verificado) t.appendChild(el("span", "ok", "✔", { title: "Posto verificado", "aria-label": "Posto verificado" }));
  add(esq, t, el("div", "p-end", [p.bandeira, p.endereco, p.bairro].filter(Boolean).join(" · ")));
  const sub = el("div", "p-sub");
  if (p.anuncio) sub.appendChild(el("span", "tag patro", "Patrocinado"));
  if (p.selo) sub.appendChild(el("span", "tag " + (p.fonte || ""), p.selo));
  if (p.nota) sub.appendChild(el("span", "tag nota", estrelas(p.nota) + ` (${p.avaliacoes})`));
  add(esq, sub, botoesRota(p, cidade));
  const dir = el("div", "p-dir");
  if (p.preco !== null) {
    const v = el("div", "p-preco" + (menor !== null && p.preco <= menor + 0.0001 ? " menor" : ""), litro(p.preco));
    add(dir, v, el("div", "p-quando" + ((p.dias || 0) > 3 ? " velho" : ""), quando(p.dias, p.dia)));
  } else if (ref) {
    add(dir, el("div", "p-preco ref", "≈ " + litro(ref.preco), { title: "Referência, não é o preço deste posto" }),
      el("div", "p-quando", ref.texto));
  } else add(dir, el("div", "p-preco sem", "sem preço"));
  return add(c, esq, dir);
}

// Anúncio de marca: banner largo (imagem inteira) ou logo com nome e texto, como num blog. Sempre marcado "Anúncio".
export function banner(a: Anuncio): HTMLElement {
  const ext = !a.link.startsWith("/") || a.link.startsWith("/r/");
  const largo = a.imagem && a.formato !== "logo";
  const l = link("", a.link, "banner" + (largo ? " largo" : " marca"), ext && !a.link.startsWith("/#"));
  if (largo) l.appendChild(el("img", null, null, { src: a.imagem, alt: a.titulo || "Anúncio", loading: "lazy" }));
  else {
    add(l, a.imagem ? el("img", "logo", null, { src: a.imagem, alt: "", loading: "lazy" }) : el("span", "logo vazio", (a.titulo || "?").slice(0, 1)),
      add(el("span", "marca-txt"), el("b", null, a.titulo), a.texto ? el("span", null, a.texto) : null));
  }
  l.appendChild(el("span", "tag patro", "Anúncio"));
  return l;
}

// Anúncios de marca das outras telas (posto, ranking, viagem): "topo" entra logo depois do título; os outros, no fim.
export function faixaAnuncios(destino: HTMLElement, tela: string): void {
  const cid = E.cidade?.ibge;
  get<{ itens: Anuncio[] }>(`/api/anuncios?tela=${tela}${cid ? "&cidade=" + cid : ""}`).then((r) => {
    const fim = el("div", "faixa-anuncios");
    r.itens.forEach((a) => {
      if (a.lugar === "topo") {
        const ref = destino.querySelector(".cab")?.nextSibling || destino.firstChild?.nextSibling || null;
        destino.insertBefore(add(el("div", "faixa-anuncios"), banner(a)), ref);
      } else fim.appendChild(banner(a));
    });
    if (fim.childNodes.length) destino.appendChild(fim);
  }).catch(() => undefined);
}

// gráfico de linha simples (SVG) — sem biblioteca
export function grafico(series: { nome: string; pts: [string, number][]; cor: string }[], alt = 150): SVGSVGElement {
  const NS = "http://www.w3.org/2000/svg";
  const w = 600; const h = alt; const m = { l: 44, r: 10, t: 10, b: 22 };
  const svg = document.createElementNS(NS, "svg"); svg.setAttribute("viewBox", `0 0 ${w} ${h}`); svg.setAttribute("class", "grafico");
  svg.setAttribute("role", "img");
  const todos = series.flatMap((s) => s.pts);
  if (!todos.length) return svg;
  const dias = [...new Set(todos.map((p) => p[0]))].sort();
  const vals = todos.map((p) => p[1]); let lo = Math.min(...vals); let hi = Math.max(...vals);
  if (hi - lo < 0.1) { lo -= 0.05; hi += 0.05; }
  const x = (d: string) => m.l + (dias.length < 2 ? (w - m.l - m.r) / 2 : (dias.indexOf(d) / (dias.length - 1)) * (w - m.l - m.r));
  const y = (v: number) => m.t + (1 - (v - lo) / (hi - lo)) * (h - m.t - m.b);
  [lo, (lo + hi) / 2, hi].forEach((v) => {
    const g = document.createElementNS(NS, "line"); g.setAttribute("x1", String(m.l)); g.setAttribute("x2", String(w - m.r));
    g.setAttribute("y1", String(y(v))); g.setAttribute("y2", String(y(v))); g.setAttribute("class", "grade"); svg.appendChild(g);
    const t = document.createElementNS(NS, "text"); t.setAttribute("x", "4"); t.setAttribute("y", String(y(v) + 4)); t.setAttribute("class", "eixo");
    t.textContent = v.toFixed(2).replace(".", ","); svg.appendChild(t);
  });
  [dias[0], dias[dias.length - 1]].forEach((d, i) => {
    const t = document.createElementNS(NS, "text"); t.setAttribute("x", String(i ? w - m.r : m.l)); t.setAttribute("y", String(h - 4));
    t.setAttribute("class", "eixo"); t.setAttribute("text-anchor", i ? "end" : "start"); t.textContent = d.slice(8, 10) + "/" + d.slice(5, 7); svg.appendChild(t);
  });
  series.forEach((s) => {
    if (!s.pts.length) return;
    const p = document.createElementNS(NS, "polyline");
    p.setAttribute("points", s.pts.map(([d, v]) => `${x(d)},${y(v)}`).join(" "));
    p.setAttribute("fill", "none"); p.setAttribute("stroke", s.cor); p.setAttribute("stroke-width", "2.5"); p.setAttribute("stroke-linejoin", "round");
    svg.appendChild(p);
    s.pts.forEach(([d, v]) => {
      const c = document.createElementNS(NS, "circle"); c.setAttribute("cx", String(x(d))); c.setAttribute("cy", String(y(v))); c.setAttribute("r", "4");
      c.setAttribute("fill", s.cor); c.setAttribute("stroke", "var(--bg)"); c.setAttribute("stroke-width", "2");
      const ti = document.createElementNS(NS, "title"); ti.textContent = `${d.slice(8, 10)}/${d.slice(5, 7)}: R$ ${v.toFixed(3).replace(".", ",")}`;
      c.appendChild(ti); svg.appendChild(c);
    });
  });
  return svg;
}

export function cabecalho(titulo: string, sub?: string, ...acoes: HTMLElement[]): HTMLElement {
  return add(el("div", "cab"), add(el("div", "cab-txt"), el("h1", null, titulo), sub ? el("p", "sub", sub) : null),
    acoes.length ? add(el("div", "cab-acoes"), ...acoes) : null);
}

// Cartão com todos os combustíveis do posto: nome, valor e data um abaixo do outro; "não informado" quando falta.
export function cartaoPostoTudo(p: PostoTudo, ir: (id: number) => void, resumo: ResumoComb[], cidade?: string, pos?: number): HTMLElement {
  const c = el("article", "posto tudo" + (p.anuncio || p.destaque ? " patro" : ""), null, { tabindex: "0" });
  c.addEventListener("click", () => ir(p.id));
  c.addEventListener("keydown", (e) => { if (e.key === "Enter") ir(p.id); });
  const t = add(el("div", "p-nome"), pos ? el("span", "pos", String(pos)) : null, p.nome);
  if (p.verificado) t.appendChild(el("span", "ok", "✔", { title: "Posto verificado", "aria-label": "Posto verificado" }));
  const sub = el("div", "p-sub");
  if (p.anuncio || p.destaque) sub.appendChild(el("span", "tag patro", "⭐ Patrocinado"));
  if (p.nota) sub.appendChild(el("span", "tag nota", estrelas(p.nota) + ` (${p.avaliacoes})`));
  const grade = el("div", "comb-grade");
  resumo.forEach((r) => {
    const v = p.combustiveis[r.produto];
    const cel = el("div", "comb" + (v ? "" : " vazio") + (v && r.menor !== null && v.preco <= r.menor + 0.0001 ? " menor" : ""));
    cel.appendChild(el("div", "comb-nome", r.nome));
    if (v) {
      add(cel, el("div", "comb-preco", litro(v.preco)),
        el("div", "comb-data" + (v.dias > 3 ? " velho" : ""), quando(v.dias, v.dia)),
        el("div", "comb-fonte", v.fonte === "anp" ? "ANP" : v.fonte === "posto" ? "posto" : v.selo.startsWith("comprovado") ? "nota" : v.selo.startsWith("foto") ? "foto" : "usuário"));
    } else {
      add(cel, el("div", "comb-preco sem", "não informado"),
        el("div", "comb-data", r.ref ? "ref. ≈ " + litro(r.ref.preco) : ""));
    }
    grade.appendChild(cel);
  });
  return add(c, t, el("div", "p-end", [p.bandeira, p.endereco, p.bairro].filter(Boolean).join(" · ")), sub, grade, botoesRota(p, cidade));
}
