// Entrada da tela: cabeçalho, navegação, rotas (#/...), aviso de cookies e service worker.
import { add, botao, el, limpar, link } from "./dom";
import { E, carregarPublico, ir, preferencia, setPreferencia } from "./estado";
import { admin, cartaConvite } from "./telas/admin";
import { anuncie } from "./telas/anuncie";
import { conta, entrar } from "./telas/conta";
import { informar } from "./telas/informar";
import { pesquisa } from "./telas/pesquisa";
import { ranking } from "./telas/ranking";
import { portal } from "./telas/portal";
import { posto } from "./telas/posto";
import { rota } from "./telas/rota";
import { aplicarTema } from "./tema";
import { faixaAnuncios } from "./ui";
import { faixaInstalar, iniciarInstalar } from "./instalar";
import { boasVindas, precisaBoasVindas } from "./boasvindas";

const NAV: [string, string, string][] = [["", "⛽", "Preços"], ["rota", "🗺️", "Viagem"], ["informar", "＋", "Informar"], ["ranking", "🏆", "Ranking"], ["conta", "👤", "Conta"]];
const ABERTAS = new Set(["entrar", "portal", "sobre", "anuncie"]);

function montar(): HTMLElement {
  const app = document.getElementById("app") as HTMLElement;
  limpar(app);
  const topo = el("header", "topo");
  const marca = link("", "#/", "marca");
  add(marca, el("img", null, null, { src: "/icone.svg", alt: "", width: 34, height: 34 }), el("span", null, E.pub?.site || "Qual Posto?"));
  const nav = el("nav", "nav-topo", null, { "aria-label": "Principal" });
  NAV.forEach(([r, , t]) => nav.appendChild(link(t, "#/" + r, "", false)));
  nav.appendChild(link("Para postos", "#/portal"));
  nav.appendChild(link("Anuncie", "#/anuncie"));
  add(topo, marca, nav);
  const main = el("main", null, null, { id: "conteudo" });
  const baixo = el("nav", "nav-baixo", null, { "aria-label": "Atalhos" });
  NAV.forEach(([r, i, t]) => baixo.appendChild(add(link("", "#/" + r, r === "informar" ? "fab" : ""), el("span", "ic", i), el("span", null, t))));
  const rod = add(el("footer", "rodape"), el("p", null, `${E.pub?.site || ""} é um catálogo gratuito de preços de combustível. Confira o preço no posto antes de abastecer.`),
    add(el("p", null), link("Como funciona", "#/sobre"), " · ", link("Para postos", "#/portal"), " · ", link("📣 Anuncie aqui", "#/anuncie"), " · ", link("Termos", "/termos"), " · ",
      link("Privacidade", "/privacidade"), " · ", link("Cookies", "/cookies")),
    E.pub?.visitas ? el("p", "contador-pub", `👀 ${E.pub.visitas.toLocaleString("pt-BR")} visitas nos últimos 30 dias`) : null);
  add(app, topo, main, rod, baixo);
  if (!preferencia("cookies")) {
    const c = add(el("div", "cookies"), el("span", null, "Usamos só cookies essenciais (para manter você conectado). Sem rastreamento. "),
      link("Saiba mais", "/cookies"));
    c.appendChild(botao("Entendi", "bt pequeno", () => { setPreferencia("cookies", "1"); c.remove(); }));
    app.appendChild(c);
  }
  return main;
}

function sobre(main: HTMLElement): void {
  limpar(main);
  const s = E.pub?.site || "";
  add(main, add(el("section", "cartao texto"), el("h1", null, "Como funciona"),
    el("p", null, `O ${s} mostra o preço do combustível posto a posto, em todo o Brasil, do mais barato ao mais caro.`),
    el("h3", null, "De onde vêm os preços"),
    add(el("ul"), el("li", null, "Pessoas que abastecem: digitando, pela nota fiscal (QR code) ou pela foto da placa."),
      el("li", null, "Os próprios postos, no Portal do posto (cadastro conferido pelo CNPJ)."),
      el("li", null, "A pesquisa semanal da ANP, como ponto de partida.")),
    el("h3", null, "Como saber se o preço é confiável"),
    el("p", null, "Cada preço mostra a data e a origem: comprovado por nota, informado pelo posto, foto da placa, informado por usuário (e quantos confirmaram) ou pesquisa da ANP. Preços muito fora do normal só aparecem depois que alguém confirma."),
    el("h3", null, "Ordem da lista"),
    el("p", null, "Primeiro os atualizados nos últimos 3 dias, do mais barato ao mais caro (no empate, o mais bem avaliado). Depois os mais antigos. Anúncios aparecem num bloco separado, marcados como Patrocinado, e nunca mudam a ordem."),
    el("h3", null, "É grátis?"),
    add(el("p", null), "Sim, para todos. O site se paga com anúncios. ", link("Quero anunciar", "#/anuncie"))));
}

async function rotear(main: HTMLElement): Promise<void> {
  const partes = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const r = partes[0] || "";
  document.querySelectorAll(".nav-baixo a, .nav-topo a").forEach((a) => a.classList.toggle("ativo", (a.getAttribute("href") || "") === "#/" + (r === "cidade" || r === "posto" ? "" : r)));
  window.scrollTo(0, 0);
  if (!E.pub?.eu && E.pub?.exige_login && !ABERTAS.has(r)) { entrar(main, location.hash.replace(/^#\/?/, "")); return; }
  try {
    switch (r) {
      case "": await pesquisa(main); faixaInstalar(main); break;
      case "cidade": await pesquisa(main, Number(partes[1])); faixaInstalar(main); break;
      case "posto": await posto(main, Number(partes[1])); faixaAnuncios(main, "posto"); break;
      case "informar": await informar(main, partes[1] ? Number(partes[1]) : undefined, partes[2] ? Number(partes[2]) : undefined); break;
      case "rota": await rota(main); faixaAnuncios(main, "rota"); break;
      case "ranking": await ranking(main); faixaAnuncios(main, "ranking"); break;
      case "conta": await conta(main); break;
      case "entrar": if (E.pub?.eu) ir(partes.slice(1).join("/")); else entrar(main, partes.slice(1).join("/")); break;
      case "portal": await portal(main, partes[1] === "cadastro" ? partes[2] : undefined); break;
      case "admin": if (partes[1] === "carta") await cartaConvite(main, Number(partes[2])); else await admin(main); break;
      case "sobre": sobre(main); break;
      case "anuncie": anuncie(main); break;
      default: ir("");
    }
  } catch (e) {
    limpar(main).appendChild(add(el("div", "vazio"), el("div", "grande", "😕"), el("p", null, (e as Error).message || "Algo deu errado."),
      botao("Tentar de novo", "bt", () => rotear(main))));
  }
}

async function iniciar(): Promise<void> {
  aplicarTema();
  iniciarInstalar();
  try { await carregarPublico(); } catch { /* segue: a tela mostra o erro na hora de buscar */ }
  if (precisaBoasVindas()) await boasVindas();
  const main = montar();
  window.addEventListener("hashchange", () => rotear(main));
  document.addEventListener("qp-sessao", () => rotear(main));
  await rotear(main);
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => undefined);
}

iniciar();
