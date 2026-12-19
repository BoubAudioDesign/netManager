<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import * as echarts from 'echarts/core';
import { LineChart } from 'echarts/charts';
import { DataZoomComponent, GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { Loader2, ZoomOut } from 'lucide-vue-next';
import { isDark, token } from '../lib/theme';
import { colorsVersion } from '../lib/colors';
import { bps } from '../lib/format';
import { http } from '../lib/api';
import { RANGES, stepLabel } from '../lib/traffic';

echarts.use([LineChart, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, CanvasRenderer]);

/**
 * Historique du trafic d'une interface : période au choix (1 h à 1 an), zoom à la molette, au glisser ou au curseur.
 * Un zoom recharge la fenêtre visible avec le palier le plus fin disponible (points bruts, 5 min, 1 h, 1 jour) ;
 * moyenne par tranche, pics (maximum) affichables depuis la légende.
 */
const props = defineProps({
    interfaceId: { type: Number, required: true },
    invert: Boolean, // sens inversés (liaison mesurée côté distant)
    labels: { type: Array, default: () => ['Entrant', 'Sortant'] },
    range: { type: String, default: '1h' },
    height: { type: String, default: 'h-64' },
    compact: Boolean, // widget : pas de curseur de zoom, molette avec Ctrl
});

const rangeKey = ref(props.range);
const zoom = ref(null); // { from, to } : fenêtre rechargée après un zoom
const result = ref(null);
const loading = ref(false);
const el = ref(null);
let chart = null;
let observer = null;
let timer = null;
let zoomTimer = null;
let pointer = null; // [x, y] de la souris sur le graphique, null hors du graphique
let seq = 0;

const span = computed(() => RANGES.find((r) => r[0] === rangeKey.value)?.[1] ?? 86400);

async function load() {
    const now = Math.floor(Date.now() / 1000);
    const from = zoom.value?.from ?? now - span.value;
    const to = zoom.value?.to ?? now;
    const mine = ++seq;
    loading.value = true;
    try {
        const { data } = await http.get(`/traffic/interfaces/${props.interfaceId}/series`, { params: { from, to } });
        if (mine === seq) {
            result.value = data;
            render();
        }
    } catch {
        // affichage précédent conservé
    } finally {
        if (mine === seq) loading.value = false;
    }
}

function selectRange(key) {
    rangeKey.value = key;
    zoom.value = null;
    load();
}

function resetZoom() {
    zoom.value = null;
    load();
}

// pics masqués par défaut (affichables depuis la légende)
const legendSelected = { ['Pic ' + props.labels[0].toLowerCase()]: false, ['Pic ' + props.labels[1].toLowerCase()]: false };

function render() {
    if (!chart || !result.value) return;
    const fg = token('muted');
    const line = token('line');
    const pts = result.value.points;
    const [iIn, iOut, mIn, mOut] = props.invert ? [2, 1, 4, 3] : [1, 2, 3, 4];
    const area = (name, idx, color) => ({
        name, type: 'line', showSymbol: false, connectNulls: false, sampling: 'lttb',
        lineStyle: { width: 1.6, color }, itemStyle: { color },
        areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: color + '55' }, { offset: 1, color: color + '05' }]) },
        data: pts.map((p) => [p[0] * 1000, p[idx]]),
    });
    const peak = (name, idx, color) => ({
        name, type: 'line', showSymbol: false, connectNulls: false,
        lineStyle: { width: 1, type: 'dashed', color }, itemStyle: { color },
        data: pts.map((p) => [p[0] * 1000, p[idx]]),
    });
    const current = chart.getOption()?.legend?.[0]?.selected;
    chart.setOption({
        animation: false,
        grid: { left: 8, right: 12, top: 28, bottom: props.compact ? 4 : 44, containLabel: true },
        legend: { top: 0, right: 0, textStyle: { color: fg }, icon: 'roundRect', itemWidth: 10, itemHeight: 4, selected: current || legendSelected },
        tooltip: {
            trigger: 'axis', backgroundColor: token('surface'), borderColor: line, textStyle: { color: token('fg') },
            valueFormatter: (v) => (v == null ? '—' : bps(v)),
        },
        xAxis: {
            type: 'time', min: result.value.from * 1000, max: result.value.to * 1000,
            axisLine: { lineStyle: { color: line } }, axisLabel: { color: fg, hideOverlap: true }, splitLine: { show: false },
        },
        yAxis: { type: 'value', min: 0, axisLabel: { color: fg, formatter: (v) => bps(v) }, splitLine: { lineStyle: { color: line } } },
        dataZoom: [
            { type: 'inside', filterMode: 'none', zoomOnMouseWheel: props.compact ? 'ctrl' : true, moveOnMouseMove: true, start: 0, end: 100 },
            ...(props.compact ? [] : [{
                type: 'slider', filterMode: 'none', height: 18, bottom: 8, start: 0, end: 100, showDetail: false,
                borderColor: line, textStyle: { color: fg }, fillerColor: token('traffic-in') + '1f',
            }]),
        ],
        series: [
            area(props.labels[0], iIn, token('traffic-in')),
            area(props.labels[1], iOut, token('traffic-out')),
            peak('Pic ' + props.labels[0].toLowerCase(), mIn, token('traffic-in-peak')),
            peak('Pic ' + props.labels[1].toLowerCase(), mOut, token('traffic-out-peak')),
        ],
    }, { notMerge: true });
    // rechargement sous la souris : repère replacé à sa position (sinon il reste sur l'ancienne heure, décalé)
    if (pointer) chart.dispatchAction({ type: 'showTip', x: pointer[0], y: pointer[1] });
}

