<script setup>
import { computed } from 'vue';

// Mini-graphique de débit d'un port : points [[sortant, entrant], …] (vu du client : [reçu ↓, envoyé ↑]), même échelle.
// Couleurs du port, comme l'historique et les jauges : entrant (rx) = traffic-in, sortant (tx) = traffic-out
const props = defineProps({
    points: { type: Array, default: () => [] },
    width: { type: Number, default: 96 },
    height: { type: Number, default: 22 },
});
const max = computed(() => Math.max(1, ...props.points.flat().map((v) => Number(v) || 0)));
function path(k) {
    const n = props.points.length;
    if (n < 2) return '';
    const h = props.height - 2;
    return props.points.map((p, i) => {
        const x = (i / (n - 1)) * props.width;
        const y = 1 + h - ((Number(p[k]) || 0) / max.value) * h;
        return `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(' ');
}
const down = computed(() => path(0));
const up = computed(() => path(1));
const area = computed(() => (down.value ? `${down.value} L${props.width},${props.height} L0,${props.height} Z` : ''));
</script>

<template>
    <svg :width="width" :height="height" :viewBox="`0 0 ${width} ${height}`" class="block overflow-visible" aria-hidden="true">
        <line :x1="0" :x2="width" :y1="height - 0.5" :y2="height - 0.5" class="stroke-line" stroke-width="1" />
        <path v-if="area" :d="area" class="fill-traffic-out/15" />
        <path v-if="down" :d="down" class="stroke-traffic-out" fill="none" stroke-width="1.5" stroke-linejoin="round" />
        <path v-if="up" :d="up" class="stroke-traffic-in" fill="none" stroke-width="1.2" stroke-linejoin="round" />
    </svg>
</template>
