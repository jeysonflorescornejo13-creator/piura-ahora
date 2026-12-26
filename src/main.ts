import 'leaflet/dist/leaflet.css';
import './styles.css';
import { frameTimes, lastFrame } from './demo';
import { places, regionId, startMap, type ZoneId } from './map';
import {
  formatAge, formatDate, formatTime, getManifest, timeline, type Manifest, type Slot,
} from './observations';

function element<T extends HTMLElement>(id: string): T {
  const found = document.getElementById(id);
  if (!found) throw new Error(`Falta el elemento ${id}`);
  return found as T;
}

const locationSelect = element<HTMLSelectElement>('location');
const frame = element<HTMLInputElement>('frame');
const speed = element<HTMLSelectElement>('speed');
const satelliteLayer = element<HTMLSelectElement>('satellite-layer');
const play = element<HTMLButtonElement>('play');
const next = element<HTMLButtonElement>('next');
const prev = element<HTMLButtonElement>('prev');
const currentTime = element('current-time');
const timeLabel = element('time-label');
const help = element<HTMLDialogElement>('help');
const helpButton = element<HTMLButtonElement>('help-button');
const status = element('status');
const modeBadge = element('mode-badge');
const modeMessage = element('mode-message');
const switchMode = element('switch-mode');
const mapLabel = element('map-label');
const captureDate = element('capture-date');
const captureAge = element('capture-age');
const frameNotice = element('frame-notice');
const map = startMap(element('map'), element('map-fallback'));
const storageKey = 'piura-ahora-zona';
const oldThreshold = 30 * 60_000;
const updaterThreshold = 25 * 60_000;

function loadZone(): ZoneId {
  try {
    const saved = localStorage.getItem(storageKey);
    return places.find((place) => place.id === saved)?.id ?? regionId;
  } catch {
    return regionId;
  }
}

let zone = loadZone();
let demo = new URLSearchParams(location.search).get('demo') === '1';
let frameIndex = demo ? lastFrame : 0;
let timer: number | undefined;
let manifest: Manifest | undefined;
let slots: Slot[] = [];
let fetching = false;
let unavailable = false;
let displayedTime: number | undefined;

function centerZone() {
  const place = places.find((item) => item.id === zone)!;
  mapLabel.textContent = place.title;
  map.focus(zone);
}

for (const place of places) locationSelect.add(new Option(place.label, place.id));
locationSelect.value = zone;
centerZone();
locationSelect.addEventListener('change', () => {
  zone = places.find((place) => place.id === locationSelect.value)?.id ?? regionId;
  centerZone();
  try { localStorage.setItem(storageKey, zone); } catch { /* El almacenamiento es opcional. */ }
});
element('recenter').addEventListener('click', centerZone);
element('zoom-in').addEventListener('click', map.zoomIn);
element('zoom-out').addEventListener('click', map.zoomOut);
satelliteLayer.addEventListener('change', () => map.setObservationOpacity(Number(satelliteLayer.value)));

const newestIndex = () => demo ? lastFrame : Math.max(0, slots.length - 1);

function updateAge() {
  captureAge.hidden = displayedTime === undefined;
  if (displayedTime !== undefined) captureAge.textContent = formatAge(displayedTime);
  element('time-panel').classList.toggle('old-capture',
    displayedTime !== undefined && Date.now() - displayedTime >= oldThreshold);
}

function showNotice(message: string) {
  frameNotice.textContent = message;
  frameNotice.hidden = !message;
}

