import { ref, watch } from 'vue';
import { http } from './api';

const KEY = 'nm-theme';
const media = typeof window !== 'undefined' ? window.matchMedia('(prefers-color-scheme: dark)') : null;

function read() {
    try {
        return localStorage.getItem(KEY);
    } catch {
        return null;
    }
}

/** Préférence : 'light' | 'dark' | 'system' ; isDark : thème effectivement appliqué. */
export const themePref = ref(read() || 'system');
export const isDark = ref(document.documentElement.classList.contains('dark'));

function apply() {
    const dark = themePref.value === 'dark' || (themePref.value === 'system' && !!media?.matches);
    document.documentElement.classList.toggle('dark', dark);
    isDark.value = dark;
}

media?.addEventListener('change', apply);

watch(themePref, (value) => {
    try {
        localStorage.setItem(KEY, value);
    } catch {
        /* stockage indisponible : on garde la préférence en mémoire */
    }
    apply();
    http.put('/me/theme', { theme: value }).catch(() => {});
});

export function initTheme(serverPref) {
    if (!read() && serverPref) themePref.value = serverPref;
    apply();
}

export function cycleTheme() {
    themePref.value = { light: 'dark', dark: 'system', system: 'light' }[themePref.value] || 'system';
}

/** Lit une couleur de jeton CSS (pour Cytoscape / ECharts). */
export function token(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(`--nm-${name}`).trim();
}
