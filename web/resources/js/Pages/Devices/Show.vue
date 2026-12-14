<script setup>
import { computed, ref } from 'vue';
import { Head, Link, router, usePage } from '@inertiajs/vue3';
import { Activity, AlertTriangle, ArrowUp, ChevronLeft, HardDriveDownload, Loader2, Download, FileText, Pencil, PlugZap, Plus, RefreshCw, Save, ScrollText, ShieldCheck, SlidersHorizontal, Trash2, Zap } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Button from '../../Components/ui/Button.vue';
import Badge from '../../Components/ui/Badge.vue';
import Tabs from '../../Components/ui/Tabs.vue';
import Drawer from '../../Components/ui/Drawer.vue';
import StatusDot from '../../Components/ui/StatusDot.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import DeviceIcon from '../../Components/DeviceIcon.vue';
import SwitchPanel from '../../Components/SwitchPanel.vue';
import PortEditor from '../../Components/PortEditor.vue';
import DeviceForm from '../../Components/DeviceForm.vue';
import JobStatus from '../../Components/JobStatus.vue';
import PoeSettings from '../../Components/PoeSettings.vue';
import BulkPortEditor from '../../Components/BulkPortEditor.vue';
import SnmpSetup from '../../Components/SnmpSetup.vue';
import MacAuthRepair from '../../Components/MacAuthRepair.vue';
import ClientDrawer from '../../Components/ClientDrawer.vue';
import NeighborAddForm from '../../Components/NeighborAddForm.vue';
import { useAutoRefresh } from '../../lib/useAutoRefresh';
import SortTh from '../../Components/ui/SortTh.vue';
import { hasLiveLog, openDeviceLog } from '../../lib/deviceLog';
import { useSort } from '../../lib/useSort';
import { isAsleep, linkIssueInfo, linkIssueText } from '../../lib/linkIssue';
import { ago, bps, clientPort, clientPortTitle, dateTime, portNum, portNumber, portTitle, ROLE_LABELS, speed, uptime } from '../../lib/format';
import { http, JOB_LABELS } from '../../lib/api';
import { runJob } from '../../lib/useJobFlow';

const props = defineProps({
    device: Object, interfaces: Array, neighbors: Array, clients: Array, aps: Array, vlans: Array,
    jobs: Array, credentials: Array, plugins: Array, exports: { type: Array, default: () => [] },
    busy_ports: { type: Object, default: () => ({}) },
});
const clientDrawer = ref(null); // fiche détail d'un client (onglet Clients, colonne des ports)

const page = usePage();
const role = computed(() => page.props.auth?.user?.role);
const canOperate = computed(() => ['operator', 'admin'].includes(role.value));
const tab = ref('ports');
const selected = ref(null);
const editing = ref(false);
const busy = ref(false);
// données temps réel (sondeur SNMP) : rechargement partiel toutes les 5 s, suspendu pendant l'édition de l'équipement
// modification en cours : rafraîchissement rapide, la fin de tâche (et sa synchronisation) apparaît d'elle-même
const busyPorts = computed(() => (Array.isArray(props.busy_ports) ? {} : props.busy_ports || {}));
const hasBusy = computed(() => Object.keys(busyPorts.value).length > 0);
useAutoRefresh(['device', 'interfaces', 'clients', 'neighbors', 'aps', 'busy_ports', 'jobs'],
    { paused: () => editing.value, ms: () => (hasBusy.value ? 2000 : 5000) });

const physical = computed(() => props.interfaces.filter((i) => i.physical));
const logical = computed(() => props.interfaces.filter((i) => !i.physical));
const selectedPort = computed(() => props.interfaces.find((i) => i.id === selected.value) || null);
const poeTotal = computed(() => props.interfaces.reduce((s, i) => s + (i.poe_power_w || 0), 0));
const vlanName = (vid) => props.vlans.find((v) => v.vid === vid)?.name;
const clientsByPort = computed(() => {
    const m = {};
    for (const c of props.clients) (m[c.interface_name] ||= []).push(c);
    return m;
});

const tabs = computed(() => [
    { key: 'ports', label: 'Ports', count: physical.value.length },
    { key: 'clients', label: 'Clients', count: props.clients.length },
    { key: 'neighbors', label: 'Voisins', count: props.neighbors.length },
    ...(props.aps.length ? [{ key: 'aps', label: 'Bornes', count: props.aps.length }] : []),
    ...(props.device.facts?.poe?.supported ? [{ key: 'poe', label: 'PoE' }] : []),
    { key: 'logical', label: 'Interfaces logiques', count: logical.value.length },
    { key: 'info', label: 'Informations' },
    { key: 'jobs', label: 'Historique' },
]);

