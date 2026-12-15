export function bps(v) {
    if (v === null || v === undefined) return '—';
    const units = ['bit/s', 'kbit/s', 'Mbit/s', 'Gbit/s'];
    let i = 0;
    let n = Number(v);
    while (n >= 1000 && i < units.length - 1) {
        n /= 1000;
        i++;
    }
    return `${n.toFixed(n < 10 && i > 0 ? 1 : 0)} ${units[i]}`;
}

export function speed(mbps) {
    if (!mbps) return '—';
    if (mbps >= 1000) return `${mbps / 1000} Gbit/s`;
    return `${mbps} Mbit/s`;
}

export function speedShort(mbps) {
    if (!mbps) return '';
    return mbps >= 1000 ? `${mbps / 1000}G` : `${mbps}M`;
}

export function uptime(seconds) {
    if (!seconds && seconds !== 0) return '—';
    const d = Math.floor(seconds / 86400);
    const h = Math.floor((seconds % 86400) / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    if (d) return `${d} j ${h} h`;
    if (h) return `${h} h ${m} min`;
    return `${m} min`;
}

// uptime RouterOS « 1d2h48m35s500ms » → « 1 j 2 h »
export function rosUptime(v) {
    if (!v) return null;
    const m = String(v).match(/(?:(\d+)w)?(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m(?!s))?(?:(\d+)s)?/);
    if (!m || !m[0]) return v;
    const [, w = 0, d = 0, h = 0, min = 0, sec = 0] = m.map((x) => Number(x || 0));
    return uptime(w * 604800 + d * 86400 + h * 3600 + min * 60 + sec);
}

export function dateTime(iso) {
    if (!iso) return '—';
    return new Date(iso).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' });
}

const rtf = new Intl.RelativeTimeFormat('fr', { numeric: 'auto' });

export function ago(iso) {
    if (!iso) return 'jamais';
    const diff = (new Date(iso).getTime() - Date.now()) / 1000;
    const abs = Math.abs(diff);
    if (abs < 60) return rtf.format(Math.round(diff), 'second');
    if (abs < 3600) return rtf.format(Math.round(diff / 60), 'minute');
    if (abs < 86400) return rtf.format(Math.round(diff / 3600), 'hour');
    return rtf.format(Math.round(diff / 86400), 'day');
}

/** Convertit une valeur <input type="datetime-local"> (heure locale) en ISO UTC. */
export function localToIso(value) {
    return value ? new Date(value).toISOString() : null;
}

/** Convertit un ISO en valeur <input type="datetime-local">. */
export function isoToLocal(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    const pad = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/**
 * Numéro affiché d'un port (le nom complet reste au survol), comme PortName::number côté serveur :
 * « GigabitEthernet1/0/48 » → « 48 », MikroTik d'après le nom d'usine : « ether8-SW-MAIN » (ether8) → « 8 »,
 * « sfp-sfpplus1 » → « SFP1 ». Préférer `number` / `port_number` fourni par le serveur.
 */
export function portNumber(name, defaultName = null) {
    let n = String(defaultName || name || '');
    if (n.includes('/') && !/^[^/]*\d+(\/\d+)+$/.test(n)) n = n.slice(n.lastIndexOf('/') + 1);
    let m = n.match(/^(?:sfp|qsfp)[a-z+-]*?(\d+)(?:-|$)/i);
    if (m) return `SFP${m[1]}`;
    m = n.match(/^(?:ether|combo)(\d+)(?:-|$)/i) || n.match(/(\d+)$/);
    return m ? m[1] : n;
}

/** Numéro d'un port (objet interface) et infobulle avec son nom complet et sa description. */
export const portNum = (p) => p?.number ?? portNumber(p?.name, p?.default_name);
export const portTitle = (p) => [p?.name, p?.comment].filter(Boolean).join(' · ');
/** Port d'un client : numéro (nom complet au survol, via clientPortTitle). */
export const clientPort = (c) => (c.connection === 'wifi' ? c.ssid : c.port_number ?? (c.interface_name ? portNumber(c.interface_name) : null));
export const clientPortTitle = (c) => (c.connection === 'wifi' ? null : c.interface_name);

export const ROLE_LABELS = { router: 'Routeur', switch: 'Switch', ap: 'Borne wifi', other: 'Autre' };
export const ADOPTION_LABELS = {
    managed: 'Géré',
    pending: "En attente d'adoption",
    adopting: 'Adoption…',
    ignored: 'Ignoré',
};

/** Nom d'interface abrégé : GigabitEthernet1/0/2 → GE1/0/2, Ten-GigabitEthernet1/0/49 → XGE1/0/49. */
const IFACE_ABBR = [
    [/^Ten-GigabitEthernet/i, 'XGE'], [/^FortyGigE/i, 'FGE'], [/^HundredGigE/i, 'HGE'], [/^M-GigabitEthernet/i, 'MGE'],
    [/^GigabitEthernet/i, 'GE'], [/^FastEthernet/i, 'FE'], [/^Bridge-Aggregation/i, 'BAGG'], [/^Vlan-interface/i, 'Vlan'],
];
export function ifaceShort(name) {
    if (!name) return '';
    for (const [re, abbr] of IFACE_ABBR) if (re.test(name)) return name.replace(re, abbr);
    return name;
}
