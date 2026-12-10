// Montagem de tela. Segurança: texto sempre por textContent; nunca innerHTML com dados.
type Filho = Node | string | null | undefined | false;
type Attrs = Record<string, string | number | boolean | null | undefined>;

export function $<T extends Element = HTMLElement>(sel: string, raiz: ParentNode = document): T {
  const e = raiz.querySelector<T>(sel);
  if (!e) throw new Error("Elemento não encontrado: " + sel);
  return e;
}

export function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls?: string | null, txt?: string | number | null, attrs?: Attrs | null): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (txt !== undefined && txt !== null) e.textContent = String(txt);
  if (attrs) Object.entries(attrs).forEach(([k, v]) => {
    if (v === undefined || v === null || v === false) return;
    e.setAttribute(k, v === true ? "" : String(v));
  });
  return e;
}

export function add<T extends Node>(pai: T, ...filhos: Filho[]): T {
  filhos.forEach((f) => { if (f) pai.appendChild(typeof f === "string" ? document.createTextNode(f) : f); });
  return pai;
}

export function limpar<T extends Node>(n: T): T {
  while (n.firstChild) n.removeChild(n.firstChild);
  return n;
}

export function botao(conteudo: Filho | Filho[], cls?: string | null, fn?: ((e: MouseEvent) => unknown) | null, attrs?: Attrs): HTMLButtonElement {
  const b = el("button", cls, null, Object.assign({ type: "button" }, attrs || {}));
  (Array.isArray(conteudo) ? conteudo : [conteudo]).forEach((c) => add(b, c));
  if (fn) b.addEventListener("click", fn);
  return b;
}

export function link(txt: string, href: string, cls?: string, externo = false): HTMLAnchorElement {
  const a = el("a", cls, txt, { href });
  if (externo) { a.target = "_blank"; a.rel = "noopener noreferrer"; }
  return a;
}

let avisoT: ReturnType<typeof setTimeout> | undefined;
export function aviso(msg: string | null | undefined, erro = false): void {
  if (!msg) return;
  const a = $("#aviso"); a.textContent = msg; a.className = erro ? "erro" : ""; a.hidden = false;
  clearTimeout(avisoT); avisoT = setTimeout(() => { a.hidden = true; }, Math.min(9000, Math.max(3000, msg.length * 60)));
}

export function campo(rot: string, input: HTMLElement, dica?: string): HTMLLabelElement {
  return add(el("label", "campo"), el("span", null, rot), input, dica ? el("small", "dica", dica) : null);
}

export function entrada(tipo = "text", attrs?: Attrs): HTMLInputElement {
  return el("input", null, null, Object.assign({ type: tipo }, attrs || {}));
}

export function seletor(opcoes: [string, string][], valor?: string): HTMLSelectElement {
  const s = el("select");
  opcoes.forEach(([v, t]) => { const o = el("option", null, t, { value: v }); if (v === valor) o.selected = true; s.appendChild(o); });
  return s;
}

export function cartao(...filhos: Filho[]): HTMLElement { return add(el("section", "cartao"), ...filhos); }

export function vazio(emoji: string, txt: string, acao?: HTMLElement): HTMLElement {
  return add(el("div", "vazio"), el("div", "grande", emoji), el("p", null, txt), acao || null);
}

export function carregando(): HTMLElement { return add(el("div", "carregando"), el("i"), el("i"), el("i")); }

export function ocupado(b: HTMLButtonElement, sim: boolean, txt?: string): void {
  if (sim) { b.dataset.txt = b.textContent || ""; b.disabled = true; b.textContent = txt || "Aguarde…"; }
  else { b.disabled = false; if (b.dataset.txt !== undefined) b.textContent = b.dataset.txt; }
}

export const brl = (v: number | null | undefined, casas = 2): string =>
  v === null || v === undefined ? "—" : "R$ " + v.toFixed(casas).replace(".", ",");
export const litro = (v: number | null | undefined): string => (v === null || v === undefined ? "—" : "R$ " + v.toFixed(v * 1000 % 10 ? 3 : 2).replace(".", ","));

export function dataBr(iso?: string | null): string {
  if (!iso) return "";
  const [a, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}/${a}`;
}

export function quando(dias: number | null | undefined, iso?: string | null): string {
  if (dias === null || dias === undefined) return "";
  if (dias <= 0) return "hoje";
  if (dias === 1) return "ontem";
  if (dias < 7) return `há ${dias} dias`;
  return "em " + (dias > 180 ? dataBr(iso) : dataBr(iso).slice(0, 5));
}

export function estrelas(n: number | null | undefined): string {
  if (!n) return "";
  return "★ " + n.toFixed(1).replace(".", ",");
}

// Reduz a foto no aparelho antes de enviar (menos dados, mais rápido).
export function reduzirFoto(arq: File, lado = 1600, q = 0.85): Promise<string> {
  return new Promise((ok, falha) => {
    const img = new Image();
    const url = URL.createObjectURL(arq);
    img.onload = () => {
      const f = Math.min(1, lado / Math.max(img.width, img.height));
      const c = document.createElement("canvas");
      c.width = Math.round(img.width * f); c.height = Math.round(img.height * f);
      c.getContext("2d")?.drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url);
      ok(c.toDataURL("image/jpeg", q));
    };
    img.onerror = () => { URL.revokeObjectURL(url); falha(new Error("Não consegui abrir a foto.")); };
    img.src = url;
  });
}
