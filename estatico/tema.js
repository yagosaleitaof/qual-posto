// Aplica o tema antes de desenhar a página (sem "piscar"). Preferência só deste aparelho.
(function () {
  try {
    var d = document.documentElement, t = localStorage.getItem("qp-tema") || "auto";
    if (t !== "auto") d.setAttribute("data-tema", t);
    d.setAttribute("data-cor", localStorage.getItem("qp-cor") || "padrao");
    d.setAttribute("data-dens", localStorage.getItem("qp-dens") || "normal");
    var h = localStorage.getItem("qp-cor-hex");
    if (localStorage.getItem("qp-cor") === "propria" && /^#[0-9a-f]{6}$/i.test(h || "")) {
      d.style.setProperty("--marca", h); d.style.setProperty("--marca2", h);
    }
  } catch (e) { /* sem armazenamento: tema automático */ }
})();
