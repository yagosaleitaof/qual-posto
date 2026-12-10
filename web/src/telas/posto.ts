// Página do posto: preços por combustível (confirmar/contestar), histórico, avaliação, favorito, rota.
import { get, post } from "../api";
import { add, aviso, botao, carregando, cartao, el, estrelas, limpar, litro, quando, vazio } from "../dom";
import { E, criarMapa, ir } from "../estado";
import type { PostoDetalhe } from "../tipos";
import { abrirMapa, cabecalho, grafico } from "../ui";

const CORES = ["#0e7490", "#d97706", "#16a34a", "#7c3aed", "#dc2626", "#475569"];

function cor(c: string): HTMLElement { const i = el("i"); i.style.background = c; return i; }

export async function posto(main: HTMLElement, id: number): Promise<void> {
  limpar(main).appendChild(carregando());
  let p: PostoDetalhe;
  try { p = await get<PostoDetalhe>(`/api/posto/${id}`); } catch (e) { limpar(main).appendChild(vazio("😕", (e as Error).message)); return; }
  limpar(main);
  const fav = botao(p.favorito ? "★ Favorito" : "☆ Favoritar", "bt2", async () => {
    try { await post("/api/favorito", { posto: p.id, ligar: !p.favorito }); p.favorito = !p.favorito; fav.textContent = p.favorito ? "★ Favorito" : "☆ Favoritar"; }
    catch (e) { aviso((e as Error).message, true); }
  });
  add(main, botao("← Voltar", "voltar", () => history.length > 1 ? history.back() : ir("cidade/" + p.cidade.ibge)),
    cabecalho(p.nome + (p.verificado ? " ✔" : ""), [p.bandeira, `${p.cidade.nome}/${p.cidade.uf}`].filter(Boolean).join(" · "), fav));
  const info = cartao(el("div", "end", [p.endereco, p.complemento, p.bairro].filter(Boolean).join(", ")));
  if (p.horario) info.appendChild(el("div", "dica", "🕒 " + p.horario));
  if (p.telefone) info.appendChild(el("div", "dica", "📞 " + p.telefone.replace(/^(\d{2})(\d{4,5})(\d{4})$/, "($1) $2-$3")));
  if (p.servicos.length) info.appendChild(add(el("div", "chips leve"), ...p.servicos.map((s) => el("span", "chip", s.replace("_", " ")))));
  add(info, add(el("div", "rota-bts largo"), botao("Ir com Google Maps", "bt", () => abrirMapa({ ...p, cidade: p.cidade.nome }, "maps", p.id)),
    botao("Ir com Waze", "bt2", () => abrirMapa({ ...p, cidade: p.cidade.nome }, "waze", p.id))));
  if (!p.verificado) info.appendChild(el("p", "dica", `Razão social: ${p.razao}. É o dono? Cadastre o posto no Portal do posto.`));
  main.appendChild(info);

  const box = cartao(add(el("div", "cartao-cab"), el("h2", null, "Preços"), botao("+ Informar", "bt pequeno", () => ir(`informar/${p.cidade.ibge}/${p.id}`))));
  if (!p.combustiveis.length) box.appendChild(el("p", "dica", "Ainda sem preço neste posto. Informe o que você viu."));
  const hojeIso = new Date().toISOString().slice(0, 10);
  p.combustiveis.forEach((c) => {
    const dias = Math.max(0, Math.round((Date.parse(hojeIso) - Date.parse(c.dia)) / 86400000));
    const autor = c.autor ? ` · por ${c.autor.nome} ${"★".repeat(c.autor.estrelas)}` : "";
    const l = add(el("div", "comb"), add(el("div", null), el("b", null, c.nome), el("div", "dica", `${c.selo} · ${quando(dias, c.dia)}${autor}`)),
      el("div", "p-preco", litro(c.preco)));
    if (c.fonte === "usuario" && !c.meu && E.pub?.eu) {
      const bts = el("div", "votos");
      const vot = (v: number) => async () => {
        try { const r = await post<{ confirma: number; contesta: number }>("/api/votar", { preco: c.preco_id, voto: v });
          aviso(v > 0 ? "Valeu por confirmar!" : "Contestação registrada. Valeu pelo cuidado!"); c.meu_voto = v; up.textContent = `👍 ${r.confirma}`; dn.textContent = `👎 ${r.contesta}`; }
        catch (e) { aviso((e as Error).message, true); }
      };
      const up = botao(`👍 ${c.confirma}`, "mini" + (c.meu_voto > 0 ? " ativo" : ""), vot(1), { title: "Confirmo esse preço" });
      const dn = botao(`👎 ${c.contesta}`, "mini" + (c.meu_voto < 0 ? " ativo" : ""), vot(-1), { title: "Esse preço está errado" });
      l.appendChild(add(bts, up, dn));
    }
    box.appendChild(l);
  });
  main.appendChild(box);

  const series = Object.entries(p.historico).filter(([, v]) => v.length).map(([k, v], i) => ({ nome: E.pub?.produtos[k] || k, pts: v, cor: CORES[i % CORES.length] }));
  if (series.length) {
    const g = cartao(el("h2", null, "Histórico (45 dias)"), grafico(series));
    g.appendChild(add(el("div", "legenda"), ...series.map((s) => add(el("span", null), cor(s.cor), s.nome))));
    main.appendChild(g);
  }

  if (p.lat && p.lng) {
    const caixa = el("div", "mapa pequeno");
    main.appendChild(cartao(caixa));
    criarMapa(caixa, p.lat, p.lng, 16).then((m) => m.marcas([{ id: "p", lat: p.lat as number, lng: p.lng as number, titulo: p.nome, texto: p.endereco, cor: "#0e7490", raio: 10 }]))
      .catch(() => undefined);
  }

  const av = cartao(el("h2", null, "Avaliação"));
  if (p.avaliacao.n) {
    av.appendChild(el("p", "nota-grande", `${estrelas(p.avaliacao.nota)} · ${p.avaliacao.n} avaliação(ões)`));
    const det = [["Atendimento", p.avaliacao.atendimento], ["Banheiro", p.avaliacao.banheiro], ["Bomba confiável", p.avaliacao.bomba]]
      .filter(([, v]) => v) as [string, number][];
    if (det.length) av.appendChild(el("p", "dica", det.map(([k, v]) => `${k} ${v.toFixed(1).replace(".", ",")}`).join(" · ")));
  } else av.appendChild(el("p", "dica", "Ainda sem avaliações."));
  if (E.pub?.eu) {
    const minha: Record<string, number> = { nota: p.minha_avaliacao?.nota || 0, atendimento: p.minha_avaliacao?.atendimento || 0,
      banheiro: p.minha_avaliacao?.banheiro || 0, bomba: p.minha_avaliacao?.bomba || 0 };
    const form = el("div", "avaliar");
    ([["nota", "Geral"], ["atendimento", "Atendimento"], ["banheiro", "Banheiro"], ["bomba", "Bomba confiável"]] as [string, string][]).forEach(([k, t]) => {
      const linha = add(el("div", "estrelas-linha"), el("span", null, t));
      const bts: HTMLButtonElement[] = [];
      for (let i = 1; i <= 5; i++) {
        const b = botao("★", "estrela" + (i <= minha[k] ? " on" : ""), () => { minha[k] = i; bts.forEach((x, j) => x.classList.toggle("on", j < i)); },
          { "aria-label": `${t}: ${i} de 5` });
        bts.push(b); linha.appendChild(b);
      }
      form.appendChild(linha);
    });
    form.appendChild(botao("Salvar avaliação", "bt2", async () => {
      if (!minha.nota) { aviso("Dê pelo menos a nota geral.", true); return; }
      try { await post("/api/avaliar", { posto: p.id, ...minha }); aviso("Avaliação salva. Obrigado!"); } catch (e) { aviso((e as Error).message, true); }
    }));
    av.appendChild(form);
  }
  main.appendChild(av);
}
