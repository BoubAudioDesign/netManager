<script setup>
import { computed, ref } from 'vue';
import { Head, Link } from '@inertiajs/vue3';
import { Cable, HelpCircle, Laptop, Search, Wifi } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Tabs from '../../Components/ui/Tabs.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import Toggle from '../../Components/ui/Toggle.vue';
import { ago } from '../../lib/format';

const props = defineProps({ clients: Array });
const tab = ref('all');
const q = ref('');
const onlineOnly = ref(true);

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
                <thead><tr><th>Client</th><th>Adresse IP</th><th>MAC</th><th>Connecté à</th><th>VLAN</th><th>Signal</th><th>Débit</th><th>Vu</th></tr></thead>
                <tbody>
                    <tr v-for="c in list" :key="c.id" :class="!c.online && 'opacity-55'">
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
                        </td>
                        <td>{{ c.vlan || '—' }}</td>
                        <td :class="signalTone(c.signal)">{{ c.signal ? c.signal + ' dBm' : '—' }}</td>
                        <td class="text-xs text-muted">{{ c.tx_rate || '—' }}</td>
                        <td class="text-xs text-muted">{{ c.online ? 'En ligne' : ago(c.last_seen_at) }}</td>
                    </tr>
                </tbody>
            </table>
            <EmptyState v-else :icon="Laptop" title="Aucun client" text="Les clients sont relevés dans les tables MAC, ARP, DHCP et CAPsMAN à chaque collecte." />
        </div>
    </Card>
</template>
