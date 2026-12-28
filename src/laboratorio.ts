import 'leaflet/dist/leaflet.css';
import './styles.css';
import { regionId, startMap } from './map';
import { formatDate, formatTime, type RasterAsset } from './observations';

const horizons = [10, 20, 30, 40, 50, 60];
const selectedMode = new URLSearchParams(location.search).get('modo') === 'archive' ? 'archive' : 'local';
const endpoint = new URL(`estimaciones/${selectedMode}/`, new URL(import.meta.env.BASE_URL, document.baseURI));
const allowedAge = 20 * 60_000;
type Frame = Partial<RasterAsset> & {
  kind: 'SAT_CLOUD_ESTIMATE';
  base_obs_id: string;
  issued_at: string;
  valid_at: string;
  horizon_min: number;
  coverage_fraction: number;
  status: 'ready' | 'expired' | 'insufficient_coverage';
};

interface Manifest {
  scope: 'local_experiment';
  schema_version: 1;
  mode: typeof selectedMode;
  status: 'ready' | 'suspended';
  issued_at: string;
  computed_at: string;
  base_observed_at?: string;
  base_obs_id?: string;
  reason: string | null;
  frames: Frame[];
}

function node(id: string) {
  const element = document.getElementById(id);
  if (!element) throw new Error(`Falta ${id}`);
  return element;
}

function asTime(stamp: unknown): number {
  if (typeof stamp !== 'string') return NaN;
  const time = Date.parse(stamp);
  return Number.isFinite(time) && new Date(time).toISOString() === stamp ? time : NaN;
}

