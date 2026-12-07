<script setup>
import { computed, ref } from 'vue';
import { Head, Link } from '@inertiajs/vue3';
import { Cable, HelpCircle, Laptop, Search, Wifi } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Tabs from '../../Components/ui/Tabs.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import Toggle from '../../Components/ui/Toggle.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import { useSort } from '../../lib/useSort';
import { ago } from '../../lib/format';
import { useAutoRefresh } from '../../lib/useAutoRefresh';

const props = defineProps({ clients: Array });
const tab = ref('all');
const q = ref('');
const onlineOnly = ref(true);
useAutoRefresh(['clients'], { ms: 10000 });

const base = computed(() => props.clients.filter((c) => !onlineOnly.value || c.online));
const tabs = computed(() => [
    { key: 'all', label: 'Tous', count: base.value.length },
    { key: 'wifi', label: 'Wifi', count: base.value.filter((c) => c.connection === 'wifi').length },
    { key: 'wired', label: 'Filaires', count: base.value.filter((c) => c.connection === 'wired').length },
]);
const list = computed(() => {
    const s = q.value.trim().toLowerCase();
    return base.value.filter((c) =>
        (tab.value === 'all' || c.connection === tab.value) &&
        (!s || [c.hostname, c.alias, c.ip, c.mac, c.ssid, c.device?.name].some((v) => v && String(v).toLowerCase().includes(s))));
});
const sort = useSort(list, 'clients', {
    name: (c) => c.alias || c.hostname,
    place: (c) => [c.device?.name, c.connection === 'wifi' ? c.ssid : c.interface_name].filter(Boolean).join(' · '),
    seen: (c) => (c.online ? Number.MAX_SAFE_INTEGER : Date.parse(c.last_seen_at) || null),
});
const icons = { wifi: Wifi, wired: Cable, unknown: HelpCircle };

function signalTone(s) {
    if (!s) return 'text-muted';
    return s >= -60 ? 'text-ok' : s >= -72 ? 'text-warn' : 'text-bad';
}
</script>

<template>
    <Head title="Clients" />
    <Card flush>
        <template #title>
            <div class="relative">
                <Search class="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted" />
                <input v-model="q" class="nm-input w-72 pl-8" placeholder="Nom, IP, MAC, SSID, équipement…" />
            </div>
        </template>
        <template #actions><Toggle v-model="onlineOnly" label="En ligne uniquement" /></template>
        <div class="px-4 pt-2"><Tabs v-model="tab" :tabs="tabs" /></div>
        <div class="overflow-x-auto">
            <table v-if="list.length" class="nm-table">
                <thead><tr>
                    <SortTh :sort="sort" k="name">Client</SortTh><SortTh :sort="sort" k="ip">Adresse IP</SortTh>
                    <SortTh :sort="sort" k="mac">MAC</SortTh><SortTh :sort="sort" k="place">Connecté à</SortTh>
                    <SortTh :sort="sort" k="vlan">VLAN</SortTh><SortTh :sort="sort" k="signal">Signal</SortTh>
                    <SortTh :sort="sort" k="tx_rate">Débit</SortTh><SortTh :sort="sort" k="seen">Vu</SortTh><th />
                </tr></thead>
                <tbody>
                    <tr v-for="c in sort.rows.value" :key="c.id" :class="!c.online && 'opacity-55'">
                        <td>
                            <div class="flex items-center gap-2.5">
                                <component :is="icons[c.connection] || Laptop" class="size-4 text-muted" />
                                <span class="font-medium">{{ c.alias || c.hostname || 'Inconnu' }}</span>
                            </div>
                        </td>
                        <td class="nm-mono">{{ c.ip || '—' }}</td>
                        <td class="nm-mono">{{ c.mac }}</td>
                        <td>
                            <Link v-if="c.device" :href="`/devices/${c.device.id}`" class="hover:text-primary">{{ c.device.name }}</Link>
                            <span class="text-muted"> · {{ c.connection === 'wifi' ? c.ssid : c.interface_name }}</span>
                            <span v-if="c.via_uplink" class="block text-xs text-muted"
                                title="Vu sur un port montant : le client est derrière un équipement non adopté (emplacement approximatif)">
                                derrière {{ c.behind || 'un équipement non géré' }}
                            </span>
                        </td>
                        <td>{{ c.vlan || '—' }}</td>
                        <td :class="signalTone(c.signal)">{{ c.signal ? c.signal + ' dBm' : '—' }}</td>
                        <td class="text-xs text-muted">{{ c.tx_rate || '—' }}</td>
                        <td class="text-xs text-muted">{{ c.online ? 'En ligne' : ago(c.last_seen_at) }}</td>
                        <td class="text-right">
                            <Link :href="`/access?tab=devices&mac=${encodeURIComponent(c.mac)}&name=${encodeURIComponent(c.alias || c.hostname || '')}`"
                                class="text-xs text-primary hover:underline">Autoriser</Link>
                        </td>
                    </tr>
                </tbody>
            </table>
            <EmptyState v-else :icon="Laptop" title="Aucun client" text="Les clients sont relevés dans les tables MAC, ARP, DHCP et CAPsMAN à chaque collecte." />
        </div>
    </Card>
</template>
