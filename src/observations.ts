export interface Observation {
  id: string;
  source_id: 'goes19-abi-c13';
  kind: 'SAT_OBS';
  observed_at: string;
  scan_start_at: string;
  scan_end_at: string;
  created_at: string;
  available_at: string | null;
  first_seen_at: string | null;
  fetched_at: string | null;
  raster_bounds: [number, number, number, number];
  checksum: string;
  asset_url: string;
  units: 'K';
  rendered_crs: 'EPSG:3857';
  validity: 'valid' | 'partial';
  size: { width: number; height: number; bytes: number };
  quality_flags: { valid_pixels: number; total_pixels: number; acceptable_dqf: 0 };
}

export type RasterAsset = Pick<Observation, "asset_url" | "checksum" | "raster_bounds" | "size">;

export interface Manifest {
  schema_version: 1;
  mode: 'archive' | 'live';
  generated_at: string;
  last_checked_at: string;
  last_success_at: string | null;
  status: 'ok' | 'degraded' | 'unavailable';
  latest_obs_id: string | null;
  observations: Observation[];
  estimates: [];
  unavailable_reason: string | null;
  source_metadata: { id: 'goes19-abi-c13'; expected_interval_sec: 600 };
}

const sourceId = 'goes19-abi-c13';
const sha256 = /^[a-f0-9]{64}$/;
const sceneId = /^OR_ABI-L2-CMIPF-M\dC13_G19_s\d{14}_e\d{14}_c\d{14}$/;
const upstream = /^https:\/\/noaa-goes19\.s3\.amazonaws\.com\/ABI-L2-CMIPF\/\d{4}\/\d{3}\/\d{2}\//;
const iso = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/;
const endpoint = new URL('observaciones/', new URL(import.meta.env.BASE_URL, document.baseURI));
const minute = 60_000;
const cadence = 10 * minute;
// S3 LastModified and the local catalogue clock can differ by a few seconds.
const catalogueClockTolerance = 5_000;

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
function asTime(value: unknown): number {
  if (typeof value !== 'string' || !iso.test(value)) return NaN;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) && new Date(parsed).toISOString() === value ? parsed : NaN;
}
function numberBetween(value: unknown, min: number, max: number): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max;
}
function integerBetween(value: unknown, min: number, max: number): value is number {
  return numberBetween(value, min, max) && Number.isInteger(value);
}
function bounds(value: unknown): value is Observation['raster_bounds'] {
  if (!Array.isArray(value) || value.length !== 4) return false;
  const [west, south, east, north] = value;
  return numberBetween(west, -85, -81.327) && numberBetween(east, -79.208, -75)
    && numberBetween(south, -10, -6.371) && numberBetween(north, -4.080, -1);
}
function validSource(value: Record<string, unknown>): boolean {
  if (value.acquisition === undefined) {
    return typeof value.source_sha256 === 'string' && sha256.test(value.source_sha256);
  }
  const receipt = value.acquisition;
  return value.source_sha256 === null && record(receipt) && receipt.method === 'https_ranges'
    && typeof receipt.etag === 'string' && /^"[a-f0-9]{32}(?:-\d+)?"$/.test(receipt.etag)
    && typeof receipt.receipt_sha256 === 'string' && sha256.test(receipt.receipt_sha256)
    && integerBetween(receipt.charged_bytes, 1, 2_600_000);
}
function validFrame(value: unknown, latestAllowed: number): value is Observation {
  if (!record(value)) return false;
  const start = asTime(value.scan_start_at);
  const end = asTime(value.scan_end_at);
  const observed = asTime(value.observed_at);
  const created = asTime(value.created_at);
  const available = asTime(value.available_at);
  const seen = asTime(value.first_seen_at);
  const fetched = asTime(value.fetched_at);
  const size = value.size;
  const quality = value.quality_flags;
  return typeof value.id === 'string' && sceneId.test(value.id)
    && value.kind === 'SAT_OBS' && value.source_id === sourceId && value.units === 'K'
    && value.rendered_crs === 'EPSG:3857' && bounds(value.raster_bounds)
    && start < observed && observed < end && end - start <= cadence
    && Math.abs(observed - (start + end) / 2) <= 100
    && end <= created && created <= latestAllowed
    && (value.available_at === null || (end <= available && available <= latestAllowed))
    && (value.first_seen_at === null || (end <= seen && available - catalogueClockTolerance <= seen && seen <= latestAllowed))
    && (value.fetched_at === null || (end <= fetched && fetched <= latestAllowed))
    && value.issued_at === null && value.valid_at === null && value.horizon_min === null
    && typeof value.checksum === 'string' && sha256.test(value.checksum)
    && value.algorithm_version === 'ir-c13-v1'
    && validSource(value)
    && typeof value.source_url === 'string' && upstream.test(value.source_url)
    && value.source_url.endsWith('/' + value.id + '.nc')
    && integerBetween(value.source_bytes, 1, 35_000_000)
    && value.asset_url === `frames/${value.checksum}.png`
    && record(size) && integerBetween(size.width, 1, 1024) && integerBetween(size.height, 1, 1024)
    && integerBetween(size.bytes, 90, 250_000)
    && record(value.native_crs) && value.native_crs.grid_mapping_name === 'geostationary'
    && record(value.spatial_resolution) && value.spatial_resolution.web_grid_m === 2_000
    && Array.isArray(value.projected_bounds) && value.projected_bounds.length === 4
    && value.projected_bounds.every((limit) => typeof limit === 'number' && Number.isInteger(limit))
    && value.projected_bounds[2] - value.projected_bounds[0] === size.width * 2_000
    && value.projected_bounds[3] - value.projected_bounds[1] === size.height * 2_000
    && record(quality) && quality.acceptable_dqf === 0 && quality.total_pixels === size.width * size.height
    && integerBetween(quality.valid_pixels, 1, quality.total_pixels)
    && value.validity === (quality.valid_pixels === quality.total_pixels ? 'valid' : 'partial');
}

