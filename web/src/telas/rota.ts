// Viagem: origem e destino → rota no mapa e o posto mais barato de cada cidade no caminho.
import { get, post } from "../api";
import { add, aviso, botao, cartao, el, entrada, limpar, litro, ocupado } from "../dom";
import { E, criarMapa, ir } from "../estado";
import { abrirMapa, cabecalho, chipsProduto } from "../ui";

interface Lugar { nome: string; sub: string; ibge?: number; lat: number; lng: number }
interface Parada { cidade: string; uf: string; km: number; desvio: number; lat: number; lng: number; posto_id: number; posto: string; endereco: string; preco: number; dia: string; selo: string }
interface Rota { origem: string; destino: string; km: number; horas: number; pontos: [number, number][]; paradas: Parada[]; mais_barata: Parada | null; produto_nome: string }

function campoLugar(rot: string, aoEscolher: (l: Lugar) => void, inicial?: Lugar): HTMLElement {
  const box = el("div", "busca");
  const inp = entrada("search", { placeholder: rot, autocomplete: "off", "aria-label": rot });
  if (inicial) inp.value = inicial.nome;
  const lista = el("div", "sugestoes");
  let t: ReturnType<typeof setTimeout> | undefined;
  inp.addEventListener("input", () => {
    clearTimeout(t);
    t = setTimeout(async () => {
      const q = inp.value.trim(); if (q.length < 2) { limpar(lista); return; }
      try {
        const r = await get<{ itens: Lugar[] }>("/api/lugares?q=" + encodeURIComponent(q));
        limpar(lista);
        r.itens.forEach((l) => lista.appendChild(botao([el("b", null, l.nome), " ", el("span", "uf", l.sub)], "sug", () => { inp.value = l.nome; limpar(lista); aoEscolher(l); })));
      } catch { /* silencioso */ }
    }, 280);
  });
  return add(box, inp, lista);
}

export async function rota(main: HTMLElement): Promise<void> {
  limpar(main);
  add(main, cabecalho("Viagem", "Veja onde abastecer mais barato no caminho."));
  let o: Lugar | null = E.cidade ? { nome: `${E.cidade.nome}/${E.cidade.uf}`, sub: "cidade", ibge: E.cidade.ibge, lat: 0, lng: 0 } : null;
  let d: Lugar | null = null;
  const res = el("div");
  const bt = botao("Calcular rota", "bt", async () => {
    if (!o || !d) { aviso("Escolha a origem e o destino na lista.", true); return; }
    ocupado(bt, true, "Calculando…");
    try {
      const pt = (l: Lugar) => (l.ibge ? { ibge: l.ibge } : { lat: l.lat, lng: l.lng, nome: l.nome });
      mostrar(await post<Rota>("/api/rota", { origem: pt(o), destino: pt(d), produto: E.produto }));
    } catch (e) { aviso((e as Error).message, true); } finally { ocupado(bt, false); }
  });
  main.appendChild(cartao(campoLugar("Saindo de…", (l) => { o = l; }, o || undefined), campoLugar("Indo para…", (l) => { d = l; }),
    chipsProduto(() => undefined), bt));
  main.appendChild(res);

  async function mostrar(r: Rota): Promise<void> {
    limpar(res);
    const h = Math.floor(r.horas); const mi = Math.round((r.horas - h) * 60);
    res.appendChild(add(el("div", "resumo"), add(el("div", "kpi"), el("small", null, "Distância"), el("b", null, `${r.km.toFixed(0)} km`)),
      add(el("div", "kpi"), el("small", null, "Tempo"), el("b", null, `${h}h${String(mi).padStart(2, "0")}`)),
      add(el("div", "kpi"), el("small", null, "Mais barato no caminho"), el("b", "verde", r.mais_barata ? litro(r.mais_barata.preco) : "—"))));
    const caixa = el("div", "mapa");
    res.appendChild(caixa);
    const m = await criarMapa(caixa, r.pontos[0][0], r.pontos[0][1], 8);
    m.linha("rota", r.pontos);
    m.enquadrar(r.pontos);
    const precos = r.paradas.map((p) => p.preco);
    const lo = Math.min(...precos); const hi = Math.max(...precos);
    m.marcas(r.paradas.map((p) => ({ id: String(p.posto_id), lat: p.lat, lng: p.lng, titulo: `${p.cidade}: ${litro(p.preco)}`, texto: `${p.posto}\nkm ${p.km.toFixed(0)}`,
      cor: hi - lo < 0.02 || p.preco <= lo + (hi - lo) / 3 ? "#16a34a" : p.preco >= hi - (hi - lo) / 3 ? "#dc2626" : "#d97706", raio: 9 })), (id) => ir("posto/" + id));
    if (!r.paradas.length) { res.appendChild(el("p", "dica", `Ainda não há preço de ${r.produto_nome.toLowerCase()} atualizado (7 dias) nas cidades do caminho.`)); return; }
    const lista = cartao(el("h2", null, `${r.produto_nome}: cidades no caminho`));
    r.paradas.forEach((p) => {
      const l = add(el("div", "parada" + (r.mais_barata && p.posto_id === r.mais_barata.posto_id ? " melhor" : "")),
        add(el("div", null), el("b", null, `km ${p.km.toFixed(0)} · ${p.cidade}/${p.uf}`), el("div", "dica", `${p.posto} · ${p.selo}`)),
        add(el("div", "p-dir"), el("div", "p-preco", litro(p.preco)), botao("Maps", "mini", () => abrirMapa({ nome: p.posto, endereco: p.endereco, lat: p.lat, lng: p.lng, cidade: p.cidade }, "maps", p.posto_id))));
      lista.appendChild(l);
    });
    res.appendChild(lista);
  }
}
