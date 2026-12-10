// Primeiro acesso: o que é o app, permissões (localização, câmera, notificações) e privacidade/LGPD com aceite.
import { add, botao, el, limpar, link } from "./dom";
import { lerPref, salvarPref } from "./tema";

const VERSAO = "1";

export function precisaBoasVindas(): boolean { return lerPref("boasvindas", "") !== VERSAO; }

export function boasVindas(): Promise<void> {
  return new Promise((pronto) => {
    const fundo = el("div", "bv-fundo", null, { role: "dialog", "aria-modal": "true", "aria-label": "Boas-vindas" });
    const caixa = el("div", "bv");
    fundo.appendChild(caixa);
    document.body.appendChild(fundo);
    let passo = 0;
    const pontos = () => add(el("div", "bv-pontos"), ...[0, 1, 2].map((i) => el("i", i === passo ? "on" : "")));

    function tela1(): void {
      passo = 0;
      limpar(caixa);
      add(caixa, el("img", "bv-logo", null, { src: "/icone.svg", alt: "" }), el("h1", null, "Bem-vindo ao Qual Posto?"),
        el("p", null, "O preço do combustível posto a posto, informado por quem abastece, pelos próprios postos e pela pesquisa da ANP."),
        add(el("ul", "bv-lista"), el("li", null, "⛽ Veja o mais barato perto de você"), el("li", null, "📸 Informe pelo QR da nota, foto da placa ou digitando"),
          el("li", null, "🏆 Ganhe pontos e suba no ranking"), el("li", null, "🗺️ Planeje onde abastecer na viagem")),
        pontos(), botao("Começar", "bt bv-bt", tela2));
    }

    function linhaPerm(ic: string, titulo: string, texto: string, pedir: () => Promise<string>): HTMLElement {
      const est = el("span", "bv-est");
      const b = botao("Permitir", "bt2 pequeno", async () => {
        b.disabled = true;
        const r = await pedir();
        est.textContent = r; b.hidden = r.startsWith("✅");
        b.disabled = false;
      });
      return add(el("div", "bv-perm"), el("div", "bv-ic", ic), add(el("div", null), el("b", null, titulo), el("div", "dica", texto), est), b);
    }

    function tela2(): void {
      passo = 1;
      limpar(caixa);
      add(caixa, el("h1", null, "Permissões"), el("p", "dica", "Você escolhe. Dá para mudar depois nas configurações do navegador."),
        linhaPerm("📍", "Localização", "Para mostrar os postos da cidade onde você está. Usada só no seu aparelho; não guardamos.", () =>
          new Promise((ok) => {
            if (!navigator.geolocation) { ok("Seu navegador não oferece localização."); return; }
            navigator.geolocation.getCurrentPosition(() => ok("✅ Permitida"), () => ok("Não permitida. Você pode buscar a cidade pelo nome."), { timeout: 15000 });
          })),
        linhaPerm("📷", "Câmera", "Para fotografar o QR da nota ou a placa de preços. A foto não fica guardada.", async () => {
          try {
            const st = await navigator.mediaDevices.getUserMedia({ video: true });
            st.getTracks().forEach((t) => t.stop());
            return "✅ Permitida";
          } catch { return "Não permitida. Você ainda pode escolher fotos da galeria."; }
        }),
        add(el("div", "bv-perm"), el("div", "bv-ic", "🖼️"), add(el("div", null), el("b", null, "Galeria"),
          el("div", "dica", "Não precisa de permissão: o app só vê a foto que você escolher, na hora."))),
        linhaPerm("🔔", "Notificações (opcional)", "Para avisar quando o preço baixar na sua cidade. Só se você criar um alerta.", async () => {
          if (!("Notification" in window)) return "Seu navegador não oferece notificações.";
          const r = await Notification.requestPermission();
          return r === "granted" ? "✅ Permitida" : "Não permitida.";
        }),
        pontos(), add(el("div", "bv-acoes"), botao("Voltar", "bt2", tela1), botao("Continuar", "bt", tela3)));
    }

    function tela3(): void {
      passo = 2;
      limpar(caixa);
      const aceito = el("input", null, null, { type: "checkbox", id: "bv-aceito" }) as HTMLInputElement;
      const seguir = botao("Aceitar e entrar", "bt bv-bt", () => {
        salvarPref("boasvindas", VERSAO); salvarPref("cookies", "1");
        document.querySelectorAll(".cookies").forEach((c) => c.remove());
        fundo.remove(); pronto();
      });
      seguir.disabled = true;
      aceito.addEventListener("change", () => { seguir.disabled = !aceito.checked; });
      add(caixa, el("h1", null, "Sua privacidade"), el("p", "dica", "Seguimos a Lei Geral de Proteção de Dados (LGPD, Lei 13.709/2018)."),
        add(el("ul", "bv-lista pequeno"),
          el("li", null, "🔒 Seu e-mail não fica guardado: só um código embaralhado, usado para você entrar."),
          el("li", null, "🙈 Os preços aparecem só com o apelido que você escolher (ou um código). Dá para não aparecer."),
          el("li", null, "📍 A localização é usada só no seu aparelho, para achar a cidade."),
          el("li", null, "🍪 Só cookies essenciais (manter você conectado). Sem rastreamento nem propaganda de terceiros."),
          el("li", null, "🧾 Você pode baixar seus dados ou apagar a conta quando quiser, em Conta."),
          el("li", null, "🚫 Nunca vendemos dados. Anunciantes não recebem nada sobre você.")),
        add(el("p", "dica"), "Leia tudo em ", link("Termos de uso", "/termos", "", true), ", ", link("Política de privacidade", "/privacidade", "", true),
          " e ", link("Cookies", "/cookies", "", true), "."),
        add(el("label", "check"), aceito, el("span", null, "Li e concordo com os termos e a política de privacidade.")),
        pontos(), add(el("div", "bv-acoes"), botao("Voltar", "bt2", tela2), seguir));
    }
    tela1();
  });
}
