<script setup>
import { computed, ref } from 'vue';
import { Head, usePage } from '@inertiajs/vue3';
import { LayoutGrid, Maximize, Network } from 'lucide-vue-next';
import Button from '../Components/ui/Button.vue';
import Toggle from '../Components/ui/Toggle.vue';
import EmptyState from '../Components/ui/EmptyState.vue';
import TopologyGraph from '../Components/TopologyGraph.vue';
import DeviceDrawer from '../Components/DeviceDrawer.vue';
import { http } from '../lib/api';
import { toastError, toastSuccess } from '../lib/toasts';

const props = defineProps({ devices: Array, links: Array, clients: Array });
const showClients = ref(false);
const drawer = ref(null);
const graph = ref(null);

const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));

function move({ id, x, y }) {
    const d = props.devices.find((x) => x.id === id);
    if (d) Object.assign(d, { map_x: x, map_y: y });
    if (canOperate.value) http.put(`/devices/${id}/position`, { x, y }).catch(() => toastError('Position non enregistrée.'));
}

function reorganize() {
    if (!confirm('Réorganiser automatiquement la carte ? Les positions choisies à la main seront remplacées.')) return;
    const pos = graph.value?.autoLayout() || {};
    const positions = Object.entries(pos).map(([id, p]) => ({ id: Number(id), x: Math.round(p.x), y: Math.round(p.y) }));
    for (const p of positions) {
        const d = props.devices.find((x) => x.id === p.id);
        if (d) Object.assign(d, { map_x: p.x, map_y: p.y });
    }
    http.put('/topology/positions', { positions })
        .then(() => toastSuccess('Carte réorganisée.'))
        .catch(() => toastError('Positions non enregistrées.'));
}
</script>

<template>
    <Head title="Topologie" />
    <div class="flex h-[calc(100vh-7.5rem)] flex-col overflow-hidden rounded-xl border border-line bg-surface">
        <div class="flex flex-wrap items-center gap-4 border-b border-line px-4 py-2.5">
            <Toggle v-model="showClients" :label="`Afficher les clients (${clients.length})`" />
            <span v-if="canOperate" class="hidden text-xs text-muted sm:inline">Glissez les équipements pour organiser la carte ; la position est mémorisée.</span>
            <div class="flex-1" />
            <Button v-if="canOperate" size="sm" :icon="LayoutGrid" @click="reorganize">Réorganiser</Button>
            <Button size="sm" :icon="Maximize" @click="graph?.fit()">Recentrer</Button>
        </div>
        <div class="relative flex-1 bg-[radial-gradient(var(--nm-line)_1px,transparent_1px)] [background-size:20px_20px]">
            <TopologyGraph v-if="devices.length" ref="graph" :devices="devices" :links="links" :clients="clients"
                :show-clients="showClients" @select="(id) => (drawer = id)" @move="move" />
            <EmptyState v-else :icon="Network" title="Aucun équipement"
                text="Ajoutez le routeur principal dans Équipements puis lancez une découverte." />
        </div>
    </div>
    <DeviceDrawer :device-id="drawer" @close="drawer = null" />
</template>
