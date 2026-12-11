// Mapa (carregado só quando abre um mapa): OpenStreetMap + Leaflet, sem chave.
// window.QPMapa.criar(caixa, lat, lng, zoom) devolve um controle: marcas, linhas (rota, desvio), focar, abrir e "você está aqui".
import * as L from "leaflet";

export interface Marca { id: string; lat: number; lng: number; titulo: string; texto: string; cor: string; raio?: number; dica?: string }

const NS = "http://www.w3.org/2000/svg";
// Bomba de combustível (Material Icons, Apache 2.0) dentro de um pino na cor do preço.
const BOMBA = "M19.77 7.23l.01-.01-3.72-3.72L15 4.56l2.11 2.11c-.94.36-1.61 1.26-1.61 2.33 0 1.38 1.12 2.5 2.5 2.5.36 0 .69-.08 1-.21v7.21c0 .55-.45 1-1 1s-1-.45-1-1V14c0-1.1-.9-2-2-2h-1V5c0-1.1-.9-2-2-2H6c-1.1 0-2 .9-2 2v16h10v-7.5h1.5v5c0 1.38 1.12 2.5 2.5 2.5s2.5-1.12 2.5-2.5V9c0-.69-.28-1.32-.73-1.77zM12 10H6V5h6v5zm6 0c-.55 0-1-.45-1-1s.45-1 1-1 1 .45 1 1-.45 1-1 1z";
function iconeBomba(cor: string, raio: number): L.DivIcon {
  const destaque = raio >= 11; // posto patrocinado: pino maior com borda âmbar
  const w = destaque ? 42 : raio >= 9 ? 34 : 28, h = Math.round(w * 46 / 36);
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 36 46"); svg.setAttribute("width", String(w)); svg.setAttribute("height", String(h));
  svg.setAttribute("aria-hidden", "true");
  const pin = document.createElementNS(NS, "path");
  pin.setAttribute("d", "M18 1.5C9 1.5 1.5 8.6 1.5 17.4 1.5 29.6 18 44.5 18 44.5S34.5 29.6 34.5 17.4C34.5 8.6 27 1.5 18 1.5z");
  pin.setAttribute("fill", cor); pin.setAttribute("stroke", destaque ? "#F5B324" : "#ffffff"); pin.setAttribute("stroke-width", destaque ? "3.5" : "2.5");
  const g = document.createElementNS(NS, "g"); g.setAttribute("transform", "translate(7.2 6.4) scale(0.9)");
  const bomba = document.createElementNS(NS, "path"); bomba.setAttribute("d", BOMBA); bomba.setAttribute("fill", "#ffffff");
  g.appendChild(bomba); svg.append(pin, g);
  return L.divIcon({ className: "pino-posto", html: svg as unknown as HTMLElement, iconSize: [w, h], iconAnchor: [w / 2, h - 1],
    popupAnchor: [0, -h + 4], tooltipAnchor: [0, -h + 2] });
}

function popup(titulo: string, texto: string, abrir?: () => void): HTMLElement {
  const div = document.createElement("div");
  const b = document.createElement("b"); b.textContent = titulo; div.appendChild(b);
  texto.split("\n").filter(Boolean).forEach((t) => { const l = document.createElement("div"); l.textContent = t; div.appendChild(l); });
  if (abrir) {
    const bt = document.createElement("button"); bt.type = "button"; bt.className = "mini pop-ver"; bt.textContent = "Ver posto ›";
    bt.addEventListener("click", abrir); div.appendChild(bt);
  }
  return div;
}

function criar(caixa: HTMLElement, lat: number, lng: number, zoom = 13) {
  const m = L.map(caixa, { zoomControl: true, attributionControl: true, scrollWheelZoom: false }).setView([lat, lng], zoom);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    // O OSM exige Referer: as imagens do mapa mandam só a origem do site.
    referrerPolicy: "strict-origin",
    maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(m);
  const camadaMarcas = L.layerGroup().addTo(m);
  const linhas = new Map<string, L.Layer>();
  const porId = new Map<string, L.Marker>();
  let eu: L.CircleMarker | null = null;
  return {
    marcas(lista: Marca[], aoClicar?: (id: string) => void): void {
      camadaMarcas.clearLayers(); porId.clear();
      lista.forEach((p) => {
        // passar o mouse: nome e preço; tocar/clicar: detalhes com "Ver posto"
        const c = L.marker([p.lat, p.lng], { icon: iconeBomba(p.cor, p.raio || 7), title: p.titulo, riseOnHover: true, zIndexOffset: (p.raio || 7) >= 11 ? 500 : 0 }).addTo(camadaMarcas);
        c.bindTooltip(p.dica || p.titulo, { direction: "top", className: "dica-posto" });
        c.bindPopup(popup(p.titulo, p.texto, aoClicar ? () => aoClicar(p.id) : undefined));
        porId.set(p.id, c);
      });
    },
    linha(id: string, pts: [number, number][], cor = "#257de0", tracejada = false): void {
      linhas.get(id)?.remove();
      linhas.set(id, L.polyline(pts, { color: cor, weight: tracejada ? 4 : 5, opacity: 0.85, dashArray: tracejada ? "8 8" : undefined }).addTo(m));
    },
    tirar(id: string): void { linhas.get(id)?.remove(); linhas.delete(id); },
    enquadrar(pts: [number, number][]): void { if (pts.length) m.fitBounds(L.latLngBounds(pts), { padding: [28, 28] }); },
    focar(la: number, lo: number, z = 16): void { m.setView([la, lo], z); },
    abrir(id: string): void { porId.get(id)?.openPopup(); },
    voceAqui(la: number, lo: number): void {
      eu?.remove();
      eu = L.circleMarker([la, lo], { radius: 8, color: "#ffffff", weight: 3, fillColor: "#257de0", fillOpacity: 1 }).addTo(m).bindPopup(popup("📍 Você está aqui", ""));
    },
    ajustar(): void { m.invalidateSize(); },
    pino(la: number, lo: number, aoMover: (la: number, lo: number) => void): void {
      const pm = L.marker([la, lo], { draggable: true, icon: L.divIcon({ className: "pino", html: "", iconSize: [26, 26], iconAnchor: [13, 26] }) }).addTo(m);
      pm.on("dragend", () => { const p = pm.getLatLng(); aoMover(p.lat, p.lng); });
      m.on("click", (e: L.LeafletMouseEvent) => { pm.setLatLng(e.latlng); aoMover(e.latlng.lat, e.latlng.lng); });
    },
  };
}

export type ControleMapa = ReturnType<typeof criar>;
(window as unknown as { QPMapa: { criar: typeof criar } }).QPMapa = { criar };
