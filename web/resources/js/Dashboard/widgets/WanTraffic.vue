<script setup>
import { Cable } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import TrafficHistory from '../../Components/TrafficHistory.vue';
import { bps } from '../../lib/format';

defineProps({ wan: Object });
</script>

<template>
    <Card class="h-full" title="Trafic Internet" :subtitle="wan ? `${wan.device} · ${wan.interface}` : ''">
        <template v-if="wan" #actions>
            <span class="text-xs text-muted">↓ <b class="text-fg">{{ bps(wan.rx_bps) }}</b> · ↑ <b class="text-fg">{{ bps(wan.tx_bps) }}</b></span>
        </template>
        <TrafficHistory v-if="wan" :interface-id="wan.interface_id" :labels="['Descendant', 'Montant']" />
        <EmptyState v-else :icon="Cable" title="Pas encore de données de trafic"
            text="Définissez le routeur principal et laissez tourner la collecte quelques minutes." />
    </Card>
</template>
