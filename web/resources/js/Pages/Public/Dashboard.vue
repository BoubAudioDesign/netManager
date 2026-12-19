<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, provide, ref } from 'vue';
import { Head } from '@inertiajs/vue3';
import { Maximize } from 'lucide-vue-next';
import { SPAN_CLASSES, WIDGET_MAP } from '../../Dashboard/registry';
import PortHistoryModal from '../../Components/PortHistoryModal.vue';
import { setPublicToken } from '../../lib/api';
import { initColors } from '../../lib/colors';
import { isDark } from '../../lib/theme';
import { useAutoRefresh } from '../../lib/useAutoRefresh';

/**
 * Tableau de bord publié par lien, sans authentification (écran de contrôle) : lecture seule, rafraîchi en continu.
 * Thème : ?theme=dark | light, sinon celui du système. Couleurs : celles du propriétaire du tableau.
 */
const props = defineProps({ name: String, token: String, layout: Array, data: Object, colors: Object, showClients: Boolean });
setPublicToken(props.token);
initColors(props.colors);
useAutoRefresh(['data'], { ms: 15000 });

const query = new URLSearchParams(window.location.search);
const dark = query.get('theme') ? query.get('theme') === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches;
document.documentElement.classList.toggle('dark', dark);
isDark.value = dark;

// lecture seule : pas de panneau d'équipement ; un clic sur un port ouvre son trafic (jauges et historique)
provide('openDevice', () => {});
const portHistory = ref(null);
provide('openPortHistory', (id) => (portHistory.value = id));

const widgets = computed(() => props.layout.filter((i) => WIDGET_MAP[i.type || i.id]).map((i) => {
    const def = WIDGET_MAP[i.type || i.id];
    return { ...i, def, props: def.props(props.data) };
}));

const now = ref(new Date());
const clock = setInterval(() => (now.value = new Date()), 1000);
onBeforeUnmount(() => clearInterval(clock));
const time = computed(() => now.value.toLocaleString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit', second: '2-digit' }));
// ajusté à l'écran : toute la disposition tient dans la hauteur de la fenêtre, sans défilement (réduction par
// `transform: scale`, largeur compensée, recalculée au chargement des données et au redimensionnement) ; ?fit=0 pour
// garder la taille normale. Pas de `zoom` CSS : les graphiques (ECharts) y placent mal le repère sous la souris.
const fitEnabled = query.get('fit') !== '0';
const root = ref(null);
const scale = ref(1);
let fitting = false;
let fitTimer = null;
async function fit(reset = false) {
    if (!fitEnabled || !root.value || fitting) return;
    fitting = true;
    try {
        if (reset) scale.value = 1; // fenêtre redimensionnée : on repart de la taille normale
        // la réduction élargit la mise en page, donc change sa hauteur : quelques itérations convergent
        for (let k = 0; k < 6; k++) {
            await nextTick();
            // hauteur de la mise en page avant réduction (une transformation ne change pas la mise en page)
            const h = root.value.offsetHeight;
            const next = Math.max(0.3, Math.min(1, window.innerHeight / h));
            if (Math.abs(next - scale.value) < 0.004) break;
            scale.value = Math.floor(next * 1000) / 1000;
        }
    } finally {
        fitting = false;
    }
}
const refit = (reset = false) => {
    clearTimeout(fitTimer);
    fitTimer = setTimeout(() => fit(reset === true), 150);
};
const onResize = () => refit(true);
let observer = null;
onMounted(() => {
    if (!fitEnabled) return;
    document.documentElement.style.overflow = 'hidden';
    window.addEventListener('resize', onResize);
    observer = new ResizeObserver(() => refit());
    observer.observe(root.value);
    refit(true);
});
onBeforeUnmount(() => {
    window.removeEventListener('resize', onResize);
    observer?.disconnect();
    clearTimeout(fitTimer);
});

const fullscreen = () => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()).catch(() => {});
</script>

<template>
    <Head :title="name" />
    <div ref="root" :class="['bg-bg p-4', !fitEnabled && 'min-h-screen']" :style="fitEnabled ? { transform: `scale(${scale})`, transformOrigin: '0 0', width: `${100 / scale}%` } : undefined">
        <header class="mb-4 flex items-center gap-3">
            <h1 class="text-lg font-semibold">{{ name }}</h1>
            <span class="ml-auto text-sm tabular-nums text-muted">{{ time }}</span>
            <button class="rounded-lg p-1.5 text-muted hover:bg-hover hover:text-fg" title="Plein écran" aria-label="Plein écran" @click="fullscreen">
                <Maximize class="size-4" />
            </button>
        </header>
        <div class="grid grid-flow-row-dense grid-cols-12 gap-4">
            <div v-for="wg in widgets" :key="wg.id" :class="SPAN_CLASSES[wg.w]">
                <component :is="wg.def.component" v-if="wg.props" v-bind="wg.props" :cfg="wg.def.multi ? wg.cfg : undefined" class="h-full" />
            </div>
        </div>
    </div>
    <PortHistoryModal :interface-id="portHistory" readonly :clients="showClients" @close="portHistory = null" />
</template>
