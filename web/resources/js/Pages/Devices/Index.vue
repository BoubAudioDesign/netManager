<script setup>
import { computed, ref } from 'vue';
import { Head, useForm, usePage } from '@inertiajs/vue3';
import { BellOff, ChevronDown, ChevronRight, Plus, Radar, Search, Server } from 'lucide-vue-next';
import Button from '../../Components/ui/Button.vue';
import Card from '../../Components/ui/Card.vue';
import Badge from '../../Components/ui/Badge.vue';
import StatusDot from '../../Components/ui/StatusDot.vue';
import OfflineAck from '../../Components/OfflineAck.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import Tabs from '../../Components/ui/Tabs.vue';
import DeviceIcon from '../../Components/DeviceIcon.vue';
import DeviceDrawer from '../../Components/DeviceDrawer.vue';
import DeviceForm from '../../Components/DeviceForm.vue';
import { ADOPTION_LABELS, ROLE_LABELS, uptime } from '../../lib/format';
import { http } from '../../lib/api';
import { runJob } from '../../lib/useJobFlow';
import { useAutoRefresh } from '../../lib/useAutoRefresh';
import OrderReset from '../../Components/ui/OrderReset.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import { useSort } from '../../lib/useSort';
import { router } from '@inertiajs/vue3';

const props = defineProps({ devices: Array, credentials: Array, plugins: Array, hasSeed: Boolean });
const page = usePage();
const role = computed(() => page.props.auth?.user?.role);
const isAdmin = computed(() => role.value === 'admin');
const canOperate = computed(() => ['operator', 'admin'].includes(role.value));

const tab = ref('all');
const q = ref('');
const drawer = ref(null);
const showForm = ref(false);
const discovering = ref(false);
const adopting = ref(null);
useAutoRefresh(['devices'], { ms: 10000, paused: () => showForm.value });

const tabs = computed(() => [
    { key: 'all', label: 'Tous', count: props.devices.filter((d) => d.adoption_state !== 'ignored').length },
    { key: 'pending', label: 'En attente', count: props.devices.filter((d) => ['pending', 'adopting'].includes(d.adoption_state)).length },
    { key: 'router', label: 'Routeurs' },
    { key: 'switch', label: 'Switches' },
    { key: 'ap', label: 'Bornes' },
    { key: 'ignored', label: 'Ignorés' },
]);

const filtered = computed(() => {
    const s = q.value.trim().toLowerCase();
    return props.devices.filter((d) => {
        if (tab.value === 'ignored') { if (d.adoption_state !== 'ignored') return false; }
        else if (d.adoption_state === 'ignored') return false;
        if (tab.value === 'pending' && !['pending', 'adopting'].includes(d.adoption_state)) return false;
        if (['router', 'switch', 'ap'].includes(tab.value) && d.role !== tab.value) return false;
        return !s || [d.name, d.host, d.model, d.mac].some((v) => v && v.toLowerCase().includes(s));
    });
});

const sort = useSort(filtered, 'devices', {
    state: (d) => (d.adoption_state === 'managed' ? d.status : d.adoption_state),
    ports: (d) => d.ports_total ? d.ports_up : null,
}, { reorder: true });

// équipements hors ligne dont la panne est acquittée : section à part, en bas du tableau (repliable)
const isAcked = (d) => d.adoption_state === 'managed' && d.status === 'offline' && !!d.offline_ack;
const ackedOpen = ref(localStorage.getItem('nm.devices.ackedOpen') !== '0');
function toggleAcked() {
    ackedOpen.value = !ackedOpen.value;
    localStorage.setItem('nm.devices.ackedOpen', ackedOpen.value ? '1' : '0');
}
const sections = computed(() => {
    const acked = sort.rows.value.filter(isAcked);
    return [
        { key: 'main', rows: sort.rows.value.filter((d) => !isAcked(d)) },
        ...(acked.length ? [{ key: 'acked', rows: ackedOpen.value ? acked : [], count: acked.length }] : []),
    ];
});
const reload = () => router.reload({ only: ['devices'] });

function discover() {
    discovering.value = true;
    runJob(() => http.post('/discovery/run'), {
        success: (job) => job.result?.message || 'Découverte terminée.',
        pending: () => (discovering.value = false),
    });
}

function adopt(d) {
    adopting.value = d.id;
    runJob(() => http.post(`/devices/${d.id}/adopt`), {
        success: d.role === 'ap' ? `Borne « ${d.name} » passée en mode CAP.` : `« ${d.name} » adopté.`,
        pending: () => (adopting.value = null),
    });
}

function ignore(d) {
    router.post(`/devices/${d.id}/ignore`, {}, { preserveScroll: true });
}

function restore(d) {
    router.post(`/devices/${d.id}/restore`, {}, { preserveScroll: true });
}
</script>

