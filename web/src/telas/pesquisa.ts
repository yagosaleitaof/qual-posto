// Página principal: preço do combustível por cidade (localização ou busca), do mais barato ao mais caro.
import { get, post } from "../api";
import { add, aviso, botao, campo, carregando, cartao, el, entrada, limpar, litro, ocupado, quando, seletor, vazio } from "../dom";
import { E, criarMapa, ir, preferencia, setCidade, setPreferencia } from "../estado";
import type { Cidade, ListaTudo } from "../tipos";
import { banner, buscaCidade, cartaoPostoTudo, corPreco } from "../ui";
import { chamadaAnuncie } from "./anuncie";
import { ativarPush } from "./conta";

export async function pesquisa(main: HTMLElement, ibgeRota?: number): Promise<void> {
  limpar(main);
  const topo = el("div", "pesq-topo");
  const resultado = el("div");
  const escolher = (c: Cidade) => { setCidade(c); if (E.pub?.eu) post("/api/eu/cidade", { cidade: c.ibge }).catch(() => undefined); ir("cidade/" + c.ibge); };
  const btLocal = botao(["📍 ", "Perto de mim"], "bt2", () => localizar(btLocal, escolher));
  add(topo, add(el("div", "linha-busca"), buscaCidade(escolher), btLocal));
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
  let reabriu = false;
  async function carregar(): Promise<void> {
    limpar(resultado).appendChild(carregando());
    let d: ListaTudo;
    try { d = await get<ListaTudo>(`/api/cidade/${ibge}?produto=todos`); } catch (e) {
      limpar(resultado).appendChild(vazio("😕", (e as Error).message)); return;
    }
    setCidade(d.cidade);
    limpar(resultado);
    const btAlerta = botao("🔔 Avisar quando baixar", "bt2 bt-alerta", () => abrirAlerta());
    const caixaAlerta = el("div");
    function abrirAlerta(): void {
      if (caixaAlerta.firstChild) { limpar(caixaAlerta); return; }
      if (!E.pub?.eu) {
        caixaAlerta.appendChild(cartao(el("p", null, "Para receber o aviso no celular, entre com seu e-mail (é rápido, sem senha)."),
          botao("Entrar e criar alerta", "bt", () => ir("entrar/cidade/" + d.cidade.ibge))));
        return;
      }
      const comPreco = d.produtos.filter((r) => r.menor !== null);
      const prod = seletor(d.produtos.map((r) => [r.produto, r.nome] as [string, string]), comPreco[0]?.produto || "gasolina");
      const lim = entrada("text", { inputmode: "decimal", placeholder: "ex.: 6,49" });
      const sugerir = () => { const r = d.produtos.find((x) => x.produto === prod.value); lim.value = r?.menor ? (Math.max(0, r.menor - 0.1)).toFixed(2).replace(".", ",") : ""; };
      prod.addEventListener("change", sugerir); sugerir();
      const ios = /iPhone|iPad/.test(navigator.userAgent) && !(navigator as { standalone?: boolean }).standalone;
      const bt = botao("Criar alerta", "bt", async () => {
        ocupado(bt, true);
        try {
          const r = await post<{ mensagem: string }>("/api/alerta", { cidade: d.cidade.ibge, produto: prod.value, limite: lim.value });
          const ok = await ativarPush();
          limpar(caixaAlerta).appendChild(add(el("div", "alerta ok"), el("b", null, ok ? "✅ Pronto! Avisamos quando aparecer preço de hoje até esse valor." : "✅ " + r.mensagem),
            ok ? null : el("span", null, ios ? " No iPhone, instale o app (Compartilhar › Adicionar à Tela de Início) para receber avisos." : " Permita as notificações quando o navegador perguntar.")));
        } catch (e) { aviso((e as Error).message, true); } finally { ocupado(bt, false); }
      });
      caixaAlerta.appendChild(add(cartao(el("h3", null, `Alerta de preço em ${d.cidade.nome}`),
        el("p", "dica", "Avisamos no celular (no máximo 1x por dia) quando alguém informar um preço de hoje igual ou abaixo do valor."),
        add(el("div", "duas"), campo("Combustível", prod), campo("Avisar quando chegar a", lim)), bt,
        ios ? el("p", "dica", "iPhone: os avisos só chegam com o app instalado na Tela de Início.") : null)));
    }
    add(resultado, add(el("div", "titulo-cidade"), el("h1", null, `Combustível em ${d.cidade.nome}/${d.cidade.uf}`),
      el("p", "sub", d.ultima ? `Última atualização: ${d.ultima_br}` : "Sem preços ainda"), btAlerta), caixaAlerta);
    const comMenor = d.produtos.filter((r) => r.menor !== null);
    if (comMenor.length) {
      resultado.appendChild(add(el("div", "resumo comb-resumo"), ...comMenor.map((r) =>
        add(el("div", "kpi"), el("small", null, "Menor · " + r.nome), el("b", "verde", litro(r.menor))))));
    }
    if (d.aviso) resultado.appendChild(add(el("div", "alerta"), el("span", null, d.aviso), botao("Informar preço", "bt pequeno", () => ir("informar/" + d.cidade.ibge))));
    if (d.patrocinados.length) {
      const pb = add(el("section", "bloco-patro"), el("h3", null, "Patrocinado"));
      d.patrocinados.forEach((p) => pb.appendChild(cartaoPostoTudo(p, (id) => ir("posto/" + id), d.produtos, d.cidade.nome)));
      resultado.appendChild(pb);
    }
    const alterna = add(el("div", "alterna"), botao("Lista", modo === "lista" ? "ativo" : "", () => { modo = "lista"; setPreferencia("modo", modo); carregar(); }),
      botao("Mapa", modo === "mapa" ? "ativo" : "", () => { modo = "mapa"; setPreferencia("modo", modo); carregar(); }));
    resultado.appendChild(alterna);
    if (modo === "mapa") {
      const caixa = el("div", "mapa");
      resultado.appendChild(caixa);
      const m = await criarMapa(caixa, d.cidade.lat || -15.8, d.cidade.lng || -47.9, 14);
      const gas = d.produtos.find((r) => r.produto === "gasolina");
      const vals = d.postos.map((p) => p.combustiveis.gasolina?.preco).filter((x): x is number => !!x);
      const maior = vals.length ? Math.max(...vals) : null;
      const todos = d.postos.filter((p) => p.lat && p.lng);
      const marc = todos.map((p) => {
        const g = p.combustiveis.gasolina;
        const linhas = d.produtos.map((r) => { const v = p.combustiveis[r.produto]; return `${r.nome}: ${v ? litro(v.preco) + " (" + quando(v.dias, v.dia) + ")" : "não informado"}`; });
        return { id: String(p.id), lat: p.lat as number, lng: p.lng as number, titulo: p.nome,
          texto: linhas.join("\n") + `\n${p.endereco}` + (p.geo_aprox ? "\n(local aproximado)" : ""),
          cor: g ? corPreco(g.preco, gas?.menor ?? null, maior) : p.ultimo ? "#64748b" : "#94a3b8", raio: p.destaque ? 11 : g ? 9 : 7,
          dica: (p.destaque ? "⭐ " : "") + `${p.nome} · ` + (g ? `Gasolina ${litro(g.preco)}` : (() => { const r = d.produtos.find((x) => p.combustiveis[x.produto]);
            return r ? `${r.nome} ${litro(p.combustiveis[r.produto]!.preco)}` : "sem preço"; })()) };
      });
      m.marcas(marc, (id) => ir("posto/" + id));
      if (marc.length) m.enquadrar(marc.map((x) => [x.lat, x.lng] as [number, number]));
      const faltam = d.postos.length - todos.length;
      resultado.appendChild(el("p", "dica", (marc.length ? "Toque num ponto para ver o posto. Cor = preço da gasolina comum; cinza = sem preço de gasolina. " : "") +
        (faltam ? `${faltam} posto(s) ainda sem localização: o site está buscando pelo endereço; abra de novo em instantes.` : "")));
      // recarrega uma vez só (a busca de endereço roda no servidor); sem isso, posto sem local nenhum recarregava para sempre
      if (faltam && !reabriu) { reabriu = true; setTimeout(() => { if (document.body.contains(caixa)) void carregar(); }, 20000); }
      return;
    }
    if (!d.com_preco) resultado.appendChild(vazio("⛽", "Ainda não há preço informado nesta cidade.",
      botao("Seja o primeiro a informar", "bt", () => ir("informar/" + d.cidade.ibge))));
    // anúncios de marca. Computador: colunas dos dois lados (lado escolhido no painel ou alternando).
    // Celular: um entre cada cartão; os que sobrarem, um abaixo do outro no fim. (Os dois arranjos ficam na página e o CSS mostra um.)
    const ads = d.banners;
    const lista = el("div", "lista");
    const grade = el("div", "lista-grade");  // em tela larga vira 2 colunas (os anúncios do celular somem lá)
    lista.appendChild(grade);
    d.postos.forEach((p, i) => {
      grade.appendChild(cartaoPostoTudo(p, (id) => ir("posto/" + id), d.produtos, d.cidade.nome, i + 1));
      if (ads[i]) grade.appendChild(add(el("div", "anuncio-celular"), banner(ads[i])));
    });
    ads.slice(d.postos.length).forEach((a) => grade.appendChild(add(el("div", "anuncio-celular"), banner(a))));
    if (ads.length) {
      const esq = el("aside", "lado-anuncios esq", null, { "aria-label": "Anúncios" });
      const dir = el("aside", "lado-anuncios dir", null, { "aria-label": "Anúncios" });
      let alterna = 0;
      ads.forEach((a) => {
        const lado = a.lado === "esquerda" ? esq : a.lado === "direita" ? dir : (alterna++ % 2 === 0 ? esq : dir);
        lado.appendChild(banner(a));
      });
      const so = !esq.childNodes.length ? " so-dir" : !dir.childNodes.length ? " so-esq" : "";
      resultado.appendChild(add(el("div", "com-lados" + so), esq, lista, dir));
    } else resultado.appendChild(lista);
    const refs = d.produtos.filter((r) => r.ref);
    if (refs.length) resultado.appendChild(el("p", "dica", "“ref. ≈” = " + refs[0].ref!.texto + " (só referência, não é o preço do posto)."));
    resultado.appendChild(chamadaAnuncie());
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
