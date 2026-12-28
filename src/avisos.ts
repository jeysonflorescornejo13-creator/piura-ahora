import { formatTime } from './observations';

type Level = 'rojo' | 'naranja' | 'amarillo' | 'sin_dato';
type Zone = { province: string; districts: string[] };
type Notice = {
  level: Level; zones: Zone[]; number?: number;
  date?: string; starts_at?: string; ends_at?: string;
};
type Feed = { status: 'ok' | 'empty' | 'unavailable'; notices: Notice[] };
type Snapshot = { version: 1; region: 'Piura'; checked_at: string; ravines: Feed; meteorological: Feed };

const limits = { age: 45 * 60_000, refresh: 5 * 60_000 };
const date = new Intl.DateTimeFormat('es-PE', { timeZone: 'America/Lima', day: 'numeric', month: 'short' });
const peruDay = new Intl.DateTimeFormat('sv-SE', { timeZone: 'America/Lima' });
const levels: Record<Level, { label: string; weight: number }> = {
  rojo: { label: 'Nivel rojo', weight: 3 },
  naranja: { label: 'Nivel naranja', weight: 2 },
  amarillo: { label: 'Nivel amarillo', weight: 1 },
  sin_dato: { label: 'Nivel sin confirmar', weight: 0 },
};
const severity: Record<Level, string> = {
  rojo: 'Magnitud extrema', naranja: 'Magnitud fuerte', amarillo: 'Magnitud moderada', sin_dato: '',
};

function node<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, className?: string) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (className) el.className = className;
  return el;
}

function validDate(value: unknown) {
  return typeof value === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value));
}

function validFeed(feed: Feed | undefined): feed is Feed {
  return Boolean(feed && ['ok', 'empty', 'unavailable'].includes(feed.status)
    && Array.isArray(feed.notices) && feed.notices.length <= 60
    && (feed.status === 'ok' ? feed.notices.length > 0 : !feed.notices.length)
    && feed.notices.every((notice) => notice && Object.hasOwn(levels, notice.level)
      && (notice.number === undefined || (Number.isSafeInteger(notice.number) && notice.number > 0))
      && ((validDate(notice.starts_at) && validDate(notice.ends_at)
           && Date.parse(notice.ends_at!) > Date.parse(notice.starts_at!))
          || (notice.starts_at === undefined && notice.ends_at === undefined
              && typeof notice.date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(notice.date)
              && Number.isFinite(Date.parse(notice.date))))
      && Array.isArray(notice.zones) && notice.zones.length > 0 && notice.zones.length <= 8
      && notice.zones.every((zone) => zone && typeof zone.province === 'string' && zone.province.length > 0
        && Array.isArray(zone.districts) && zone.districts.every((name: unknown) => typeof name === 'string' && name.length > 0))));
}

function readableTime(value: string) {
  return `${date.format(new Date(value))}, ${formatTime(Date.parse(value))}`;
}

function officialLink(kind: 'ravines' | 'meteorological') {
  const links = {
    ravines: ['https://www.senamhi.gob.pe/servicios/?p=aviso-activacion-quebrada', 'Abrir boletín de quebradas'],
    meteorological: ['https://www.senamhi.gob.pe/servicios/main.php?dp=piura&p=aviso-meteorologico', 'Abrir avisos meteorológicos'],
  } as const;
  const [url, label] = links[kind];
  const link = node('a', label, 'notice-source');
  link.href = url;
  return link;
}

function active(notice: Notice, now: number) {
  return notice.ends_at ? Date.parse(notice.ends_at) > now : notice.date === peruDay.format(now);
}

function noticeCard(notice: Notice, kind: 'ravines' | 'meteorological', now: number) {
  const card = node('li', undefined, `notice-card notice-${notice.level}`);
  const banner = node('div', undefined, 'notice-banner');
  const tone = kind === 'ravines' ? severity[notice.level] : '';
  banner.append(node('strong', levels[notice.level].label, 'notice-badge'));
  if (tone) banner.append(node('span', tone, 'notice-magnitude'));
  card.append(banner);
  const provinces = notice.zones.map(({ province }) => province);
  card.append(node('p', `Zonas en ${provinces.join(', ')}`, 'notice-zone'));

  if (notice.starts_at && notice.ends_at) {
    const label = Date.parse(notice.starts_at) > now ? 'Próximo' : 'Vigencia';
    card.append(node('p', `${label} · ${readableTime(notice.starts_at)} al ${readableTime(notice.ends_at)}`, 'notice-time'));
  } else if (notice.date) {
    const issued = date.format(new Date(`${notice.date}T12:00:00-05:00`));
    card.append(node('p', `Aviso del ${issued}. Horario sin confirmar.`, 'notice-time'));
  }

  const districts = notice.zones.filter((zone) => zone.districts.length);
  if (districts.length) {
    const details = node('details', undefined, 'notice-districts');
    details.append(node('summary', 'Ver distritos'));
    const list = node('ul');
    for (const zone of districts) list.append(node('li', `${zone.province}: ${zone.districts.join(', ')}`));
    details.append(list);
    card.append(details);
  }
  if (kind === 'meteorological' && notice.number) {
    card.append(node('p', `SENAMHI · Aviso n.º ${notice.number}`, 'notice-reference'));
  }
  return card;
}