export function parseManifest(value: unknown, now = Date.now()): Manifest {
  if (!record(value) || value.schema_version !== 1
      || (value.mode !== 'archive' && value.mode !== 'live')
      || !record(value.source_metadata) || value.source_metadata.id !== sourceId
      || value.source_metadata.expected_interval_sec !== 600
      || !Array.isArray(value.observations) || value.observations.length > 13
      || !Array.isArray(value.estimates) || value.estimates.length
      || (value.status !== 'ok' && value.status !== 'degraded' && value.status !== 'unavailable')) {
    throw new Error('Contrato de observaciones incompatible');
  }
  const generated = asTime(value.generated_at);
  const checked = asTime(value.last_checked_at);
  if (!(checked <= generated && generated <= now + 2 * minute)
      || (value.last_success_at !== null && !(asTime(value.last_success_at) <= checked))
      || (value.unavailable_reason !== null && typeof value.unavailable_reason !== 'string')) {
    throw new Error('Instantes del manifiesto incorrectos');
  }
  const ids = new Set();
  let previous = -Infinity;
  for (const item of value.observations) {
    if (!validFrame(item, generated + minute)) throw new Error('Observación inválida');
    const slot = Math.floor(asTime(item.scan_start_at) / cadence);
    if (ids.has(item.id) || slot <= previous) throw new Error('Observaciones duplicadas o desordenadas');
    previous = slot;
    ids.add(item.id);
  }
  const first = value.observations[0];
  const latest = value.observations.at(-1);
  if ((latest?.id ?? null) !== value.latest_obs_id
      || (!latest && value.status !== 'unavailable') || (latest && value.status === 'unavailable')
      || (latest && asTime(latest.scan_start_at) - asTime(first.scan_start_at) > 120 * minute)) {
    throw new Error('Ventana de observación incoherente');
  }
  return value as unknown as Manifest;
}

export interface Slot { at: number; frame?: Observation }
export function timeline(manifest: Manifest): Slot[] {
  const frames = manifest.observations;
  if (!frames.length) return [];
  const first = Math.floor(Date.parse(frames[0].scan_start_at) / cadence);
  const last = Math.floor(Date.parse(frames[frames.length - 1].scan_start_at) / cadence);
  const bySlot = new Map(frames.map((frame) => [Math.floor(Date.parse(frame.scan_start_at) / cadence), frame]));
  return Array.from({ length: last - first + 1 }, (_, index) => {
    const frame = bySlot.get(first + index);
    return { at: frame ? Date.parse(frame.observed_at) : (first + index) * cadence + cadence / 2, frame };
  });
}