// ---- Tri des tableaux
const portSort = useSort(physical, 'device-ports', {
    name: (p) => p.position ?? p.name,
    state: (p) => (!p.admin_up ? 0 : p.oper_up ? 2 : 1),
    speed: (p) => (p.oper_up ? p.speed_mbps : null),
    vlan: (p) => (p.mode === 'trunk' ? 10000 + (p.pvid || 0) : p.active_vlans?.[0] ?? p.pvid),
    poe: (p) => (p.poe_supported ? p.poe_power_w || 0 : null),
    link: (p) => p.neighbor_name || (clientsByPort.value[p.name] || []).map((c) => c.alias || c.hostname || c.ip || c.mac)[0] || p.endpoint_names?.[0],
});
const clientSort = useSort(() => props.clients, 'device-clients', {
    name: (c) => c.alias || c.known?.name || c.hostname, group: (c) => c.known?.group, place: (c) => (c.connection === 'wifi' ? c.ssid : c.interface_name),
});
const addingNeighbor = ref(null); // voisin en cours d'ajout à l'inventaire
const neighborSort = useSort(() => props.neighbors, 'device-neighbors', {
    address: (n) => n.address || n.mac, model: (n) => n.board || n.platform,
});
const apSort = useSort(() => props.aps, 'device-aps');
const logicalSort = useSort(logical, 'device-logical');
const jobSort = useSort(() => props.jobs, 'device-jobs', { user: (j) => j.user || 'Système' });

// ---- Sélection multiple (configuration groupée)
const checked = ref([]); // ids
const bulkOpen = ref(false);
let lastIndex = null;
const checkedPorts = computed(() => physical.value.filter((p) => checked.value.includes(p.id)));
const allChecked = computed(() => physical.value.length > 0 && checked.value.length === physical.value.length);
function toggleCheck(p, index, event) {
    const on = !checked.value.includes(p.id);
    // Maj + clic : sélectionne (ou désélectionne) toute la plage depuis le dernier port cliqué
    const range = event.shiftKey && lastIndex !== null
        ? portSort.rows.value.slice(Math.min(lastIndex, index), Math.max(lastIndex, index) + 1).map((x) => x.id)
        : [p.id];
    const set = new Set(checked.value);
    range.forEach((id) => (on ? set.add(id) : set.delete(id)));
    checked.value = [...set];
    lastIndex = index;
}
function checkWhere(fn) {
    checked.value = physical.value.filter(fn).map((p) => p.id);
}
function bulkApplied() {
    bulkOpen.value = false;
    checked.value = [];
}

function sync() {
    busy.value = true;
    runJob(() => http.post(`/devices/${props.device.id}/sync`), { success: 'Synchronisation terminée.', pending: () => (busy.value = false) });
}
const exporting = ref(false);
function exportConfig() {
    exporting.value = true;
    runJob(() => http.post(`/devices/${props.device.id}/export`), {
        success: (job) => {
            if (job.result?.export_id) window.location.href = `/exports/${job.result.export_id}/download`;
            return job.result?.message || 'Configuration exportée.';
        },
        pending: () => (exporting.value = false),
        reload: false,
    }).then(() => router.reload({ only: ['exports'] }));
}
function formatSize(bytes) {
    return bytes >= 1024 ? `${(bytes / 1024).toFixed(1)} Ko` : `${bytes} o`;
}

function saveConfig() {
    if (!confirm(`Enregistrer la configuration courante de « ${props.device.name} » comme configuration de démarrage ?\n(Elle sera conservée au prochain redémarrage.)`)) return;
    busy.value = true;
    runJob(() => http.post(`/devices/${props.device.id}/save-config`), {
        success: "Configuration enregistrée sur l'équipement.", pending: () => (busy.value = false), reload: false,
    });
}
function test() {
    busy.value = true;
    runJob(() => http.post(`/devices/${props.device.id}/test`), {
        success: (j) => `Connexion OK — ${j.result?.facts?.model || ''} ${j.result?.facts?.os_version || ''}`,
        pending: () => (busy.value = false), reload: false,
    });
}
function remove() {
    if (confirm(`Supprimer « ${props.device.name} » de netManager ? (aucune modification sur l'équipement)`)) {
        router.delete(`/devices/${props.device.id}`);
    }
}
</script>

