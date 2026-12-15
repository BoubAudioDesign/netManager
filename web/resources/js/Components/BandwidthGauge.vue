<script setup>
import { computed } from 'vue';
import { bps } from '../lib/format';

/**
 * Jauge demi-cercle d'un débit instantané, rapportée au débit maximal (vitesse du port ou capacité de la liaison).
 * Sans maximum connu (tunnel, VLAN…), seule la valeur est affichée.
 */
const props = defineProps({
    value: { type: Number, default: null }, // bit/s
    max: { type: Number, default: null }, // bit/s
    label: { type: String, default: '' },
    color: { type: String, default: 'var(--nm-traffic-in)' }, // couleur CSS (jeton du thème ou choix de l'utilisateur)
    size: { type: String, default: 'md' }, // sm | md
});

const R = 40;
const LENGTH = Math.PI * R;
const ratio = computed(() => (props.max && props.value != null ? Math.min(1, Math.max(0, props.value / props.max)) : 0));
const percent = computed(() => (props.max && props.value != null ? (props.value / props.max) * 100 : null));
// couleur du sens, puis orange au-delà de 80 % et rouge au-delà de 95 % de la capacité
const stroke = computed(() => (percent.value >= 95 ? 'var(--nm-load-crit)' : percent.value >= 80 ? 'var(--nm-load-warn)' : props.color));
const title = computed(() => [
    props.label,
    props.value == null ? 'pas de mesure' : bps(props.value),
    props.max ? `sur ${bps(props.max)} (${percent.value.toFixed(1)} %)` : 'débit maximal inconnu',
].join(' · '));
</script>

<template>
    <div class="flex flex-col items-center" :title="title">
        <svg viewBox="0 0 100 56" :class="size === 'sm' ? 'w-24' : 'w-32'">
            <path d="M10 50 A40 40 0 0 1 90 50" fill="none" stroke="currentColor" class="text-surface-2" stroke-width="9" stroke-linecap="round" />
            <path d="M10 50 A40 40 0 0 1 90 50" fill="none" :stroke="stroke" stroke-width="9" stroke-linecap="round"
                :stroke-dasharray="LENGTH" :stroke-dashoffset="LENGTH * (1 - ratio)" class="transition-[stroke-dashoffset] duration-700"
                :opacity="ratio > 0 ? 1 : 0" />
        </svg>
        <div :class="['-mt-5 font-semibold tabular-nums leading-tight', size === 'sm' ? 'text-sm' : 'text-base']">
            {{ value == null ? '—' : bps(value) }}
        </div>
        <div class="text-[11px] text-muted">
            {{ label }}<template v-if="percent != null"> · {{ percent < 1 && percent > 0 ? '< 1' : percent.toFixed(0) }} %</template>
        </div>
    </div>
</template>
