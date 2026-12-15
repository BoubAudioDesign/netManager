<script setup>
import { computed } from 'vue';
import { Link } from '@inertiajs/vue3';
import Card from '../../Components/ui/Card.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import TrafficGauges from '../../Components/TrafficGauges.vue';
import TrafficHistory from '../../Components/TrafficHistory.vue';
import { useLive } from '../../lib/traffic';

/** Trafic d'un port (ou de toute interface) : jauges temps réel et historique. Réglage : cfg.interface_id. */
const props = defineProps({ cfg: { type: Object, default: () => ({}) } });
const id = computed(() => props.cfg?.interface_id || null);
const live = useLive(() => [id.value]);
const iface = computed(() => live[id.value] || null);
const title = computed(() => (iface.value ? (iface.value.physical ? `Port ${iface.value.number}` : iface.value.name) : 'Port'));
</script>

<template>
    <Card class="h-full" :title="title" :subtitle="iface ? [iface.device, iface.comment || iface.neighbor_name].filter(Boolean).join(' · ') : ''">
        <template v-if="iface" #actions>
            <Link :href="`/traffic?tab=ports&device=${iface.device_id}&port=${id}`" class="text-xs text-primary hover:underline">Détail</Link>
        </template>
        <template v-if="id">
            <TrafficGauges :iface="iface" size="sm" />
            <TrafficHistory class="mt-2" :interface-id="id" range="6h" height="h-40" compact />
        </template>
        <EmptyState v-else title="Aucun port choisi" text="Personnaliser → roue dentée du widget pour choisir le port." />
    </Card>
</template>
