// Botão "Instalar app": Android/computador usam o pedido do navegador; iPhone mostra o passo a passo do Safari.
import { add, botao, el } from "./dom";
import { lerPref, salvarPref } from "./tema";

interface PedidoInstalar extends Event { prompt(): Promise<void>; userChoice: Promise<{ outcome: string }> }
let pedido: PedidoInstalar | null = null;
const ouvintes: (() => void)[] = [];

export function iniciarInstalar(): void {
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); pedido = e as PedidoInstalar; ouvintes.forEach((f) => f()); });
  window.addEventListener("appinstalled", () => { pedido = null; salvarPref("instalado", "1"); document.querySelectorAll(".instalar").forEach((x) => x.remove()); });
}

export function jaInstalado(): boolean {
  return window.matchMedia("(display-mode: standalone)").matches || (navigator as unknown as { standalone?: boolean }).standalone === true;
}

const ehIOS = (): boolean => /iphone|ipad|ipod/i.test(navigator.userAgent) && !/crios|fxios|edgios/i.test(navigator.userAgent);

export function podeInstalar(): boolean { return !jaInstalado() && (!!pedido || ehIOS()); }

export async function instalar(caixa?: HTMLElement): Promise<void> {
  if (pedido) {
    await pedido.prompt();
    const r = await pedido.userChoice;
    if (r.outcome === "accepted") { pedido = null; caixa?.remove(); }
    return;
  }
  if (ehIOS() && caixa && !caixa.querySelector(".passos-ios")) {
    caixa.querySelector("div")?.appendChild(add(el("ol", "passos-ios"), el("li", null, "Toque em Compartilhar (o quadrado com a seta, embaixo)."),
      el("li", null, "Role e toque em \"Adicionar à Tela de Início\"."), el("li", null, "Toque em Adicionar.")));
  }
}

/** Faixa no topo da página: só aparece para quem pode instalar e não dispensou nos últimos 30 dias. */
export function faixaInstalar(destino: HTMLElement): void {
  const mostrar = () => {
    if (!podeInstalar() || destino.querySelector(".instalar")) return;
    const dispensou = Number(lerPref("instalar-dispensou", "0"));
    if (Date.now() - dispensou < 30 * 86400000) return;
    const caixa = el("div", "instalar");
    add(caixa, el("span", "grande", "📲"), add(el("div", null), el("b", null, "Instale o app"), el("div", "dica", "Abre direto da tela inicial, mais rápido.")),
      botao("Instalar", "bt pequeno", () => instalar(caixa)),
      botao("✕", "x", () => { salvarPref("instalar-dispensou", String(Date.now())); caixa.remove(); }, { "aria-label": "Fechar" }));
    destino.prepend(caixa);
  };
  mostrar();
  ouvintes.push(mostrar);
}
