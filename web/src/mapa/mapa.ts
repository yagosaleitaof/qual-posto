// Mapa (carregado só quando abre um mapa): OpenStreetMap + Leaflet, sem chave.
// window.QPMapa.criar(caixa, lat, lng, zoom) devolve um controle: marcas, linhas (rota, desvio), focar, abrir e "você está aqui".
import * as L from "leaflet";

export interface Marca { id: string; lat: number; lng: number; titulo: string; texto: string; cor: string; raio?: number }

function popup(titulo: string, texto: string): HTMLElement {
  const div = document.createElement("div");
  const b = document.createElement("b"); b.textContent = titulo; div.appendChild(b);
  texto.split("\n").filter(Boolean).forEach((t) => { const l = document.createElement("div"); l.textContent = t; div.appendChild(l); });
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
  const porId = new Map<string, L.CircleMarker>();
  let eu: L.CircleMarker | null = null;
  return {
    marcas(lista: Marca[], aoClicar?: (id: string) => void): void {
      camadaMarcas.clearLayers(); porId.clear();
      lista.forEach((p) => {
        const c = L.circleMarker([p.lat, p.lng], { radius: p.raio || 7, color: "#ffffff", weight: 2, fillColor: p.cor, fillOpacity: 1 }).addTo(camadaMarcas);
        c.bindPopup(popup(p.titulo, p.texto));
        if (aoClicar) c.on("click", () => aoClicar(p.id));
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
