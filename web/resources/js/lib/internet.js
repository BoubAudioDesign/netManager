// Liaisons Internet d'un routeur (facts.internet) : mode et état de la détection automatique RouterOS.
export const DETECT_STATES = {
    internet: 'Internet joignable',
    wan: 'Classée WAN (sans accès Internet vérifié)',
    lan: 'Classée LAN',
    'no-link': 'Pas de lien',
    slave: 'Membre d’un pont',
    unknown: 'Inconnu',
};

export const internetMode = (link) => (link?.mode === 'auto' ? 'détection automatique' : 'manuelle');

/** Texte d'infobulle : « Liaison Internet manuelle · Internet joignable (12ms) ». */
export function internetInfo(link) {
    if (!link) return '';
    const parts = [`Liaison Internet ${internetMode(link)}`];
    if (link.state) parts.push(DETECT_STATES[link.state] || link.state);
    if (link.rtt) parts[parts.length - 1] += ` (${link.rtt})`;
    return parts.join(' · ');
}
