// "Anuncie aqui": formulário que chega por e-mail para quem administra o site (sem mostrar e-mail nem telefone na tela).
import { post } from "../api";
import { add, botao, cartao, el, entrada, limpar, ocupado } from "../dom";
import { E, antiRobo } from "../estado";
import { cabecalho } from "../ui";

export function anuncie(main: HTMLElement): void {
  limpar(main);
  const s = E.pub?.site || "Qual Posto?";
  add(main, cabecalho("📣 Anuncie aqui", `Apareça para quem está escolhendo onde abastecer no ${s}${s.endsWith("?") ? "" : "."}`));
  main.appendChild(add(cartao(), el("h3", null, "Formatos"),
    add(el("ul", "lista-simples"),
      el("li", null, "Posto em destaque: seu posto no bloco “Patrocinado” da sua cidade (a ordem por preço não muda)."),
      el("li", null, "Banner: sua marca entre os resultados de uma cidade, de um estado ou do Brasil."),
      el("li", null, "Para postos: o cadastro no Portal do posto (preço oficial e selo verificado) é grátis.")),
    el("p", "dica", "Deixe seus dados que respondemos com valores e alcance (quantas pessoas veem os preços da sua cidade).")));
  main.appendChild(add(el("div", "cta"), el("p", null, "Responda umas perguntas rápidas no chat."),
    botao("💬 Conversar sobre anúncio", "bt", () => abrirChatAnuncie())));
  abrirChatAnuncie();
}

// Chat de anúncio: perguntas uma a uma (como uma conversa) e, no fim, o mesmo envio do formulário.
let chatAberto: HTMLElement | null = null;

