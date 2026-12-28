import L from 'leaflet';
import type { Feature, FeatureCollection } from 'geojson';
import { makeDemoFrame } from './demo';
import { fetchImage, type RasterAsset } from './observations';

export const regionId = 'region';
export const places = [
  { id: 'region', label: 'Todo Piura', title: 'Zona regional' },
  { id: 'piura', label: 'Piura', title: 'Piura', latLng: [-5.19532,-80.62701] },
  { id: 'castilla', label: 'Castilla', title: 'Castilla', latLng: [-5.22452,-80.62896] },
  { id: 'veintiseis', label: 'Veintiséis de Octubre', title: 'Veintiséis de Octubre', latLng: [-5.184987,-80.670132] },
  { id: 'catacaos', label: 'Catacaos', title: 'Catacaos', latLng: [-5.26796,-80.67490] },
  { id: 'ayabaca', label: 'Ayabaca', title: 'Ayabaca', latLng: [-4.63998,-79.71580] },
  { id: 'huancabamba', label: 'Huancabamba', title: 'Huancabamba', latLng: [-5.23899,-79.44869] },
  { id: 'morropon', label: 'Morropón (Chulucanas)', title: 'Morropón', latLng: [-5.09630,-80.16544] },
  { id: 'paita', label: 'Paita', title: 'Paita', latLng: [-5.08771,-81.11217] },
  { id: 'sechura', label: 'Sechura', title: 'Sechura', latLng: [-5.55601,-80.82311] },
  { id: 'sullana', label: 'Sullana', title: 'Sullana', latLng: [-4.90599,-80.68997] },
  { id: 'talara', label: 'Talara', title: 'Talara', latLng: [-4.58069,-81.27209] },
] as const;

export type ZoneId = typeof places[number]['id'];
const provinces = [
  ['talara','east'], ['sullana',''], ['ayabaca',''], ['paita','south'],
  ['piura','south'], ['morropon',''], ['huancabamba','west'], ['sechura','west'],
] as const;
const regionalBounds = L.latLngBounds([-6.385,-81.36],[-4.06,-79.10]);
const demoBounds = L.latLngBounds([-6.95,-82.38],[-3.62,-78.39]);

function layerStyle(feature?: Feature): L.PathOptions {
  switch (feature?.properties?.layer) {
    case 'land': return { stroke: true, color: '#93aeaa', weight: 1.15, fillColor: '#f2efdc', fillOpacity: .28, pane: 'basemap' };
    case 'province': return { color: '#546f69', weight: 1, dashArray: '4 3', fillColor: '#e1ead6', fillOpacity: .10, pane: 'borders' };
    case 'river': return { color: '#689aab', weight: 1.5, pane: 'borders' };
    case 'lake': return { color: '#8cb3bc', weight: .8, fillColor: '#b6d8df', fillOpacity: .22, pane: 'basemap' };
    default: return {};
  }
}

