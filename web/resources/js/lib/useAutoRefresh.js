import { onBeforeUnmount, onMounted } from 'vue';
import { router } from '@inertiajs/vue3';

/**
 * Rafraîchit les données de la page (rechargement partiel Inertia) à intervalle régulier, tant que l'onglet
 * est visible. Les données temps réel viennent du sondeur SNMP (≈ 10 s) et des traps.
 * @param {string[]} only   props à recharger
 * @param {number|(() => number)} ms  intervalle (fonction : réévaluée à chaque cycle, ex. plus rapide pendant une tâche)
 * @param {() => boolean} paused  suspend le rafraîchissement (formulaire en cours d'édition…)
 */
export function useAutoRefresh(only, { ms = 5000, paused = () => false } = {}) {
    let timer = null;
    let busy = false;

    let stopped = false;
    const interval = () => (typeof ms === 'function' ? ms() : ms);
    function schedule() {
        if (!stopped) timer = setTimeout(() => { tick(); schedule(); }, interval());
    }

    function tick() {
        if (busy || document.visibilityState !== 'visible' || paused()) return;
        busy = true;
        router.reload({
            only,
            preserveScroll: true,
            preserveState: true,
            showProgress: false,
            onFinish: () => (busy = false),
        });
    }
    function onVisible() {
        if (document.visibilityState === 'visible') tick();
    }

    onMounted(() => {
        schedule();
        document.addEventListener('visibilitychange', onVisible);
    });
    onBeforeUnmount(() => {
        stopped = true;
        clearTimeout(timer);
        document.removeEventListener('visibilitychange', onVisible);
    });
}