export function abrirChatAnuncie(): void {
  if (chatAberto) { chatAberto.querySelector<HTMLInputElement>("input")?.focus(); return; }
  const d: Record<string, string> = {};
  const painel = el("section", "chat-anuncie", null, { role: "dialog", "aria-label": "Anuncie aqui" });
  const fechar = () => { painel.remove(); chatAberto = null; };
  const topo = add(el("header", "chat-topo"), add(el("div"), el("b", null, "📣 Anuncie aqui"), el("small", null, "Respondemos pelo contato que você deixar")),
    botao("✕", "ic-fechar", fechar, { "aria-label": "Fechar" }));
  const msgs = el("div", "chat-msgs", null, { "aria-live": "polite" });
  const entradaBox = el("div", "chat-entrada");
  add(painel, topo, msgs, entradaBox);
  document.body.appendChild(painel);
  chatAberto = painel;
  painel.addEventListener("keydown", (e) => { if (e.key === "Escape") fechar(); });
  // trocou de tela: fecha (senão o chat ficava aberto por cima do ranking, da viagem etc.)
  const aoNavegar = () => { if (!location.hash.startsWith("#/anuncie")) { fechar(); window.removeEventListener("hashchange", aoNavegar); } };
  window.addEventListener("hashchange", aoNavegar);

  const fala = (txt: string, minha = false) => { msgs.appendChild(el("div", "bolha" + (minha ? " minha" : ""), txt)); msgs.scrollTop = msgs.scrollHeight; };
  const pergunta = (txt: string, ok: (v: string) => void, op: { opcoes?: [string, string][]; pular?: boolean; dica?: string; validar?: (v: string) => string; valor?: string; longo?: boolean } = {}) => {
    setTimeout(() => {
      fala(txt);
      limpar(entradaBox);
      if (op.opcoes) {
        entradaBox.appendChild(add(el("div", "chat-opcoes"), ...op.opcoes.map(([v, t]) => botao(t, "chip", () => { fala(t, true); ok(v); }))));
        return;
      }
      const inp = (op.longo ? el("textarea", null, null, { rows: "2", maxlength: "600" }) : entrada("text", { maxlength: "80" })) as HTMLInputElement;
      inp.placeholder = op.dica || "Digite aqui"; if (op.valor) inp.value = op.valor;
      const enviar = () => {
        const v = inp.value.trim();
        if (!v && !op.pular) { inp.focus(); return; }
        const erro = v && op.validar ? op.validar(v) : "";
        if (erro) { fala(erro); return; }
        fala(v || "(pular)", true); ok(v);
      };
      inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && !(e as KeyboardEvent).shiftKey) { e.preventDefault(); enviar(); } });
      add(entradaBox, inp, op.pular ? botao("Pular", "mini", () => { fala("(pular)", true); ok(""); }) : null, botao("➤", "bt chat-enviar", enviar, { "aria-label": "Enviar" }));
      inp.focus();
    }, 350);
  };
  const contatoOk = (v: string) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v) || (v.replace(/\D/g, "").length >= 10 && v.replace(/\D/g, "").length <= 13)
    ? "" : "Hmm, não reconheci. Mande um WhatsApp com DDD (ex.: 84 99999-1234) ou um e-mail.";

  const final = () => {
    setTimeout(() => {
      fala(`Confere? ${d.empresa ? d.empresa + " · " : ""}${d.cidade || "cidade não informada"} · resposta em ${d.contato}.`);
      limpar(entradaBox);
      const ts = el("div", "ts"); const robo = antiRobo(ts);
      const bt = botao("Enviar pedido", "bt", async () => {
        ocupado(bt, true);
        try {
          const r = await post<{ mensagem: string }>("/api/anuncie", { ...d, turnstile: robo.token() });
          limpar(entradaBox); fala("✅ " + r.mensagem + " Obrigado!");
          entradaBox.appendChild(botao("Fechar", "bt2", fechar));
        } catch (e) { fala((e as Error).message); robo.reset(); } finally { ocupado(bt, false); }
      });
      add(entradaBox, add(el("div", "chat-final"), ts, add(el("div", "chat-opcoes"), bt, botao("Recomeçar", "mini", () => { fechar(); abrirChatAnuncie(); }))));
    }, 350);
  };
  const site = E.pub?.site || "Qual Posto?";
  fala(`Oi! 👋 Que bom que você quer anunciar no ${site}${site.endsWith("?") ? "" : "."}`);
  pergunta("Qual é o seu nome?", (v) => { d.nome = v;
    pergunta(`Prazer, ${v.split(" ")[0]}! Você anuncia o quê?`, (t) => { d.tipo = t;
      pergunta(t === "posto" ? "Qual é o nome do posto?" : "Qual é o nome da empresa?", (e) => { d.empresa = e;
        pergunta("Em qual cidade você quer aparecer?", (c) => { d.cidade = c;
          pergunta("Por onde prefere a resposta? Deixe seu WhatsApp com DDD ou e-mail.", (ct) => { d.contato = ct;
            pergunta("Quer contar mais alguma coisa? (formato, período, orçamento…)", (m) => { d.mensagem = m; final(); },
              { pular: true, longo: true, dica: "Opcional" });
          }, { validar: contatoOk, dica: "WhatsApp ou e-mail" });
        }, { valor: E.cidade ? `${E.cidade.nome}/${E.cidade.uf}` : "", dica: "ex.: Assú/RN" });
      }, { pular: t === "outro", dica: "Nome" });
    }, { opcoes: [["posto", "⛽ Meu posto"], ["empresa", "🏪 Minha empresa"], ["outro", "Outro"]] });
  }, { dica: "Seu nome" });
}

// Cartão pequeno que aparece no fim da lista de postos.
export function chamadaAnuncie(): HTMLElement {
  const a = el("a", "chamada-anuncie", null, { href: "#/anuncie" });
  a.addEventListener("click", (e) => { e.preventDefault(); abrirChatAnuncie(); });
  add(a, el("span", "ic", "📣"), add(el("span"), el("b", null, "Anuncie aqui"), el("small", null, "Seu posto ou sua marca para quem vai abastecer nesta cidade")),
    el("span", "seta", "›"));
  return a;
}