<template>
    <Head :title="device.name" />
    <div class="space-y-5">
        <Link href="/devices" class="inline-flex items-center gap-1 text-sm text-muted hover:text-fg"><ChevronLeft class="size-4" /> Équipements</Link>

        <Card>
            <div class="flex flex-wrap items-start gap-4">
                <DeviceIcon :role="device.role" size="lg" />
                <div class="min-w-0 flex-1">
                    <h2 class="flex flex-wrap items-center gap-2 text-lg font-semibold">
                        {{ device.name }}
                        <Badge v-if="device.is_seed" tone="blue">Routeur principal</Badge>
                        <Badge v-if="device.isolated" tone="amber" title="Ce qui est derrière lui (clients, VLAN, voisins côté réseau local) n'est pas intégré au reste du réseau">Isolé (NAT)</Badge>
                        <Badge v-if="device.is_controller" tone="blue">Contrôleur CAPsMAN</Badge>
                        <Badge v-if="device.facts.flat_vlan" tone="gray"
                               :title="device.facts.flat_vlan.tagged?.length
                                   ? `Aucun port trunk sur ce switch : les trames non taggées appartiennent au VLAN natif ${device.facts.flat_vlan.vid} du port amont (${device.facts.flat_vlan.via}) ; les VLAN taggés (${device.facts.flat_vlan.tagged.join(', ')}) le traversent tels quels.`
                                   : `Aucun port trunk sur ce switch : il transporte seulement le VLAN ${device.facts.flat_vlan.vid} du port amont (${device.facts.flat_vlan.via}). Ses clients sont rattachés à ce VLAN.`">
                            Sans trunk · VLAN {{ device.facts.flat_vlan.vid }}{{ device.facts.flat_vlan.tagged?.length ? ' natif' : '' }} (amont)
                        </Badge>
                    </h2>
                    <div class="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
                        <StatusDot :status="device.status" :adoption="device.adoption_state" label />
                        <span>{{ device.vendor }} {{ device.model || ROLE_LABELS[device.role] }}</span>
                        <span class="nm-mono">{{ device.host }}</span>
                        <span v-if="device.os_version">{{ device.plugin === 'mikrotik' ? 'RouterOS ' : 'Version ' }}{{ device.os_version }}</span>
                        <Link v-if="device.facts.firmware_pending" href="/firmware" class="inline-flex items-center gap-1 text-warn hover:underline"
                            :title="`${device.facts.firmware_pending.release} installée, active au prochain redémarrage (page Firmware)`">
                            <HardDriveDownload class="size-3.5" /> Redémarrage requis ({{ device.facts.firmware_pending.release }})</Link>
                        <span>Uptime {{ uptime(device.uptime_seconds) }}</span>
                        <span>Synchro {{ ago(device.last_sync_at) }}</span>
                        <button v-if="device.snmp_state === 'ok'" type="button" class="inline-flex items-center gap-1 text-ok" :title="`Sondage SNMP ${ago(device.snmp_polled_at)}`" @click="tab = 'info'"><Activity class="size-3.5" /> Temps réel</button>
                        <button v-else-if="device.snmp_state === 'error'" type="button" class="inline-flex items-center gap-1 text-warn" :title="device.snmp_error" @click="tab = 'info'"><Activity class="size-3.5" /> SNMP en erreur</button>
                        <button v-else-if="canOperate && device.facts.snmp_configurable && !device.snmp_state" type="button" class="inline-flex items-center gap-1 text-primary hover:underline" @click="tab = 'info'"><Activity class="size-3.5" /> Activer le temps réel</button>
                    </div>
                    <p v-if="device.last_error" class="mt-2 rounded-lg bg-bad/10 px-3 py-2 text-xs text-bad">{{ device.last_error }}</p>
                </div>
                <div class="flex flex-wrap gap-2">
                    <MacAuthRepair v-if="device.facts.mac_auth_issue" :device="device" />
                    <Button v-if="canOperate && device.facts.config_save" :icon="Save" :loading="busy" @click="saveConfig"
                        :variant="device.facts.config_unsaved ? 'primary' : undefined"
                        :title="device.facts.config_unsaved
                            ? 'Configuration non enregistrée : les dernières modifications seront perdues au redémarrage. Enregistrer (save / write memory)'
                            : 'Enregistrer la configuration courante (save / write memory)'">Enregistrer la config</Button>
                    <Button v-if="canOperate && device.plugin && device.host" :icon="Download" :loading="exporting" @click="exportConfig"
                        title="Exporter la configuration et la télécharger (conservée dans netManager)">Exporter la config</Button>
                    <Button v-if="canOperate && hasLiveLog(device)" :icon="ScrollText" title="Journal de l'équipement en temps réel, dans une nouvelle fenêtre"
                        @click="openDeviceLog(device)">Journal en direct</Button>
                    <Link v-if="canOperate && device.facts.firmware_upgrade" :href="`/firmware?device=${device.id}`">
                        <Button :icon="HardDriveDownload" title="Mettre à jour le firmware (page Firmware)">Firmware</Button></Link>
                    <Button v-if="canOperate && device.plugin" :icon="PlugZap" :loading="busy" @click="test">Tester</Button>
                    <Button v-if="canOperate && device.plugin" variant="primary" :icon="RefreshCw" :loading="busy" @click="sync">Synchroniser</Button>
                    <Button v-if="role === 'admin'" :icon="Pencil" @click="editing = true">Modifier</Button>
                    <Button v-if="role === 'admin'" variant="ghost" :icon="Trash2" title="Supprimer" @click="remove" />
                </div>
            </div>
            <div v-if="physical.length" class="mt-5">
                <SwitchPanel :interfaces="interfaces" :busy="busyPorts" :selected="selectedPort?.name" @select="(p) => (selected = p.id)" />
            </div>
            <p v-if="hasBusy" class="mt-3 flex items-center gap-2 text-sm text-warn">
                <Loader2 class="size-4 animate-spin" />
                Modification en cours<template v-if="Object.keys(busyPorts).filter((k) => k !== '*').length">
                    sur {{ Object.keys(busyPorts).filter((k) => k !== '*').length }} port(s)</template> — affichage mis à jour automatiquement à la fin de la tâche.
            </p>
            <div class="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4 lg:grid-cols-6">
                <div><div class="nm-label">Ports connectés</div>{{ physical.filter((p) => p.oper_up).length }} / {{ physical.length }}</div>
                <div><div class="nm-label">Clients</div>{{ clients.length }}</div>
                <div><div class="nm-label">PoE</div>{{ poeTotal.toFixed(1) }} W</div>
                <div><div class="nm-label">CPU</div>{{ device.cpu_load ?? '—' }} %</div>
                <div><div class="nm-label">Pilote</div>{{ device.facts.driver || device.driver || '—' }}</div>
                <div><div class="nm-label">Identifiant</div>{{ device.credential || 'Par défaut' }}</div>
            </div>
        </Card>

        <Card flush>
            <div class="px-4 pt-2"><Tabs v-model="tab" :tabs="tabs" /></div>
            <div v-if="tab === 'ports' && canOperate" class="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2 text-sm">
                <template v-if="checked.length">
                    <span class="font-medium">{{ checked.length }} port(s) sélectionné(s)</span>
                    <Button size="sm" variant="primary" :icon="SlidersHorizontal" @click="bulkOpen = true">Configurer</Button>
                    <Button size="sm" variant="ghost" @click="checked = []">Désélectionner</Button>
                </template>
                <span v-else class="text-muted">Cochez des ports (Maj + clic pour une plage) pour les configurer ensemble.</span>
                <span class="ml-auto flex flex-wrap items-center gap-1 text-xs text-muted">
                    Sélectionner :
                    <button type="button" class="rounded px-1.5 py-0.5 hover:bg-hover hover:text-fg" @click="checkWhere(() => true)">tous</button>
                    <button type="button" class="rounded px-1.5 py-0.5 hover:bg-hover hover:text-fg" @click="checkWhere((p) => p.mode === 'access' && !p.is_uplink)">accès</button>
                    <button v-if="physical.some((p) => p.poe_supported)" type="button" class="rounded px-1.5 py-0.5 hover:bg-hover hover:text-fg" @click="checkWhere((p) => p.poe_supported)">PoE</button>
                    <button type="button" class="rounded px-1.5 py-0.5 hover:bg-hover hover:text-fg" @click="checkWhere((p) => !p.oper_up)">déconnectés</button>
                </span>
            </div>
            <div class="overflow-x-auto">
                <table v-if="tab === 'ports'" class="nm-table">
                    <thead><tr>
                        <th v-if="canOperate" class="w-8"><input type="checkbox" class="accent-[var(--nm-primary)]" :checked="allChecked"
                            :indeterminate="checked.length > 0 && !allChecked" title="Tout sélectionner"
                            @change="checkWhere(() => !allChecked)" /></th>
                        <SortTh :sort="portSort" k="name">Port</SortTh><SortTh :sort="portSort" k="state">État</SortTh>
                        <SortTh :sort="portSort" k="speed">Vitesse</SortTh><SortTh :sort="portSort" k="vlan">VLAN</SortTh>
                        <SortTh :sort="portSort" k="poe">PoE</SortTh><SortTh :sort="portSort" k="link">Raccordé à</SortTh>
                        <SortTh :sort="portSort" k="rx_bps" align="right">↓ Réception</SortTh><SortTh :sort="portSort" k="tx_bps" align="right">↑ Émission</SortTh></tr></thead>
                    <tbody>
                        <tr v-for="(p, idx) in portSort.rows.value" :key="p.id" :class="['clickable', checked.includes(p.id) && 'bg-primary-soft/40']" @click="selected = p.id">
                            <td v-if="canOperate" @click.stop="toggleCheck(p, idx, $event)">
                                <input type="checkbox" class="pointer-events-none accent-[var(--nm-primary)]" :checked="checked.includes(p.id)" />
                            </td>
                            <td><span class="nm-mono" :title="portTitle(p)">{{ portNum(p) }}</span> <Loader2 v-if="busyPorts[p.name]" :class="['inline size-3.5 text-warn', busyPorts[p.name] === 'running' && 'animate-spin']"
                                :title="busyPorts[p.name] === 'running' ? 'Mise à jour en cours…' : 'Mise à jour en attente…'" /> <ArrowUp v-if="p.is_uplink" class="inline size-3.5 text-primary" /></td>
                            <td class="whitespace-nowrap"><Badge :tone="!p.admin_up ? 'gray' : p.oper_up ? 'green' : 'amber'">{{ !p.admin_up ? 'Désactivé' : p.oper_up ? 'Connecté' : 'Déconnecté' }}</Badge>
                                <Badge v-if="p.link_issue" :tone="isAsleep(p) ? 'amber' : 'red'" class="ml-1" :title="linkIssueText(p)"><AlertTriangle class="mr-0.5 inline size-3" />{{ linkIssueInfo(p)?.short }}</Badge></td>
                            <td>{{ p.oper_up ? speed(p.speed_mbps) : '—' }}</td>
                            <td>
                                <span v-if="p.mode === 'trunk'">Trunk <span class="text-muted">({{ p.tagged_vlans.join(', ') }}<template v-if="p.pvid"> · natif {{ p.pvid }}</template>)</span></span>
                                <span v-else-if="p.mode === 'access' && p.mac_auth" class="inline-flex flex-wrap items-center gap-1">
                                    <Badge tone="blue" :title="p.mac_auth_multi_vlan ? 'Authentification MAC multi-VLAN : un VLAN par device' : 'Authentification MAC (RADIUS)'">{{ p.mac_auth_multi_vlan ? 'MAC multi' : 'MAC' }}</Badge>
                                    <template v-if="p.active_vlans?.length">
                                        <span v-for="v in p.active_vlans" :key="v" :title="`VLAN actif (attribué par RADIUS)`">{{ v }} <span class="text-muted">{{ vlanName(v) }}</span></span>
                                        <span v-if="!p.active_vlans.includes(p.pvid)" class="text-xs text-muted">· défaut {{ p.pvid }}</span>
                                    </template>
                                    <span v-else :title="'Aucun device authentifié : VLAN par défaut du port'">{{ p.pvid }} <span class="text-muted">{{ vlanName(p.pvid) }}</span> <span class="text-xs text-muted">· aucune session</span></span>
                                </span>
                                <span v-else-if="p.mode === 'access'">{{ p.pvid }} <span class="text-muted">{{ vlanName(p.pvid) }}</span></span>
                                <span v-else class="text-muted">routé</span>
                            </td>
                            <td>
                                <span v-if="p.poe_supported" class="inline-flex items-center gap-1">
                                    <Zap :class="['size-3.5', p.poe_power_w ? 'text-warn' : 'text-muted']" />
                                    {{ p.poe_power_w ? p.poe_power_w + ' W' : (p.poe_mode === 'off' ? 'désactivé' : 'actif') }}
                                    <Badge v-if="p.poe_priority && p.poe_priority !== 'low'" :tone="p.poe_priority === 'critical' ? 'red' : 'amber'">{{ p.poe_priority === 'critical' ? 'critique' : 'haute' }}</Badge>
                                </span>
                                <span v-else class="text-muted">—</span>
                            </td>
                            <td class="max-w-80 truncate">
                                <template v-if="p.neighbor_name">{{ p.neighbor_name }}</template>
                                <template v-else>
                                    <template v-for="(c, i) in (clientsByPort[p.name] || []).slice(0, 2)" :key="c.id"><span v-if="i">, </span><button
                                        class="hover:text-primary hover:underline" title="Fiche détail du client" @click.stop="clientDrawer = c.id">{{ c.alias || c.known?.name || c.hostname || c.ip || c.mac }}</button></template>
                                    <template v-if="!(clientsByPort[p.name] || []).length && !p.endpoint_names?.length">—</template>
                                </template>
                                <span v-if="(clientsByPort[p.name] || []).length > 2" class="text-muted">+{{ clientsByPort[p.name].length - 2 }}</span>
                                <span v-for="e in (p.endpoint_names || []).slice(0, 2)" :key="e" class="ml-1.5 inline-flex items-center gap-1 text-primary" title="Device déclaré dans Authentification réseau">
                                    <ShieldCheck class="size-3.5" />{{ e }}
                                </span>
                                <span v-if="(p.endpoint_names || []).length > 2" class="text-xs text-primary"> +{{ p.endpoint_names.length - 2 }}</span>
                                <div v-if="p.oper_up && p.physical" class="nm-mono truncate text-xs text-muted" :title="(p.connected?.items || []).map((c) => c.mac).join(', ')">
                                    <template v-if="!p.connected?.total">aucune MAC apprise</template>
                                    <template v-else-if="p.is_uplink && p.connected.total > 2">{{ p.connected.total }} MAC</template>
                                    <template v-else>{{ p.connected.items.slice(0, 2).map((c) => c.mac).join(', ') }}<span v-if="p.connected.total > 2"> +{{ p.connected.total - 2 }}</span></template>
                                </div>
                            </td>
                            <td class="text-right tabular-nums">{{ bps(p.rx_bps) }}</td>
                            <td class="text-right tabular-nums">{{ bps(p.tx_bps) }}</td>
                        </tr>
                    </tbody>
                </table>

                <template v-else-if="tab === 'clients'">
                    <table v-if="clients.length" class="nm-table">
                        <thead><tr><SortTh :sort="clientSort" k="name">Client</SortTh><SortTh :sort="clientSort" k="group">Groupe</SortTh><SortTh :sort="clientSort" k="ip">IP</SortTh>
                            <SortTh :sort="clientSort" k="mac">MAC</SortTh><SortTh :sort="clientSort" k="place">Port / SSID</SortTh>
                            <SortTh :sort="clientSort" k="vlan">VLAN</SortTh><SortTh :sort="clientSort" k="signal">Signal</SortTh></tr></thead>
                        <tbody>
                            <tr v-for="c in clientSort.rows.value" :key="c.id" class="clickable" title="Fiche détail" @click="clientDrawer = c.id">
                                <td :style="c.known ? { boxShadow: `inset 3px 0 0 ${c.known.color || 'var(--color-primary)'}` } : null">
                                    <span :class="c.known && 'font-medium'">{{ c.alias || c.known?.name || c.hostname || '—' }}</span>
                                    <div v-if="c.known && (c.alias || c.hostname) && (c.alias || c.hostname) !== c.known.name" class="text-xs text-muted">{{ c.alias || c.hostname }}</div>
                                </td>
                                <td>
                                    <span v-if="c.known?.group" class="inline-flex items-center gap-1.5">
                                        <span class="size-2.5 rounded-full" :style="{ background: c.known.color }" />{{ c.known.group }}
                                    </span>
                                    <span v-else-if="c.known" class="text-xs text-muted">connu, sans groupe</span>
                                    <span v-else class="text-xs text-muted">—</span>
                                </td>
                                <td class="nm-mono">{{ c.ip || '—' }}</td>
                                <td class="nm-mono">{{ c.mac }}</td>
                                <td :title="clientPortTitle(c)">{{ clientPort(c) }}<span v-if="c.via_uplink" class="text-xs text-muted" title="Vu derrière un port montant (équipement non géré entre les deux)"> · derrière</span></td>
                                <td>{{ c.vlan || '—' }}</td>
                                <td>{{ c.signal ? c.signal + ' dBm' : '—' }}</td>
                            </tr>
                        </tbody>
                    </table>
                    <EmptyState v-else title="Aucun client connecté" />
                </template>

                <template v-else-if="tab === 'neighbors'">
                    <table v-if="neighbors.length" class="nm-table">
                        <thead><tr><SortTh :sort="neighborSort" k="interface">Port local</SortTh><SortTh :sort="neighborSort" k="identity">Voisin</SortTh>
                            <SortTh :sort="neighborSort" k="address">Adresse</SortTh><SortTh :sort="neighborSort" k="model">Modèle</SortTh>
                            <SortTh :sort="neighborSort" k="remote_interface">Port distant</SortTh><th v-if="canOperate" /></tr></thead>
                        <tbody>
                            <tr v-for="(n, i) in neighborSort.rows.value" :key="i" :class="n.device && 'clickable'" @click="n.device && router.visit(`/devices/${n.device.id}`)">
                                <td class="nm-mono" :title="n.interface">{{ portNumber(n.interface) }}</td>
                                <td>{{ n.identity || '—' }}</td>
                                <td class="nm-mono">{{ n.address || n.mac }}</td>
                                <td>{{ n.board || n.platform || '—' }}</td>
                                <td class="nm-mono" :title="n.remote_interface">{{ n.remote_interface ? portNumber(n.remote_interface) : '—' }}</td>
                                <td v-if="canOperate" class="text-right">
                                    <Button v-if="!n.device" size="sm" variant="ghost" :icon="Plus" title="Ajouter cet équipement à l'inventaire"
                                        @click.stop="addingNeighbor = n">Ajouter</Button>
                                </td>
                            </tr>
                        </tbody>
                    </table>
                    <EmptyState v-else title="Aucun voisin détecté" text="Les voisins proviennent de MNDP / LLDP / CDP." />
                </template>

                <table v-else-if="tab === 'aps'" class="nm-table">
                    <thead><tr><SortTh :sort="apSort" k="name">Borne</SortTh><SortTh :sort="apSort" k="status">État</SortTh>
                        <SortTh :sort="apSort" k="model">Modèle</SortTh><SortTh :sort="apSort" k="host">Adresse</SortTh>
                        <SortTh :sort="apSort" k="os_version">Version</SortTh><SortTh :sort="apSort" k="clients_count">Clients</SortTh></tr></thead>
                    <tbody>
                        <tr v-for="ap in apSort.rows.value" :key="ap.id" class="clickable" @click="router.visit(`/devices/${ap.id}`)">
                            <td class="font-medium">{{ ap.name }}</td>
                            <td><StatusDot :status="ap.status" :adoption="ap.adoption_state" label /></td>
                            <td>{{ ap.model }}</td>
                            <td class="nm-mono">{{ ap.host || '—' }}</td>
                            <td>{{ ap.os_version }}</td>
                            <td>{{ ap.clients_count }}</td>
                        </tr>
                    </tbody>
                </table>

                <PoeSettings v-else-if="tab === 'poe'" :device="device" :interfaces="interfaces" />

                <table v-else-if="tab === 'logical'" class="nm-table">
                    <thead><tr><SortTh :sort="logicalSort" k="name">Interface</SortTh><SortTh :sort="logicalSort" k="type">Type</SortTh>
                        <SortTh :sort="logicalSort" k="oper_up">État</SortTh><SortTh :sort="logicalSort" k="mtu">MTU</SortTh>
                        <SortTh :sort="logicalSort" k="rx_bps" align="right">↓</SortTh><SortTh :sort="logicalSort" k="tx_bps" align="right">↑</SortTh></tr></thead>
                    <tbody>
                        <tr v-for="i in logicalSort.rows.value" :key="i.id">
                            <td class="nm-mono">{{ i.name }} <span v-if="device.facts.wan_interface === i.name"><Badge tone="blue">WAN</Badge></span></td>
                            <td>{{ i.type }}</td>
                            <td><Badge :tone="i.oper_up ? 'green' : 'gray'">{{ i.oper_up ? 'Actif' : 'Inactif' }}</Badge></td>
                            <td>{{ i.mtu || '—' }}</td>
                            <td class="text-right tabular-nums">{{ bps(i.rx_bps) }}</td>
                            <td class="text-right tabular-nums">{{ bps(i.tx_bps) }}</td>
                        </tr>
                    </tbody>
                </table>

                <div v-else-if="tab === 'info'" class="divide-y divide-line">
                <div class="p-4 text-sm"><SnmpSetup :device="device" /></div>
                <div class="space-y-2 p-4 text-sm">
                    <div class="flex items-center gap-2 font-medium"><FileText class="size-4 text-muted" /> Exports de configuration</div>
                    <p v-if="!exports.length" class="text-xs text-muted">Aucun export. « Exporter la config » enregistre la configuration courante ici et la télécharge.</p>
                    <ul v-else class="divide-y divide-line rounded-lg border border-line">
                        <li v-for="e in exports" :key="e.id" class="flex flex-wrap items-center gap-x-4 gap-y-1 px-3 py-2">
                            <span class="tabular-nums">{{ dateTime(e.created_at) }}</span>
                            <span class="text-xs text-muted">{{ e.format === 'json' ? 'instantané JSON (SNMP)' : `.${e.extension}` }} · {{ formatSize(e.size) }}</span>
                            <span v-if="e.user" class="text-xs text-muted">par {{ e.user }}</span>
                            <span v-if="e.checked_at && e.checked_at !== e.created_at" class="text-xs text-muted">identique au dernier contrôle {{ ago(e.checked_at) }}</span>
                            <a v-if="canOperate" :href="`/exports/${e.id}/download`" class="ml-auto inline-flex items-center gap-1 text-primary hover:underline">
                                <Download class="size-3.5" /> Télécharger
                            </a>
                        </li>
                    </ul>
                </div>
                <dl class="grid gap-x-8 gap-y-3 p-4 text-sm sm:grid-cols-2 lg:grid-cols-3">
                    <div><dt class="nm-label">Numéro de série</dt><dd>{{ device.serial || '—' }}</dd></div>
                    <div><dt class="nm-label">MAC</dt><dd class="nm-mono">{{ device.mac || '—' }}</dd></div>
                    <div><dt class="nm-label">Plug-in</dt><dd>{{ device.plugin || '—' }}</dd></div>
                    <div><dt class="nm-label">Firmware</dt><dd>{{ device.facts.firmware || '—' }}</dd></div>
                    <div><dt class="nm-label">Architecture</dt><dd>{{ device.facts.architecture || '—' }}</dd></div>
                    <div><dt class="nm-label">Interface WAN</dt><dd>{{ device.facts.wan_interface || '—' }}</dd></div>
                    <div class="sm:col-span-2 lg:col-span-3"><dt class="nm-label">Adresses IP</dt>
                        <dd class="nm-mono">{{ (device.facts.addresses || []).join(' · ') || '—' }}</dd></div>
                    <div v-if="device.controller"><dt class="nm-label">Contrôleur</dt><dd>
                        <Link :href="`/devices/${device.controller.id}`" class="text-primary hover:underline">{{ device.controller.name }}</Link></dd></div>
                </dl>
                </div>

                <table v-else-if="tab === 'jobs'" class="nm-table">
                    <thead><tr><SortTh :sort="jobSort" k="created_at">Date</SortTh><SortTh :sort="jobSort" k="type">Tâche</SortTh>
                        <SortTh :sort="jobSort" k="status">État</SortTh><SortTh :sort="jobSort" k="user">Par</SortTh><SortTh :sort="jobSort" k="error">Détail</SortTh></tr></thead>
                    <tbody>
                        <tr v-for="j in jobSort.rows.value" :key="j.id">
                            <td>{{ ago(j.created_at) }}</td>
                            <td>{{ JOB_LABELS[j.type] || j.type }}<span v-if="j.dry_run" class="text-muted"> (aperçu)</span></td>
                            <td><JobStatus :status="j.status" /></td>
                            <td>{{ j.user || 'Système' }}</td>
                            <td class="max-w-96 truncate text-bad">{{ j.error }}</td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </Card>
    </div>

    <Drawer :open="!!selectedPort" :title="selectedPort ? `Port ${portNum(selectedPort)}` : ''" :subtitle="device.name" @close="selected = null">
        <div v-if="selectedPort" class="p-5">
            <PortEditor :device="device" :port="selectedPort" :vlans="vlans" :busy="busyPorts[selectedPort.name] || null" />
        </div>
    </Drawer>
    <Drawer :open="bulkOpen && checkedPorts.length > 0" :title="`Configurer ${checkedPorts.length} port(s)`" :subtitle="device.name" @close="bulkOpen = false">
        <div v-if="bulkOpen" class="p-5">
            <BulkPortEditor :device="device" :ports="checkedPorts" :vlans="vlans" @applied="bulkApplied" />
        </div>
    </Drawer>
    <NeighborAddForm :device-id="device.id" :neighbor="addingNeighbor" :plugins="plugins" @close="addingNeighbor = null"
        @added="router.reload({ only: ['neighbors'] })" />
    <DeviceForm :open="editing" :device="device" :credentials="credentials" :plugins="plugins" @close="editing = false" />
    <ClientDrawer :client-key="clientDrawer" @close="clientDrawer = null" />
</template>