function record(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

function imageFields(value: Frame): value is Frame & RasterAsset {
  const box = value.raster_bounds;
  const size = value.size;
  return typeof value.checksum === 'string' && /^[a-f0-9]{64}$/.test(value.checksum)
    && value.asset_url === `frames/${value.checksum}.png`
    && Array.isArray(box) && box.length === 4 && box.every(Number.isFinite)
    && box[0] >= -85 && box[0] < box[2] && box[2] <= -75
    && box[1] >= -10 && box[1] < box[3] && box[3] <= -1
    && !!size && Number.isInteger(size.bytes) && size.bytes >= 90 && size.bytes <= 250_000
    && Number.isInteger(size.width) && size.width > 0 && size.width <= 1_024
    && Number.isInteger(size.height) && size.height > 0 && size.height <= 1_024;
}

function parse(value: unknown): Manifest {
  if (!record(value) || value.schema_version !== 1 || value.scope !== 'local_experiment'
      || value.mode !== selectedMode || (value.status !== 'ready' && value.status !== 'suspended')
      || !Array.isArray(value.frames) || (value.frames.length !== 0 && value.frames.length !== 6)
      || (value.reason !== null && typeof value.reason !== 'string')
      || value.algorithm_version !== 'ir-farneback-utm17s-v1'
      || !(asTime(value.issued_at) <= asTime(value.computed_at) && asTime(value.computed_at) <= Date.now() + 120_000)) {
    throw new Error('Manifiesto incompatible');
  }
  if (!value.frames.length) {
    if (value.status !== 'suspended') throw new Error('Horizontes ausentes');
    return value as unknown as Manifest;
  }
  const base = asTime(value.base_observed_at);
  const issued = asTime(value.issued_at);
  if (typeof value.base_obs_id !== 'string' || !(issued >= base && issued - base <= allowedAge)) {
    throw new Error('Captura de origen incompatible');
  }
  for (const [index, candidate] of value.frames.entries()) {
    if (!record(candidate) || candidate.kind !== 'SAT_CLOUD_ESTIMATE'
        || candidate.base_obs_id !== value.base_obs_id || candidate.issued_at !== value.issued_at
        || candidate.algorithm_version !== value.algorithm_version || candidate.units !== 'K'
        || candidate.rendered_crs !== 'EPSG:3857' || candidate.horizon_min !== horizons[index]
        || asTime(candidate.valid_at) !== base + horizons[index] * 60_000
        || typeof candidate.coverage_fraction !== 'number'
        || !(candidate.coverage_fraction >= 0 && candidate.coverage_fraction <= 1)) {
      throw new Error('Horizonte incompatible');
    }
    const expected = asTime(candidate.valid_at) <= issued ? 'expired'
      : candidate.coverage_fraction < .60 ? 'insufficient_coverage' : 'ready';
    if (candidate.status !== expected
        || (expected === 'ready' && !imageFields(candidate as unknown as Frame))
        || (expected !== 'ready' && ('asset_url' in candidate || 'checksum' in candidate))) {
      throw new Error('Estado de horizonte incompatible');
    }
  }
  if ((value.status === 'ready') !== value.frames.some((frame) => frame.status === 'ready')) {
    throw new Error('Sin coherencia de horizontes');
  }
  return value as unknown as Manifest;
}

const labelTime = (value: string) => {
  const time = Date.parse(value);
  return `${formatDate(time)} · ${formatTime(time)} (Perú)`;
};
const map = startMap(node('map'), node('map-fallback'));
node('lab-zoom-in').addEventListener('click', map.zoomIn);
node('lab-zoom-out').addEventListener('click', map.zoomOut);
node('lab-center').addEventListener('click', () => map.focus(regionId));
node('lab-mode').textContent = selectedMode === 'archive'
  ? 'Ensayo histórico · movimiento de nubes'
  : 'Cálculo separado de las capturas GOES-19';

let current: Manifest | undefined;
let choice: number | undefined;
let fetching = false;

function describe(frame?: Frame) {
  if (!frame) return 'No disponible';
  if (frame.status === 'expired' || (selectedMode === 'local' && asTime(frame.valid_at) <= Date.now()))
    return 'Vencido';
  return frame.status === 'insufficient_coverage' ? 'Cobertura insuficiente' : 'Experimental';
}

function render() {
  const controls = node('lab-buttons');
  controls.replaceChildren();
  const message = node('lab-status');
  const expired = selectedMode === 'local' && current?.base_observed_at !== undefined
    && Date.now() - asTime(current.base_observed_at) > allowedAge;
  const frames = !expired ? current?.frames ?? [] : [];
  const available = frames.filter((frame) => describe(frame) === 'Experimental');
  const selected = available.find((frame) => frame.horizon_min === choice) ?? available[0];
  choice = selected?.horizon_min;
  for (const horizon of horizons) {
    const frame = frames.find((item) => item.horizon_min === horizon);
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'lab-horizon';
    button.disabled = describe(frame) !== 'Experimental';
    button.setAttribute('aria-pressed', String(horizon === choice));
    const title = document.createElement('strong');
    title.textContent = `+${horizon} min`;
    const hint = document.createElement('small');
    hint.textContent = describe(frame);
    button.append(title, hint);
    button.addEventListener('click', () => {
      choice = horizon;
      render();
      controls.querySelector<HTMLButtonElement>('[aria-pressed="true"]')?.focus();
    });
    controls.append(button);
  }
  node('lab-base').textContent = current?.base_observed_at ? labelTime(current.base_observed_at) : '—';
  node('lab-issue-label').textContent = selectedMode === 'archive' ? 'Emisión histórica simulada' : 'Emisión local';
  node('lab-issued').textContent = current ? labelTime(current.issued_at) : '—';
  node('lab-valid').textContent = selected ? labelTime(selected.valid_at) : '—';
  if (selected && imageFields(selected)) {
    map.showEstimate(selected, endpoint, (phase) => {
      message.textContent = phase === 'loading' ? 'Cargando la estimación…'
        : phase === 'error' ? 'No se pudo verificar la imagen estimada.'
          : `Capa experimental calculada. Píxeles válidos: ${Math.round(selected.coverage_fraction * 100)} % del núcleo regional.`;
    });
  } else {
    map.clearObservation();
    message.textContent = expired ? 'Estimación suspendida: la captura superó 20 minutos.'
      : current?.reason ?? 'Ensayo no disponible en este visor local.';
  }
}

async function refresh() {
  if (fetching) return;
  fetching = true;
  try {
    const manifestUrl = new URL('manifest.json', endpoint);
    manifestUrl.searchParams.set('actualizado', String(Date.now()));
    const response = await fetch(manifestUrl, {
      cache: 'no-store', signal: AbortSignal.timeout(8_000),
    });
    if (!response.ok || !response.headers.get('Content-Type')?.startsWith('application/json')) {
      throw new Error('Ensayo no disponible');
    }
    current = parse(await response.json());
  } catch {
    current = undefined;
  } finally {
    fetching = false;
    render();
  }
}

if (selectedMode === 'local') {
  window.setInterval(refresh, 60_000);
  window.setInterval(() => {
    if (current?.base_observed_at === undefined) return;
    const shown = current.frames.find((frame) => frame.horizon_min === choice);
    if ((shown && describe(shown) === 'Vencido')
        || Date.now() - asTime(current.base_observed_at) > allowedAge) render();
  }, 5_000);
}
void refresh();