export function startMap(element: HTMLElement, fallback: HTMLElement) {
  const map = L.map(element, {
    attributionControl: false, zoomControl: false, scrollWheelZoom: false,
    zoomSnap: .1, minZoom: 6, maxZoom: 18, fadeAnimation: false, zoomAnimation: false,
    maxBounds: [[-9.5, -85], [-1, -75.4]], maxBoundsViscosity: 1,
  });
  map.createPane('basemap').style.zIndex = '350';
  L.control.attribution({ prefix: false }).addTo(map);
  const streets = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19, maxNativeZoom: 19, pane: 'basemap',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);
  const observationPane = map.createPane('observation');
  observationPane.style.zIndex = '410';
  map.createPane('estimate').style.zIndex = '415';
  map.createPane('borders').style.zIndex = '425';
  map.createPane('demo').style.zIndex = '430';
  const labels = L.layerGroup().addTo(map);
  const local = L.layerGroup().addTo(map);
  const cache = new Map<number, string>();
  let weather: L.ImageOverlay | undefined;

  function placeLabel(latLng: L.LatLngTuple, label: string, modifier = '') {
    const text = document.createElement('span');
    text.className = 'place-caption';
    text.textContent = label;
    return L.marker(latLng, {
      interactive: false, keyboard: false,
      icon: L.divIcon({ className: 'place-marker ' + modifier, html: text, iconSize: [0, 0] }),
    });
  }

  fetch(`${import.meta.env.BASE_URL}mapa-piura.geojson`)
    .then(async (response) => {
      if (!response.ok) throw new Error('Cartografía indisponible');
      const data: FeatureCollection = await response.json();
      L.geoJSON(data, { style: layerStyle, interactive: false }).addTo(map);
      element.dataset.loaded = 'true';
      fallback.hidden = true;
    })
    .catch(() => {
      fallback.textContent = 'No se pudo cargar la cartografía.';
      fallback.hidden = false;
    });

  for (const [id, side] of provinces) {
    const place = places.find((item) => item.id === id);
    if (!place || !('latLng' in place)) continue;
    placeLabel([...place.latLng], place.title, `marker-${side}`).addTo(labels);
  }
  const ocean = document.createElement('span');
  ocean.className = 'ocean-label';
  ocean.textContent = 'Océano Pacífico';
  L.marker([-5.95, -81.30], {
    keyboard: false, interactive: false,
    icon: L.divIcon({ className: 'place-marker', html: ocean, iconSize: [0, 0] }),
  }).addTo(labels);

  function focus(zone: ZoneId) {
    local.clearLayers();
    const place = places.find((item) => item.id === zone);
    if (!place || !('latLng' in place)) {
      map.fitBounds(regionalBounds, { paddingTopLeft: [7, 14], paddingBottomRight: [7, 14], animate: false });
      return;
    }
    const center: L.LatLngTuple = [...place.latLng];
    map.setView(center, 10.9, { animate: false });
    L.circleMarker(center, {
      radius: 6, color: '#fff', fillColor: '#006b75', fillOpacity: 1, weight: 2,
      interactive: false,
    }).addTo(local);
    placeLabel(center, place.title, 'marker-selected').addTo(local);
  }

  map.on('zoomend', () => {
    if (map.getZoom() > 9.6) map.removeLayer(labels);
    else map.addLayer(labels);
  });

  function showDemo(frame?: number) {
    if (frame === undefined) {
      weather?.remove();
      return;
    }
    if (!cache.has(frame)) {
      const url = makeDemoFrame(frame);
      if (!url) return;
      cache.set(frame, url);
    }
    const url = cache.get(frame)!;
    if (!weather) {
      weather = L.imageOverlay(url, demoBounds, {
        interactive: false, pane: 'demo', alt: '',
      });
    } else {
      weather.setUrl(url);
    }
    weather.addTo(map);
  }


  let observation: L.ImageOverlay | undefined;
  let active: AbortController | undefined;
  let activeChecksum: string | undefined;
  let imageState: 'loading' | 'ready' | 'error' = 'loading';

  function clearObservation() {
    active?.abort();
    active = undefined;
    activeChecksum = undefined;
    observation?.remove();
    observation = undefined;
  }

  type ImageStatus = 'loading' | 'ready' | 'error';
  function showRaster(
    frame: RasterAsset, update: (state: ImageStatus) => void,
    pane: 'observation' | 'estimate', folder?: URL,
  ) {
    if (activeChecksum === frame.checksum && imageState !== 'error') {
      update(imageState);
      return;
    }
    clearObservation();
    const controller = new AbortController();
    active = controller;
    activeChecksum = frame.checksum;
    imageState = 'loading';
    update(imageState);
    fetchImage(frame, controller.signal, folder, pane === 'observation').then((image) => {
      if (controller.signal.aborted) return;
      const [west, south, east, north] = frame.raster_bounds;
      // Leaflet 1.9 acepta un HTMLImageElement existente. Su declaración solo enumera string.
      observation = L.imageOverlay(image as unknown as string, [[south, west], [north, east]], {
        pane, interactive: false, alt: '',
      }).addTo(map);
      imageState = 'ready';
      update(imageState);
    }).catch(() => {
      if (controller.signal.aborted) return;
      imageState = 'error';
      update(imageState);
    });
  }

  focus(regionId);
  new ResizeObserver(() => map.invalidateSize({ animate: false })).observe(element);
  return {
    focus, showDemo, clearObservation,
    setStreetsVisible: (visible: boolean) => {
      if (visible) streets.addTo(map);
      else streets.remove();
    },
    setObservationOpacity: (opacity: number) => { observationPane.style.opacity = String(opacity); },
    showObservation: (frame: RasterAsset, update: (state: ImageStatus) => void) =>
      showRaster(frame, update, 'observation'),
    showEstimate: (frame: RasterAsset, folder: URL, update: (state: ImageStatus) => void) =>
      showRaster(frame, update, 'estimate', folder),
    zoomIn: () => map.zoomIn(.8, { animate: false }),
    zoomOut: () => map.zoomOut(.8, { animate: false }),
  };
}
