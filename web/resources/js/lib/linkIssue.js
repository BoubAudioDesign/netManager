// Contrôle de liaison d'un port (moteur : linkcheck.py) — un seul sens de trafic à zéro sur un port connecté
import { ago } from './format';

export const LINK_ISSUES = {
    no_rx: {
        short: 'Rien reçu',
        text: "Le port émet mais ne reçoit rien de l'appareil branché : câble défectueux, appareil figé, en veille ou bloqué.",
    },
    no_tx: {
        short: 'Rien émis',
        text: "Le port reçoit du trafic mais n'émet rien vers l'appareil : câble défectueux ou port bloqué côté switch.",
    },
};

// lien négocié à 10 Mb/s sans rien recevoir : signature d'un PC en veille (Wake-on-LAN garde le lien au minimum)
export const isAsleep = (port) => port?.link_issue === 'no_rx' && port.speed_mbps === 10;
const ASLEEP = {
    short: 'En veille ?',
    text: "Lien à 10 Mb/s sans aucun trafic reçu : appareil probablement en veille (réveil réseau). Si ce n'est pas le cas : câble ou appareil.",
};
export const linkIssueInfo = (port) => (isAsleep(port) ? ASLEEP : LINK_ISSUES[port?.link_issue]);

export function linkIssueText(port) {
    const i = linkIssueInfo(port);
    if (!i) return '';
    return `${i.text}${port.link_issue_since ? ` Depuis : ${ago(port.link_issue_since)}.` : ''}`;
}
