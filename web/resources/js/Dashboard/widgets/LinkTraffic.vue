<script setup>
import { computed } from 'vue';
import { Link } from '@inertiajs/vue3';
import Card from '../../Components/ui/Card.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import TrafficGauges from '../../Components/TrafficGauges.vue';
import TrafficHistory from '../../Components/TrafficHistory.vue';
import { directionLabels, KIND_LABELS, useCatalog, useLive } from '../../lib/traffic';

/** Trafic d'une liaison suivie (page Trafic) : jauges rapportées à sa capacité et historique. Réglage : cfg.link_id. */
const props = defineProps({ cfg: { type: Object, default: () => ({}) } });
const catalog = useCatalog();
const link = computed(() => catalog.value?.links.find((l) => l.id === props.cfg?.link_id) || null);
const live = useLive(() => [link.value?.interface_id]);
const labels = computed(() => directionLabels(link.value?.kind));
</script>

<template>
    <Card class="h-full" :title="link ? link.name : 'Liaison'"
        :subtitle="link?.interface ? `${KIND_LABELS[link.kind]} · ${link.interface.device} · ${link.interface.name}` : ''">
        <template v-if="link" #actions>
            <Link :href="`/traffic?link=${link.id}`" class="text-xs text-primary hover:underline">Détail</Link>
        </template>
        <template v-if="link">
            <TrafficGauges :iface="live[link.interface_id] || link.interface" :invert="link.invert" :labels="labels" size="sm"
                :capacity-in="link.capacity_in_mbps" :capacity-out="link.capacity_out_mbps" />
            <TrafficHistory class="mt-2" :interface-id="link.interface_id" :invert="link.invert" :labels="labels" range="6h" height="h-40" compact />
        </template>
        <EmptyState v-else-if="catalog" title="Liaison introuvable" text="Elle a été retirée de la page Trafic : choisissez-en une autre (roue dentée en mode Personnaliser)." />
        <div v-else class="py-8 text-center text-xs text-muted">Chargement…</div>
    </Card>
</template>
