<script setup>
import { computed } from 'vue';
import BandwidthGauge from './BandwidthGauge.vue';
import { directed } from '../lib/traffic';

/**
 * Jauges entrant / sortant d'une interface (valeurs du dernier sondage). Maximum : capacité de la liaison si elle est
 * renseignée, sinon vitesse négociée du port.
 */
const props = defineProps({
    iface: { type: Object, default: null }, // { rx_bps, tx_bps, speed_mbps, oper_up }
    invert: Boolean,
    capacityIn: { type: Number, default: null }, // Mbit/s
    capacityOut: { type: Number, default: null },
    labels: { type: Array, default: () => ['Entrant', 'Sortant'] },
    size: { type: String, default: 'md' },
});

const values = computed(() => directed(props.iface, props.invert));
const speed = computed(() => (props.iface?.oper_up && props.iface?.speed_mbps ? props.iface.speed_mbps * 1e6 : null));
const maxIn = computed(() => (props.capacityIn ? props.capacityIn * 1e6 : speed.value));
const maxOut = computed(() => (props.capacityOut ? props.capacityOut * 1e6 : speed.value));
</script>

<template>
    <div class="flex items-start justify-center gap-4">
        <BandwidthGauge :value="values.in" :max="maxIn" :label="labels[0]" color="var(--nm-traffic-in)" :size="size" />
        <BandwidthGauge :value="values.out" :max="maxOut" :label="labels[1]" color="var(--nm-traffic-out)" :size="size" />
    </div>
</template>
