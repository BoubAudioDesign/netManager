<script setup>
import { inject } from 'vue';
import Card from '../../Components/ui/Card.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import { bps, portNum } from '../../lib/format';
import { useSort } from '../../lib/useSort';

const props = defineProps({ busiest: Array });
const sort = useSort(() => props.busiest, 'dashboard-busiest');
const openPortHistory = inject('openPortHistory');
</script>

<template>
    <Card class="h-full" title="Ports les plus chargés" flush>
        <table v-if="busiest.length" class="nm-table">
            <thead><tr><SortTh :sort="sort" k="name">Port</SortTh><SortTh :sort="sort" k="device">Équipement</SortTh>
                <SortTh :sort="sort" k="rx_bps" align="right">Réception</SortTh><SortTh :sort="sort" k="tx_bps" align="right">Émission</SortTh></tr></thead>
            <tbody>
                <tr v-for="p in sort.rows.value" :key="p.id" class="clickable" @click="openPortHistory(p.id)">
                    <td class="nm-mono" :title="p.name">{{ portNum(p) }}</td>
                    <td>{{ p.device }}</td>
                    <td class="text-right tabular-nums">{{ bps(p.rx_bps) }}</td>
                    <td class="text-right tabular-nums">{{ bps(p.tx_bps) }}</td>
                </tr>
            </tbody>
        </table>
        <EmptyState v-else title="Aucune mesure" text="Les débits apparaissent après deux collectes." />
    </Card>
</template>