function showFrame(index: number, announce = false) {
  const latest = newestIndex();
  frameIndex = Math.min(latest, Math.max(0, index));
  frame.value = String(frameIndex);
  prev.disabled = frameIndex === 0;
  next.disabled = frameIndex === latest;
  let description: string;
  if (demo) {
    map.clearObservation();
    map.showDemo(frameIndex);
    displayedTime = undefined;
    captureDate.hidden = true;
    timeLabel.textContent = frameIndex === latest ? 'Última imagen de ejemplo' : 'Imagen de ejemplo';
    currentTime.textContent = frameTimes[frameIndex];
    description = `${currentTime.textContent}, hora de Perú, imagen de ejemplo`;
    showNotice('');
  } else {
    const slot = slots[frameIndex];
    if (!slot) {
      map.clearObservation();
      displayedTime = undefined;
      timeLabel.textContent = 'Última captura';
      currentTime.textContent = 'Sin datos';
      captureDate.hidden = true;
      showNotice('');
      updateAge();
      return;
    }
    captureDate.hidden = false;
    captureDate.textContent = formatDate(slot.at);
    currentTime.textContent = formatTime(slot.at);
    displayedTime = slot.frame ? slot.at : undefined;
    description = `${currentTime.textContent}, hora de Perú, ${captureDate.textContent}`;
    if (slot.frame) {
      timeLabel.textContent = frameIndex === latest ? 'Última captura' : 'Captura histórica';
      const note = slot.frame.validity === 'partial' ? 'La imagen contiene zonas sin datos válidos.' : '';
      map.showObservation(slot.frame, (phase) => {
        const message = phase === 'loading' ? 'Cargando imagen satelital…'
          : phase === 'error' ? 'No se pudo verificar o cargar esta imagen.' : note;
        showNotice(message);
      });
    } else {
      map.clearObservation();
      timeLabel.textContent = 'Hora sin captura';
      showNotice('No hay una captura validada para este intervalo.');
      description += ', intervalo sin captura';
    }
  }
  frame.setAttribute('aria-valuetext', description);
  if (announce) status.textContent = description;
  updateAge();
}

function playbackLabel(running: boolean) {
  const icon = document.createElement('span');
  icon.className = 'play-icon';
  icon.setAttribute('aria-hidden', 'true');
  icon.textContent = running ? 'Ⅱ' : '▶';
  play.replaceChildren(icon, document.createTextNode(running ? ' Pausar' : ' Reproducir'));
}
function pause() {
  if (timer !== undefined) window.clearInterval(timer);
  timer = undefined;
  playbackLabel(false);
}
function playFrames(restartFromLatest: boolean) {
  if (!demo && slots.length < 2) return;
  if (restartFromLatest && frameIndex === newestIndex()) showFrame(0);
  playbackLabel(true);
  timer = window.setInterval(() => {
    if (frameIndex < newestIndex()) showFrame(frameIndex + 1);
    if (frameIndex === newestIndex()) pause();
  }, 1000 / Number(speed.value));
}
play.addEventListener('click', () => {
  if (timer === undefined) playFrames(true);
  else pause();
});
speed.addEventListener('change', () => {
  if (timer === undefined) return;
  pause();
  playFrames(false);
});
frame.addEventListener('input', () => {
  pause();
  showFrame(frame.valueAsNumber);
});
prev.addEventListener('click', () => {
  pause();
  showFrame(frameIndex - 1, true);
  if (prev.disabled) frame.focus();
});
next.addEventListener('click', () => {
  pause();
  showFrame(frameIndex + 1, true);
  if (next.disabled) frame.focus();
});
element('reset-time').addEventListener('click', () => {
  pause();
  showFrame(newestIndex(), true);
});

function renderHeading() {
  const archived = manifest?.mode === 'archive';
  const last = slots.at(-1);
  const stale = last && Date.now() - last.at >= oldThreshold;
  modeBadge.textContent = demo ? 'Modo demo'
    : archived ? 'Archivo GOES-19' : last ? (stale ? 'Captura anterior' : 'GOES-19') : 'Sin datos';
  modeMessage.textContent = demo ? 'Imágenes ilustrativas con horas de ejemplo.'
    : archived ? 'Capturas reales archivadas. Consulta la fecha y hora de cada imagen.'
    : last ? 'Observaciones satelitales GOES-19 del departamento.'
      : 'Consulta el mapa base del departamento.';
  switchMode.textContent = demo ? 'Ver imágenes reales' : 'Ver modo demo';
  const note = element('update-note');
  if (demo) note.textContent = '';
  else if (!manifest && !unavailable) note.textContent = 'Buscando observaciones locales…';
  else if (unavailable || manifest?.status === 'degraded') note.textContent = last
    ? 'Actualización incompleta. Se conservan las capturas verificadas.'
    : 'El archivo de observaciones no está disponible.';
  else if (!archived && manifest && Date.now() - Date.parse(manifest.last_checked_at) > updaterThreshold)
    note.textContent = 'El actualizador no ha informado recientemente.';
  else note.textContent = '';
  note.hidden = !note.textContent;
}

