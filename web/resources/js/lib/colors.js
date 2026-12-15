import { ref } from 'vue';
import { http } from './api';
import { token } from './theme';

/**
 * Couleurs des graphiques, jauges, faces avant et charge de la carte, propres à chaque utilisateur.
 * Chaque clé est un jeton CSS `--nm-<clé>` défini par le thème (clair / sombre) dans app.css ; une couleur choisie
 * le remplace pour les deux thèmes (style en ligne sur <html>). Préférence enregistrée dans users.chart_colors.
 * La liste des clés est reprise côté serveur (AuthController::COLOR_KEYS).
 */
export const COLOR_GROUPS = [
    {
        title: 'Trafic : courbes et jauges',
        items: [
            ['traffic-in', 'Entrant / descendant'],
            ['traffic-out', 'Sortant / montant'],
            ['traffic-in-peak', 'Pic entrant (historique)'],
            ['traffic-out-peak', 'Pic sortant (historique)'],
        ],
    },
    {
        title: "Taux d'utilisation",
        items: [
            ['load-ok', 'Normal (carte : moins de 30 %)'],
            ['load-warn', 'Élevé (jauges : 80 % ; carte : 30 à 70 %)'],
            ['load-crit', 'Saturé (jauges : 95 % ; carte : plus de 70 %)'],
        ],
    },
    {
        title: 'Face avant des équipements',
        items: [
            ['port-10g', 'Port à 10 G et plus'],
            ['port-1g', 'Port à 1 G'],
            ['port-100', 'Port à 100 M ou moins'],
            ['port-off', 'Port déconnecté'],
        ],
    },
];
export const COLOR_KEYS = COLOR_GROUPS.flatMap((g) => g.items.map(([k]) => k));
const HEX = /^#[0-9a-f]{6}$/;

/** Couleurs choisies ({clé: '#rrggbb'}) ; colorsVersion change à chaque application (graphiques à redessiner). */
export const chartColors = ref({});
export const colorsVersion = ref(0);

function clean(map) {
    return Object.fromEntries(Object.entries(map || {}).filter(([k, v]) => COLOR_KEYS.includes(k) && HEX.test(String(v).toLowerCase()))
        .map(([k, v]) => [k, String(v).toLowerCase()]));
}

function apply() {
    const style = document.documentElement.style;
    for (const key of COLOR_KEYS) {
        const v = chartColors.value[key];
        if (v) style.setProperty(`--nm-${key}`, v);
        else style.removeProperty(`--nm-${key}`);
    }
    colorsVersion.value++;
}

export function initColors(saved) {
    chartColors.value = clean(saved);
    apply();
}

let saveTimer = null;
/** Applique tout de suite et enregistre (regroupé : le sélecteur de couleur émet en continu). */
export function setColors(map) {
    chartColors.value = clean(map);
    apply();
    clearTimeout(saveTimer);
    const colors = Object.keys(chartColors.value).length ? chartColors.value : null;
    saveTimer = setTimeout(() => http.put('/me/chart-colors', { colors }).catch(() => {}), 500);
}

/** Couleur du thème courant pour une clé (sans le choix de l'utilisateur). */
export function themeColor(key) {
    const style = document.documentElement.style;
    const own = style.getPropertyValue(`--nm-${key}`);
    style.removeProperty(`--nm-${key}`);
    const value = token(key);
    if (own) style.setProperty(`--nm-${key}`, own);
    return value;
}

/** Couleur effective (choix de l'utilisateur ou thème) : pour ECharts / Cytoscape, qui ne lisent pas var(). */
export const color = (key) => token(key);
