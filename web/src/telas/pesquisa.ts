// Página principal: preço do combustível por cidade (localização ou busca), do mais barato ao mais caro.
import { get, post } from "../api";
import { add, aviso, botao, carregando, cartao, el, limpar, litro, vazio } from "../dom";
import { E, criarMapa, ir, nomeProduto, preferencia, setCidade, setPreferencia } from "../estado";
import type { Cidade, ListaCidade } from "../tipos";
import { banner, buscaCidade, cartaoPosto, chipsProduto, corPreco } from "../ui";

export async function pesquisa(main: HTMLElement, ibgeRota?: number): Promise<void> {
  limpar(main);
  const topo = el("div", "pesq-topo");
  const resultado = el("div");
  const escolher = (c: Cidade) => { setCidade(c); if (E.pub?.eu) post("/api/eu/cidade", { cidade: c.ibge }).catch(() => undefined); ir("cidade/" + c.ibge); };
  const btLocal = botao(["📍 ", "Perto de mim"], "bt2", () => localizar(btLocal, escolher));
  add(topo, add(el("div", "linha-busca"), buscaCidade(escolher), btLocal), chipsProduto(() => carregar()));
  add(main, topo, resultado);

  const ibge = ibgeRota || E.cidade?.ibge || E.pub?.eu?.cidade || null;
  if (!ibge) {
    add(resultado, cartao(add(el("div", "hero"), el("div", "grande", "⛽"), el("h2", null, "Qual posto está mais barato?"),
      el("p", null, "Use sua localização ou busque uma cidade. Os preços são informados por quem abastece, pelos postos e pela pesquisa da ANP."),
      botao("📍 Usar minha localização", "bt", () => localizar(null, escolher)))));
    if (!preferencia("pediu-local")) { setPreferencia("pediu-local", "1"); localizar(null, escolher, true); }
    return;
  }

  let modo: "lista" | "mapa" = (preferencia("modo") as "lista" | "mapa") || "lista";
  async function carregar(): Promise<void> {
    limpar(resultado).appendChild(carregando());
    let d: ListaCidade;
    try { d = await get<ListaCidade>(`/api/cidade/${ibge}?produto=${E.produto}`); } catch (e) {
      limpar(resultado).appendChild(vazio("😕", (e as Error).message)); return;
    }
    setCidade(d.cidade);
    limpar(resultado);
    const com = d.postos.filter((p) => p.preco !== null);
    const precos = com.map((p) => p.preco as number);
    const maior = precos.length ? Math.max(...precos) : null;
    add(resultado, add(el("div", "titulo-cidade"), el("h1", null, `${d.produto_nome} em ${d.cidade.nome}/${d.cidade.uf}`),
      el("p", "sub", d.ultima ? `Última atualização: ${d.ultima_br}` : "Sem preços ainda")));
    const resumo = add(el("div", "resumo"),
      add(el("div", "kpi"), el("small", null, "Menor preço"), el("b", "verde", litro(d.menor))),
      add(el("div", "kpi"), el("small", null, "Média"), el("b", null, litro(d.media))),
      add(el("div", "kpi"), el("small", null, "Postos com preço"), el("b", null, `${d.com_preco} de ${d.total}`)));
    resultado.appendChild(resumo);
    if (d.aviso) {
      const txt = d.aviso + (d.media_estado ? ` Referência: média de ${d.cidade.uf} nos últimos 30 dias, ${litro(d.media_estado)}.` : "");
      resultado.appendChild(add(el("div", "alerta"), el("span", null, txt), botao("Informar preço", "bt pequeno", () => ir("informar/" + d.cidade.ibge))));
    }
    if (d.patrocinados.length) {
      const pb = add(el("section", "bloco-patro"), el("h3", null, "Patrocinado"));
      d.patrocinados.forEach((p) => pb.appendChild(cartaoPosto(p, (id) => ir("posto/" + id), d.menor, d.cidade.nome)));
      resultado.appendChild(pb);
    }
    const alterna = add(el("div", "alterna"), botao("Lista", modo === "lista" ? "ativo" : "", () => { modo = "lista"; setPreferencia("modo", modo); carregar(); }),
      botao("Mapa", modo === "mapa" ? "ativo" : "", () => { modo = "mapa"; setPreferencia("modo", modo); carregar(); }));
    resultado.appendChild(alterna);
    if (modo === "mapa") {
      const caixa = el("div", "mapa");
      resultado.appendChild(caixa);
      const m = await criarMapa(caixa, d.cidade.lat || -15.8, d.cidade.lng || -47.9, 13);
      const todos = d.postos.filter((p) => p.lat && p.lng);
      const marc = todos.map((p) => ({ id: String(p.id), lat: p.lat as number, lng: p.lng as number, titulo: p.nome,
        texto: p.preco !== null ? `${litro(p.preco)} · ${p.selo}\n${p.endereco}` : `sem preço de ${nomeProduto(d.produto).toLowerCase()}` + (d.referencia ? ` · ≈ ${litro(d.referencia.preco)} (${d.referencia.texto})` : "") + `\n${p.endereco}`,
        cor: p.preco !== null ? corPreco(p.preco, d.menor, maior) : "#94a3b8", raio: p.preco !== null ? 9 : 7 }));
      m.marcas(marc, (id) => ir("posto/" + id));
      if (marc.length) m.enquadrar(marc.map((x) => [x.lat, x.lng] as [number, number]));
      const faltam = d.postos.length - todos.length;
      resultado.appendChild(el("p", "dica", (marc.length ? "Toque num ponto para ver o posto. Cinza = ainda sem preço. " : "") +
        (faltam ? `${faltam} posto(s) ainda sem localização no mapa (o site busca pelo endereço aos poucos): veja na lista.` : "")));
      return;
    }
    if (!com.length) resultado.appendChild(vazio("⛽", `Ainda não há preço de ${nomeProduto(d.produto).toLowerCase()} nesta cidade.`,
      botao("Seja o primeiro a informar", "bt", () => ir("informar/" + d.cidade.ibge))));
    const lista = el("div", "lista");
    com.forEach((p, i) => {
      lista.appendChild(cartaoPosto(p, (id) => ir("posto/" + id), d.menor, d.cidade.nome, i + 1));
      if (i === 4 && d.banners[0]) lista.appendChild(banner(d.banners[0]));
    });
    resultado.appendChild(lista);
    const sem = d.postos.filter((p) => p.preco === null);
    if (sem.length) {
      const det = add(el("details", "sem-preco"), el("summary", null, `${sem.length} posto(s) sem preço de ${nomeProduto(d.produto).toLowerCase()}` +
        (d.referencia ? ` · referência ≈ ${litro(d.referencia.preco)}` : "")));
      if (!com.length) det.open = true;
      if (d.referencia) det.appendChild(el("p", "dica", `Ninguém informou ainda. O valor com ≈ é a ${d.referencia.texto}, só como referência: confira no posto e informe.`));
      sem.forEach((p) => det.appendChild(cartaoPosto(p, (id) => ir("posto/" + id), null, d.cidade.nome, undefined, d.referencia)));
      resultado.appendChild(det);
    }
    d.banners.slice(com.length > 4 ? 1 : 0).forEach((b) => resultado.appendChild(banner(b)));
    resultado.appendChild(add(el("div", "cta"), el("p", null, "Viu um preço diferente? Ajude quem vem depois."),
      botao("+ Informar preço", "bt", () => ir("informar/" + d.cidade.ibge))));
  }
  await carregar();
}

export function localizar(bt: HTMLButtonElement | null, aoAchar: (c: Cidade) => void, silencioso = false): void {
  if (!navigator.geolocation) { if (!silencioso) aviso("Seu navegador não informa a localização.", true); return; }
  if (bt) { bt.disabled = true; }
  navigator.geolocation.getCurrentPosition(async (pos) => {
    try {
      const c = await get<Cidade>(`/api/perto?lat=${pos.coords.latitude.toFixed(4)}&lng=${pos.coords.longitude.toFixed(4)}`);
      aoAchar(c);
    } catch (e) { if (!silencioso) aviso((e as Error).message, true); } finally { if (bt) bt.disabled = false; }
  }, () => { if (bt) bt.disabled = false; if (!silencioso) aviso("Não deu para pegar a localização. Busque a cidade pelo nome.", true); },
  { enableHighAccuracy: false, timeout: 10000, maximumAge: 600000 });
}
