// Aparência: tema, cor e densidade. Fica só neste aparelho (localStorage).
import { add, botao, cartao, el } from "./dom";

const CORES: Record<string, string> = { padrao: "#0B3B5B", azul: "#1d4ed8", verde: "#166534", roxo: "#5b21b6", laranja: "#9a3412", grafite: "#1f2937" };

export function lerPref(k: string, p: string): string { try { return localStorage.getItem("qp-" + k) || p; } catch { return p; } }
export function salvarPref(k: string, v: string): void { try { localStorage.setItem("qp-" + k, v); } catch { /* ok */ } }

export function aplicarTema(): void {
  const d = document.documentElement; const t = lerPref("tema", "auto"); const c = lerPref("cor", "padrao");
  if (t === "auto") d.removeAttribute("data-tema"); else d.setAttribute("data-tema", t);
  d.setAttribute("data-cor", c);
  d.setAttribute("data-dens", lerPref("dens", "normal"));
  const hex = lerPref("cor-hex", "");
  if (c === "propria" && /^#[0-9a-f]{6}$/i.test(hex)) { d.style.setProperty("--marca", hex); d.style.setProperty("--marca2", hex); }
  else { d.style.removeProperty("--marca"); d.style.removeProperty("--marca2"); }
  const m = document.querySelector('meta[name="theme-color"]');
  if (m) m.setAttribute("content", getComputedStyle(d).getPropertyValue("--marca").trim() || "#0B3B5B");
}

function ativar(box: HTMLElement, b: HTMLElement): void { box.querySelectorAll(".ativo").forEach((x) => x.classList.remove("ativo")); b.classList.add("ativo"); }

export function cartaoAparencia(): HTMLElement {
  const t = el("div", "temas");
  ([["auto", "🌓 Automático"], ["claro", "☀️ Claro"], ["escuro", "🌙 Escuro"]] as const).forEach(([v, rot]) => {
    const b = botao(rot, lerPref("tema", "auto") === v ? "ativo" : "", () => { salvarPref("tema", v); aplicarTema(); ativar(t, b); });
    t.appendChild(b);
  });
  const cs = el("div", "cores");
  Object.entries(CORES).forEach(([nome, hex]) => {
    const b = botao("", lerPref("cor", "padrao") === nome ? "ativo" : "", () => { salvarPref("cor", nome); aplicarTema(); ativar(cs, b); },
      { "aria-label": "Cor " + nome, title: nome });
    b.style.background = hex; cs.appendChild(b);
  });
  const atual = lerPref("cor-hex", "#0B3B5B");
  const pick = el("input", null, null, { type: "color", value: /^#[0-9a-f]{6}$/i.test(atual) ? atual : "#0B3B5B", "aria-label": "Escolher outra cor" });
  const bp = el("label", "cor-propria" + (lerPref("cor", "padrao") === "propria" ? " ativo" : ""), null, { title: "Escolher outra cor" });
  bp.append(pick);
  pick.addEventListener("input", () => { salvarPref("cor-hex", pick.value); salvarPref("cor", "propria"); aplicarTema(); ativar(cs, bp); });
  cs.appendChild(bp);
  const dn = el("div", "temas");
  ([["compacta", "Compacta"], ["normal", "Normal"], ["confortavel", "Confortável"]] as const).forEach(([v, rot]) => {
    const b = botao(rot, lerPref("dens", "normal") === v ? "ativo" : "", () => { salvarPref("dens", v); aplicarTema(); ativar(dn, b); });
    dn.appendChild(b);
  });
  return cartao(el("h2", null, "🎨 Aparência"), el("div", "rotulo-ap", "Tema"), t, el("div", "rotulo-ap", "Cor do app (o círculo colorido abre a paleta)"), cs,
    el("div", "rotulo-ap", "Densidade das listas"), dn, add(el("p", "dica"), "Vale só para este aparelho."));
}
