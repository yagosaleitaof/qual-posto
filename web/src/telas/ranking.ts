// Ranking de quem informa preços: semana, mês ou geral; Brasil, estado ou cidade.
import { get } from "../api";
import { add, botao, carregando, cartao, el, limpar, vazio } from "../dom";
import { E, ir } from "../estado";
import { cabecalho } from "../ui";
import { avatar } from "./conta";

interface Item { foto: string; posicao: number; nome: string; pontos: number; precos: number; estrelas: number; nivel: string; eu: boolean }
interface Ranking { lista: Item[]; eu: Item | null; participantes: number }

const MEDALHA = ["🥇", "🥈", "🥉"];
export const estrelasTxt = (n: number): string => (n ? "★".repeat(n) + "☆".repeat(5 - n) : "☆☆☆☆☆");
const pts = (n: number): string => n.toLocaleString("pt-BR");

export async function ranking(main: HTMLElement): Promise<void> {
  limpar(main);
  let periodo = "mes";
  let escopo = "brasil";
  add(main, cabecalho("Ranking", "Quem mais ajuda a manter os preços em dia. Informe, confirme e suba na classificação."));
  const filtros = el("div", "filtros-rank");
  const abasP = el("div", "alterna");
  ([["semana", "Semana"], ["mes", "Mês"], ["geral", "Geral"]] as [string, string][]).forEach(([k, t]) => {
    const b = botao(t, k === periodo ? "ativo" : "", () => { periodo = k; abasP.querySelectorAll("button").forEach((x) => x.classList.remove("ativo")); b.classList.add("ativo"); carregar(); });
    abasP.appendChild(b);
  });
  const abasE = el("div", "chips");
  const escopos: [string, string][] = [["brasil", "Brasil"]];
  if (E.cidade) escopos.push(["uf", E.cidade.uf], ["cidade", E.cidade.nome]);
  escopos.forEach(([k, t]) => {
    const b = botao(t, "chip" + (k === escopo ? " ativo" : ""), () => { escopo = k; abasE.querySelectorAll(".chip").forEach((x) => x.classList.remove("ativo")); b.classList.add("ativo"); carregar(); });
    abasE.appendChild(b);
  });
  add(filtros, abasP, abasE);
  const corpo = el("div");
  add(main, filtros, corpo, comoGanhar());

  async function carregar(): Promise<void> {
    limpar(corpo).appendChild(carregando());
    const ref = escopo === "uf" ? E.cidade?.uf : escopo === "cidade" ? E.cidade?.ibge : "";
    let r: Ranking;
    try { r = await get<Ranking>(`/api/ranking?periodo=${periodo}&escopo=${escopo}&ref=${ref || ""}`); }
    catch (e) { limpar(corpo).appendChild(vazio("😕", (e as Error).message)); return; }
    limpar(corpo);
    if (r.eu) {
      corpo.appendChild(add(el("div", "meu-rank"), el("div", "pos-grande", `${r.eu.posicao}º`),
        add(el("div", null), el("b", null, "Sua posição"), el("div", "dica", `${pts(r.eu.pontos)} pontos · ${r.eu.precos} preço(s) · ${r.participantes} participantes`))));
    } else if (E.pub?.eu) {
      corpo.appendChild(add(el("div", "meu-rank"), el("div", "pos-grande", "—"),
        add(el("div", null), el("b", null, "Você ainda não pontuou neste período"), el("div", "dica", "Informe um preço para entrar no ranking.")),
        botao("+ Informar", "bt pequeno", () => ir("informar"))));
    }
    if (!r.lista.length) { corpo.appendChild(vazio("🏆", "Ninguém pontuou ainda neste período. Seja o primeiro!")); return; }
    const lista = cartao();
    r.lista.forEach((x) => {
      lista.appendChild(add(el("div", "linha-rank" + (x.eu ? " eu" : "") + (x.posicao <= 3 ? " podio" : "")),
        el("div", "rk-pos", x.posicao <= 3 ? MEDALHA[x.posicao - 1] : `${x.posicao}º`), avatar(x.foto, x.nome),
        add(el("div", "rk-nome"), el("b", null, x.nome + (x.eu ? " (você)" : "")),
          el("div", "dica", `${x.nivel} · ${x.precos} preço(s)`)),
        add(el("div", "rk-pts"), el("div", "estrelas-rk", estrelasTxt(x.estrelas)), el("b", null, pts(x.pontos)), el("small", null, " pts"))));
    });
    corpo.appendChild(lista);
  }
  await carregar();
}

function comoGanhar(): HTMLElement {
  return cartao(el("h2", null, "Como ganhar pontos"),
    add(el("ul", "regras"), el("li", null, "Preço digitado ou foto da placa: +10"), el("li", null, "Preço pela nota fiscal: +20"),
      el("li", null, "Cada pessoa que confirma o seu preço: +10"), el("li", null, "Preço contestado: −10 · desmentido por nota: −20")),
    el("h3", null, "Estrelas"),
    add(el("ul", "regras"), el("li", null, "★ Colaborador: 100 pontos"), el("li", null, "★★ Caçador de preço: 500"),
      el("li", null, "★★★ Fiscal de posto: 1.500"), el("li", null, "★★★★ Mestre do litro: 4.000"), el("li", null, "★★★★★ Lenda da bomba: 10.000")),
    el("p", "dica", "Preço inventado ou conta falsa para ganhar pontos leva à suspensão. Escolha seu apelido em Conta."));
}