export function startNotices(container: HTMLElement) {
  const status = container.querySelector<HTMLElement>('#notices-status')!;
  const content = container.querySelector<HTMLElement>('#notices-content')!;
  let snapshot: Snapshot | undefined;
  let lastRender = '';
  let loading = false;
  let requestFailed = false;

  function render() {
    const now = Date.now();
    const outdated = snapshot && now - Date.parse(snapshot.checked_at) > limits.age;
    const current = snapshot && !outdated && !requestFailed ? snapshot : undefined;
    const parts = (['ravines', 'meteorological'] as const).map((kind) => ({
      kind, source: current?.[kind],
      notices: current?.[kind].notices.filter((notice) => active(notice, now)) ?? [],
    }));
    const message = current
      ? `Consulta a SENAMHI · ${readableTime(current.checked_at)} · hora de Perú`
      : snapshot
        ? `Información sin actualizar. Última consulta: ${readableTime(snapshot.checked_at)}, hora de Perú.`
        : 'No se pudieron verificar los avisos en la app. Consulta las fuentes oficiales.';
    if (status.textContent !== message) status.textContent = message;
    const signature = JSON.stringify(parts.map((p) => [p.source?.status, p.notices,
      p.notices.map((notice) => Boolean(notice.starts_at && Date.parse(notice.starts_at) > now))]));
    if (signature === lastRender) return;
    lastRender = signature;
    const previouslyOpen = new Set([...content.querySelectorAll<HTMLDetailsElement>('details[open]')]
      .map((details) => details.closest('li')?.className));
    const fragment = document.createDocumentFragment();
    for (const { kind, source, notices } of parts) {
      const title = kind === 'ravines' ? 'Posible activación de quebradas' : 'Avisos meteorológicos';
      const section = node('section', undefined, 'notice-group');
      section.append(node('h3', title));
      if (notices.length) {
        const list = node('ul', undefined, 'notice-cards');
        for (const notice of [...notices].sort((a, b) => levels[b.level].weight - levels[a.level].weight)) {
          const card = noticeCard(notice, kind, now);
          const details = card.querySelector('details');
          if (details && previouslyOpen.has(card.className)) details.open = true;
          list.append(card);
        }
        section.append(list);
        const numbers = new Set(notices.map((notice) => notice.number).filter(Boolean));
        if (kind === 'ravines') {
          const label = numbers.size === 1 ? `SENAMHI · Aviso n.º ${[...numbers][0]}` : 'Fuente: SENAMHI';
          section.append(node('p', label, 'notice-reference'));
        }
      } else {
        const note = source?.status === 'empty' ? 'Sin confirmación para Piura. Verifica el boletín oficial.'
          : source?.status === 'ok' ? 'La información consultada ya quedó fuera de vigencia.'
            : 'Sin información verificable en la app.';
        section.append(node('p', note, 'notice-note'));
      }
      section.append(officialLink(kind));
      fragment.append(section);
    }
    content.replaceChildren(fragment);
  }

  async function refresh() {
    if (loading || document.hidden) return;
    loading = true;
    try {
      const response = await fetch(`${import.meta.env.BASE_URL}avisos.json`, {
        cache: 'no-store', signal: AbortSignal.timeout(8000),
      });
      if (!response.ok) throw new Error('No hay un resumen disponible');
      const data: Snapshot = await response.json();
      if (!data || data.version !== 1 || data.region !== 'Piura' || !validDate(data.checked_at)
          || Date.parse(data.checked_at) > Date.now() + 2 * 60_000
          || !validFeed(data.meteorological) || !validFeed(data.ravines)) throw new Error('Resumen inválido');
      snapshot = data;
      requestFailed = false;
    } catch {
      requestFailed = true;
    } finally {
      loading = false;
      render();
    }
  }

  void refresh();
  window.setInterval(() => { void refresh(); }, limits.refresh);
  window.setInterval(() => { if (!document.hidden && lastRender) render(); }, 60_000);
  document.addEventListener('visibilitychange', () => { void refresh(); });
}
