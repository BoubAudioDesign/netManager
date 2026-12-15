<script setup>
import { computed, ref } from 'vue';
import { Head, router, usePage } from '@inertiajs/vue3';
import { LayoutGrid, Maximize, Network } from 'lucide-vue-next';
import Button from '../Components/ui/Button.vue';
import Toggle from '../Components/ui/Toggle.vue';
import EmptyState from '../Components/ui/EmptyState.vue';
import TopologyGraph from '../Components/TopologyGraph.vue';
import DeviceDrawer from '../Components/DeviceDrawer.vue';
import ClientDrawer from '../Components/ClientDrawer.vue';
import { http } from '../lib/api';
import { useAutoRefresh } from '../lib/useAutoRefresh';
import { toastError, toastSuccess } from '../lib/toasts';

const props = defineProps({ devices: Array, links: Array, wans: { type: Array, default: () => [] }, clients: Array });
// charge des liaisons : mesures du sondeur (≈ 10 s) relues toutes les 15 s
useAutoRefresh(['links', 'wans'], { ms: 15000 });
const showClients = ref(false);
const drawer = ref(null);
const clientDrawer = ref(null); // client cliqué sur la carte : fiche détail
const graph = ref(null);

const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));

// position mémorisée localement (sans redessiner la carte), puis enregistrée
function remember(positions) {
    for (const p of positions) {
        const d = props.devices.find((x) => x.id === p.id);
        if (d) Object.assign(d, { map_x: p.x, map_y: p.y, map_parent_id: p.parent_id });
    }
}

// équipement déplacé : position figée, relative à son équipement amont (absolue pour une racine)
function move({ id, x, y, parent_id }) {
    remember([{ id, x, y, parent_id }]);
    if (canOperate.value) http.put(`/devices/${id}/position`, { x, y, parent_id }).catch(() => toastError('Position non enregistrée.'));
}

// anciennes positions absolues : converties une fois en positions relatives (ou automatiques)
function convert(positions) {
    remember(positions);
    if (canOperate.value) http.put('/topology/positions', { positions }).catch(() => {});
}

function reorganize() {
    if (!confirm('Réorganiser automatiquement la carte ? Les positions choisies à la main seront remplacées.')) return;
    const positions = graph.value?.autoLayout() || [];
    remember(positions);
    http.put('/topology/positions', { positions })
        .then(() => toastSuccess('Carte réorganisée.'))
        .catch(() => toastError('Positions non enregistrées.'));
}

// position figée oubliée depuis le panneau de l'équipement : carte redessinée
function positionReset() {
    router.reload({ only: ['devices'] });
}
</script>

<template>
    <Head title="Topologie" />
    <div class="flex h-[calc(100vh-7.5rem)] flex-col overflow-hidden rounded-xl border border-line bg-surface">
        <div class="flex flex-wrap items-center gap-4 border-b border-line px-4 py-2.5">
            <Toggle v-model="showClients" :label="`Afficher les clients (${clients.length})`" />
            <span v-if="canOperate" class="hidden text-xs text-muted sm:inline">Glissez les équipements pour organiser la carte : la position est figée par rapport à l'équipement amont, et tout ce qui est en aval suit.</span>
            <div class="flex-1" />
            <span class="hidden items-center gap-2 text-xs text-muted md:inline-flex" title="Flèches sur les liaisons : charge vers l'aval (↓) et vers l'amont (↑), mesurée sur le port amont">
                Charge
                <span class="inline-flex items-center gap-1"><span class="size-2 rounded-full bg-load-ok" />&lt; 30 %</span>
                <span class="inline-flex items-center gap-1"><span class="size-2 rounded-full bg-load-warn" />30–70 %</span>
                <span class="inline-flex items-center gap-1"><span class="size-2 rounded-full bg-load-crit" />&gt; 70 %</span>
            </span>
            <Button v-if="canOperate" size="sm" :icon="LayoutGrid" @click="reorganize">Réorganiser</Button>
            <Button size="sm" :icon="Maximize" @click="graph?.fit()">Recentrer</Button>
        </div>
        <div class="relative flex-1 bg-[radial-gradient(var(--nm-line)_1px,transparent_1px)] [background-size:20px_20px]">
            <TopologyGraph v-if="devices.length" ref="graph" :devices="devices" :links="links" :wans="wans" :clients="clients"
                :show-clients="showClients" @select="(id) => { clientDrawer = null; drawer = id; }"
                @select-client="(id) => { drawer = null; clientDrawer = id; }" @move="move" @convert="convert" />
            <EmptyState v-else :icon="Network" title="Aucun équipement"
                text="Ajoutez le routeur principal dans Équipements puis lancez une découverte." />
        </div>
    </div>
    <DeviceDrawer :device-id="drawer" @close="drawer = null" @position-reset="positionReset" />
    <ClientDrawer :client-key="clientDrawer" @close="clientDrawer = null" />
</template>
