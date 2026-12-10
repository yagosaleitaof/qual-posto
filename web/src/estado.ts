// Estado da tela e serviços comuns: dados públicos, cidade/combustível escolhidos, mapa sob demanda, anti-robô.
import { get } from "./api";
import { el } from "./dom";
import type { Cidade, ControleMapa, Publico } from "./tipos";
// Gerado no build (esbuild --define): muda a cada versão, para o navegador nunca usar um mapa.js antigo.
declare const BUILD: string;

export const E: { pub: Publico | null; produto: string; cidade: Cidade | null } = {
  pub: null,
  produto: ler("qp-produto") || "gasolina",
  cidade: (() => { try { return JSON.parse(ler("qp-cidade") || "null"); } catch { return null; } })(),
};

function ler(k: string): string | null { try { return localStorage.getItem(k); } catch { return null; } }
function gravar(k: string, v: string): void { try { localStorage.setItem(k, v); } catch { /* sem armazenamento */ } }

export function setProduto(p: string): void { E.produto = p; gravar("qp-produto", p); }
export function setCidade(c: Cidade): void { E.cidade = { ibge: c.ibge, uf: c.uf, nome: c.nome }; gravar("qp-cidade", JSON.stringify(E.cidade)); }
export function preferencia(k: string): string | null { return ler("qp-" + k); }
export function setPreferencia(k: string, v: string): void { gravar("qp-" + k, v); }

export async function carregarPublico(): Promise<Publico> {
  E.pub = await get<Publico>("/api/publico");
  return E.pub;
}

export function ir(rota: string): void { location.hash = "#/" + rota.replace(/^#?\/?/, ""); }

// Depois de entrar ou sair: troca o endereço sem empilhar e redesenha a tela (mesmo se o endereço não mudou).
export function sessaoMudou(rota: string): void {
  history.replaceState(null, "", "#/" + rota.replace(/^#?\/?/, ""));
  document.dispatchEvent(new Event("qp-sessao"));
}

// ---------------- mapa (Leaflet só carrega quando a tela tem mapa)
let mapaPronto: Promise<void> | null = null;
export function carregarMapa(): Promise<void> {
  if (!mapaPronto) {
    mapaPronto = new Promise((ok, falha) => {
      const css = el("link", null, null, { rel: "stylesheet", href: "/leaflet.css" }); document.head.appendChild(css);
      const s = el("script", null, null, { src: "/mapa.js?v=" + BUILD }); s.onload = () => ok(); s.onerror = () => falha(new Error("mapa"));
      document.head.appendChild(s);
    });
  }
  return mapaPronto;
}

export async function criarMapa(caixa: HTMLElement, lat: number, lng: number, zoom = 13): Promise<ControleMapa> {
  await carregarMapa();
  return (window as unknown as { QPMapa: { criar: (c: HTMLElement, a: number, b: number, z: number) => ControleMapa } }).QPMapa.criar(caixa, lat, lng, zoom);
}

// ---------------- Cloudflare Turnstile (só se o site tiver a chave)
interface TS { render(el: HTMLElement, o: Record<string, unknown>): string; getResponse(id?: string): string | undefined; reset(id?: string): void }
let tsPronto: Promise<void> | null = null;
export function antiRobo(caixa: HTMLElement): { token(): string; reset(): void } {
  const chave = E.pub?.turnstile;
  if (!chave) return { token: () => "", reset: () => { /* sem anti-robô */ } };
  if (!tsPronto) {
    tsPronto = new Promise((ok) => {
      const s = el("script", null, null, { src: "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit" });
      s.onload = () => ok(); document.head.appendChild(s);
    });
  }
  let id = "";
  tsPronto.then(() => { id = (window as unknown as { turnstile: TS }).turnstile.render(caixa, { sitekey: chave, language: "pt-br" }); });
  return {
    token: () => (id ? (window as unknown as { turnstile: TS }).turnstile.getResponse(id) || "" : ""),
    reset: () => { if (id) (window as unknown as { turnstile: TS }).turnstile.reset(id); },
  };
}

export const PRODUTOS: [string, string][] = [["gasolina", "Gasolina"], ["aditivada", "Aditivada"], ["etanol", "Etanol"],
  ["diesel_s10", "Diesel S10"], ["diesel", "Diesel S500"], ["gnv", "GNV"]];
export const nomeProduto = (p: string): string => E.pub?.produtos[p] || p;