export async function getManifest(): Promise<Manifest> {
  const url = new URL('manifest.json', endpoint);
  url.searchParams.set('minuto', String(Math.floor(Date.now() / minute)));
  const response = await fetch(url, {
    cache: 'no-store', signal: AbortSignal.timeout(8_000),
  });
  if (!response.ok || !response.headers.get('Content-Type')?.startsWith('application/json')) {
    throw new Error('No se pudo consultar el manifiesto');
  }
  return parseManifest(await response.json());
}

// Los índices de los PNG GOES corresponden a los intervalos fijos del contrato.
export const observationColors = [
  [218, 39, 43], [255, 143, 36], [55, 195, 128],
  [48, 126, 215], [164, 166, 169], [220, 221, 222],
] as const;

function colorObservation(bytes: ArrayBuffer) {
  const data = new DataView(bytes);
  // En el PNG del productor, IHDR ocupa 25 bytes desde el byte 8 y le sigue PLTE.
  const offset = 33;
  if (data.byteLength < 66 || data.getUint32(0) !== 0x89504e47
      || data.getUint32(8) !== 13 || data.getUint8(25) !== 3
      || data.getUint32(offset) !== 21 || data.getUint32(offset + 4) !== 0x504c5445) {
    throw new Error('Paleta de observación incompatible');
  }
  const pixels = new Uint8Array(bytes);
  const first = offset + 8;
  observationColors.forEach((rgb, index) => pixels.set(rgb, first + 3 * (index + 1)));
  // Actualiza únicamente el CRC de PLTE. El canal alfa e IDAT se conservan.
  let crc = 0xffffffff;
  for (const byte of pixels.subarray(offset + 4, first + 21)) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
  }
  data.setUint32(first + 21, (crc ^ 0xffffffff) >>> 0);
}

export async function fetchImage(frame: RasterAsset, signal: AbortSignal, folder = endpoint, recolor = false): Promise<HTMLImageElement> {
  const response = await fetch(new URL(frame.asset_url, folder), {
    signal: AbortSignal.any([signal, AbortSignal.timeout(8_000)]),
  });
  if (!response.ok || !response.headers.get('Content-Type')?.startsWith('image/png')) {
    throw new Error('PNG no disponible');
  }
  const bytes = await response.arrayBuffer();
  if (bytes.byteLength !== frame.size.bytes) throw new Error('Tamaño de PNG incorrecto');
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  if (Array.from(hash, (byte) => byte.toString(16).padStart(2, '0')).join('') !== frame.checksum) {
    throw new Error('SHA-256 de PNG incorrecto');
  }
  signal.throwIfAborted();
  if (recolor) colorObservation(bytes);
  const url = URL.createObjectURL(new Blob([bytes], { type: 'image/png' }));
  const image = new Image();
  image.alt = '';
  image.src = url;
  try {
    await image.decode();
    signal.throwIfAborted();
    if (image.naturalWidth !== frame.size.width || image.naturalHeight !== frame.size.height) {
      throw new Error('Dimensiones de PNG incorrectas');
    }
    return image;
  } finally {
    URL.revokeObjectURL(url);
  }
}

const localTime = new Intl.DateTimeFormat('es-PE', {
  timeZone: 'America/Lima', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
const localDate = new Intl.DateTimeFormat('es-PE', {
  timeZone: 'America/Lima', day: 'numeric', month: 'short', year: 'numeric',
});
export const formatTime = (time: number) => localTime.format(time);
export const formatDate = (time: number) => localDate.format(time);
const relativeTime = new Intl.RelativeTimeFormat('es-PE', { numeric: 'always' });
export function formatAge(time: number, now = Date.now()) {
  const age = Math.max(0, Math.floor((now - time) / minute));
  if (age < 1) return 'Hace menos de un minuto';
  if (age < 60) return relativeTime.format(-age, 'minute');
  if (age < 1_440) return relativeTime.format(-Math.floor(age / 60), 'hour');
  return relativeTime.format(-Math.floor(age / 1_440), 'day');
}