// zoom : fenêtre visible rechargée plus finement quand elle est nettement plus étroite que les données affichées
function onZoom() {
    clearTimeout(zoomTimer);
    zoomTimer = setTimeout(() => {
        const dz = chart?.getOption()?.dataZoom?.[0];
        if (!dz || !result.value) return;
        const { from, to } = result.value;
        const a = Math.floor((dz.startValue ?? from * 1000) / 1000);
        const b = Math.ceil((dz.endValue ?? to * 1000) / 1000);
        if (b - a < 120 || (b - a) * 1.5 > to - from) return;
        zoom.value = { from: a, to: b };
        load();
    }, 500);
}

onMounted(() => {
    chart = echarts.init(el.value);
    chart.on('datazoom', onZoom);
    // position de la souris sur le graphique : la période glissante n'est pas avancée pendant le survol
    chart.getZr().on('mousemove', (e) => (pointer = [e.offsetX, e.offsetY]));
    chart.getZr().on('globalout', () => (pointer = null));
    observer = new ResizeObserver(() => chart?.resize());
    observer.observe(el.value);
    load();
    // période glissante : mise à jour toutes les 30 s (sauf zoom figé)
    timer = setInterval(() => {
        if (!zoom.value && !pointer && document.visibilityState === 'visible') load();
    }, 30000);
});
onBeforeUnmount(() => {
    clearInterval(timer);
    clearTimeout(zoomTimer);
    observer?.disconnect();
    chart?.dispose();
});
watch(() => [props.interfaceId, props.invert], () => { zoom.value = null; load(); });
watch([isDark, colorsVersion], render);

const info = computed(() => {
    const r = result.value;
    if (!r) return '';
    return `Pas ${stepLabel(r.step)} · ${r.res ? `agrégé (${stepLabel(r.res)})` : 'points bruts'}`;
});
const zoomText = computed(() => {
    if (!zoom.value) return '';
    const f = (t) => new Date(t * 1000).toLocaleString('fr-FR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
    return `${f(zoom.value.from)} → ${f(zoom.value.to)}`;
});
</script>

<template>
    <div class="space-y-1.5">
        <div class="flex flex-wrap items-center gap-1">
            <button v-for="[key, , label] in RANGES" :key="key" type="button"
                :class="['rounded-md px-2 py-0.5 text-xs transition', rangeKey === key && !zoom ? 'bg-primary text-white' : 'text-muted hover:bg-hover hover:text-fg']"
                @click="selectRange(key)">{{ label }}</button>
            <button v-if="zoom" type="button" class="ml-1 inline-flex items-center gap-1 rounded-md bg-primary-soft px-2 py-0.5 text-xs text-primary"
                title="Revenir à la période choisie" @click="resetZoom">
                <ZoomOut class="size-3.5" />{{ zoomText }}
            </button>
            <span class="ml-auto flex items-center gap-1 text-[11px] text-muted"
                :title="compact ? 'Zoom : Ctrl + molette sur le graphique' : 'Zoom : molette ou curseur sous le graphique ; glisser pour se déplacer'">
                <Loader2 v-if="loading" class="size-3 animate-spin" />{{ info }}
            </span>
        </div>
        <div ref="el" :class="['w-full', height]" />
        <p v-if="result && !result.points.length" class="text-center text-xs text-muted">Aucune mesure sur cette période.</p>
    </div>
</template>