function renderTimeline() {
  const hasImages = demo || slots.length > 0;
  const last = newestIndex();
  element('demo-history').hidden = !hasImages;
  element('real-state').hidden = hasImages || (!unavailable && !manifest);
  element('timezone-label').hidden = !hasImages;
  element('cloud-key').hidden = !demo;
  element('real-key').hidden = demo || !hasImages;
  element('timeline-title').textContent = demo ? 'Historial de ejemplo' : 'Historial de capturas';
  frame.setAttribute('aria-label', demo ? 'Elegir imagen del historial de ejemplo' : 'Elegir captura del historial satelital');
  frame.max = String(last);
  frame.disabled = last === 0;
  play.disabled = last === 0;
  const ticks = demo ? [frameTimes[0], frameTimes[3], frameTimes[lastFrame]]
    : slots.length ? [slots[0], slots[Math.floor(last / 2)], slots[last]].map(({ at }) => formatTime(at))
      : ['', '', ''];
  ticks.forEach((value, index) => { element(`history-tick-${index}`).textContent = value; });
  const gaps = slots.filter((slot) => !slot.frame);
  const historyCaption = element('history-caption');
  historyCaption.textContent = demo ? '13:00 a 14:00 · Hora de Perú'
    : `${manifest?.observations.length ?? 0} capturas · Hora de Perú`;
  // El texto visible enumera cada hueco; una marca no equivale a una observación.
  const gapsLine = element('history-gaps');
  gapsLine.hidden = demo || !gaps.length;
  gapsLine.textContent = gaps.length ? `Intervalos sin captura: ${gaps.map(({ at }) => formatTime(at)).join(', ')}.` : '';
  element('reset-time').textContent = demo ? 'Ir a la última imagen' : 'Ir a la última captura';
}

function renderMode() {
  if (!demo) map.showDemo();
  renderHeading();
  renderTimeline();
  showFrame(newestIndex());
}

async function refresh() {
  if (demo || !navigator.onLine || document.hidden || fetching) return;
  fetching = true;
  try {
    const incoming = await getManifest();
    if (manifest && Date.parse(incoming.generated_at) < Date.parse(manifest.generated_at)) return;
    if (manifest?.observations.length && !incoming.observations.length) {
      throw new Error('Manifiesto sin observaciones recientes');
    }
    const latestSelected = frameIndex === newestIndex();
    const selectedTime = slots[frameIndex]?.at;
    const differentWindow = !manifest
      || manifest.observations.map(({ id }) => id).join() !== incoming.observations.map(({ id }) => id).join();
    manifest = incoming;
    unavailable = false;
    slots = timeline(incoming);
    if (!demo && differentWindow) {
      pause();
      renderTimeline();
      const retained = latestSelected ? -1 : slots.findIndex(({ at }) => at === selectedTime);
      showFrame(retained >= 0 ? retained : newestIndex());
    } else if (!demo && slots[frameIndex]?.frame) {
      showFrame(frameIndex);
    }
  } catch {
    unavailable = true;
    if (!demo) renderTimeline();
  } finally {
    fetching = false;
    if (!demo) renderHeading();
  }
}

switchMode.addEventListener('click', () => {
  pause();
  demo = !demo;
  renderMode();
  if (!demo) void refresh();
  status.textContent = modeBadge.textContent;
});
helpButton.addEventListener('click', () => help.showModal());
help.addEventListener('close', () => helpButton.focus());
document.addEventListener('visibilitychange', () => {
  if (document.hidden) pause();
  else void refresh();
});
function updateNetwork() {
  element('network-note').hidden = navigator.onLine;
  if (navigator.onLine) void refresh();
}
window.addEventListener('offline', updateNetwork);
window.addEventListener('online', updateNetwork);
window.setInterval(refresh, 60_000);
window.setInterval(() => {
  updateAge();
  renderHeading();
}, 30_000);
renderMode();
updateNetwork();