<template>
    <Head title="Équipements" />
    <Card flush>
        <template #title>
            <div class="flex flex-wrap items-center gap-3">
                <div class="relative">
                    <Search class="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted" />
                    <input v-model="q" class="nm-input w-64 pl-8" placeholder="Rechercher nom, IP, modèle, MAC…" />
                </div>
            </div>
        </template>
        <template #actions>
            <Button v-if="canOperate" :icon="Radar" :loading="discovering" :disabled="!hasSeed" :title="hasSeed ? '' : 'Définissez le routeur principal'" @click="discover">Découvrir</Button>
            <Button v-if="isAdmin" variant="primary" :icon="Plus" @click="showForm = true">Ajouter</Button>
        </template>

        <div class="px-4 pt-2"><Tabs v-model="tab" :tabs="tabs" /></div>

        <div class="overflow-x-auto">
            <table v-if="filtered.length" class="nm-table">
                <OrderReset :sort="sort" />
                <thead>
                    <tr>
                        <SortTh :sort="sort" k="name">Nom</SortTh><SortTh :sort="sort" k="state">État</SortTh>
                        <SortTh :sort="sort" k="model">Modèle</SortTh><SortTh :sort="sort" k="host">Adresse IP</SortTh>
                        <SortTh :sort="sort" k="os_version">Version</SortTh><SortTh :sort="sort" k="ports">Ports</SortTh>
                        <SortTh :sort="sort" k="clients_count">Clients</SortTh><SortTh :sort="sort" k="uptime_seconds">Uptime</SortTh><th />
                    </tr>
                </thead>
                <tbody v-for="sec in sections" :key="sec.key">
                    <tr v-if="sec.key === 'acked'" class="clickable" :title="ackedOpen ? 'Replier' : 'Déplier'" @click="toggleAcked">
                        <td colspan="9" class="bg-surface-2 py-2 text-xs font-medium text-muted">
                            <span class="inline-flex items-center gap-1.5">
                                <component :is="ackedOpen ? ChevronDown : ChevronRight" class="size-3.5" /><BellOff class="size-3.5" />
                                Pannes acquittées <span class="tabular-nums">({{ sec.count }})</span>
                            </span>
                        </td>
                    </tr>
                    <tr v-for="d in sec.rows" :key="d.id" v-bind="sec.key === 'main' ? sort.dragRow(d) : {}" :class="['clickable', sec.key === 'acked' && 'opacity-60']" @click="drawer = d.id">
                        <td>
                            <div class="flex items-center gap-3">
                                <DeviceIcon :role="d.role" size="sm" />
                                <div>
                                    <div class="font-medium">{{ d.name }} <Badge v-if="d.is_seed" tone="blue">principal</Badge> <Badge v-if="d.isolated" tone="amber" title="Routeur isolé (NAT) : ce qui est derrière lui n'est pas intégré">isolé</Badge></div>
                                    <div class="text-xs text-muted">{{ ROLE_LABELS[d.role] }}<span v-if="d.plugin"> · {{ d.plugin }}</span></div>
                                </div>
                            </div>
                        </td>
                        <td>
                            <Badge v-if="d.adoption_state !== 'managed'" :tone="d.adoption_state === 'pending' ? 'blue' : 'gray'">{{ ADOPTION_LABELS[d.adoption_state] }}</Badge>
                            <span v-else class="inline-flex items-center gap-1.5"><StatusDot :status="d.status" label /><OfflineAck :device="d" @change="reload" /></span>
                        </td>
                        <td>{{ d.model || '—' }}</td>
                        <td class="nm-mono">{{ d.host || '—' }}</td>
                        <td>{{ d.os_version || '—' }}</td>
                        <td class="tabular-nums">{{ d.ports_total ? `${d.ports_up}/${d.ports_total}` : '—' }}</td>
                        <td class="tabular-nums">{{ d.clients_count }}</td>
                        <td>{{ uptime(d.uptime_seconds) }}</td>
                        <td class="text-right" @click.stop>
                            <div v-if="canOperate && d.adoption_state === 'pending'" class="flex justify-end gap-1.5">
                                <Button size="sm" variant="ghost" @click="ignore(d)">Ignorer</Button>
                                <Button size="sm" variant="primary" :loading="adopting === d.id" @click="adopt(d)">Adopter</Button>
                            </div>
                            <Button v-else-if="canOperate && d.adoption_state === 'ignored'" size="sm" @click="restore(d)">Restaurer</Button>
                        </td>
                    </tr>
                </tbody>
            </table>
            <EmptyState v-else :icon="Server" title="Aucun équipement"
                :text="hasSeed ? 'Lancez une découverte depuis le routeur principal.' : 'Commencez par ajouter le routeur principal (cochez « Routeur principal »).'" />
        </div>
    </Card>

    <DeviceDrawer :device-id="drawer" @close="drawer = null" />
    <DeviceForm :open="showForm" :credentials="credentials" :plugins="plugins" @close="showForm = false" />
</template>
