<script setup>
import { computed, ref } from 'vue';
import { Head, Link, router, usePage } from '@inertiajs/vue3';
import { ArrowUp, ChevronLeft, Pencil, PlugZap, RefreshCw, Trash2, Zap } from 'lucide-vue-next';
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
import { ago, bps, ROLE_LABELS, speed, uptime } from '../../lib/format';
import { http, JOB_LABELS } from '../../lib/api';
import { runJob } from '../../lib/useJobFlow';

const props = defineProps({
    device: Object, interfaces: Array, neighbors: Array, clients: Array, aps: Array, vlans: Array,
    jobs: Array, credentials: Array, plugins: Array,
});

const page = usePage();
const role = computed(() => page.props.auth?.user?.role);
const canOperate = computed(() => ['operator', 'admin'].includes(role.value));
const tab = ref('ports');
const selected = ref(null);
const editing = ref(false);
const busy = ref(false);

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
    { key: 'logical', label: 'Interfaces logiques', count: logical.value.length },
    { key: 'info', label: 'Informations' },
    { key: 'jobs', label: 'Historique' },
]);

function sync() {
    busy.value = true;
    runJob(() => http.post(`/devices/${props.device.id}/sync`), { success: 'Synchronisation terminée.', pending: () => (busy.value = false) });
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
                        <Badge v-if="device.is_controller" tone="blue">Contrôleur CAPsMAN</Badge>
                    </h2>
                    <div class="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
                        <StatusDot :status="device.status" :adoption="device.adoption_state" label />
                        <span>{{ device.vendor }} {{ device.model || ROLE_LABELS[device.role] }}</span>
                        <span class="nm-mono">{{ device.host }}</span>
                        <span v-if="device.os_version">{{ device.plugin === 'mikrotik' ? 'RouterOS ' : 'Version ' }}{{ device.os_version }}</span>
                        <span>Uptime {{ uptime(device.uptime_seconds) }}</span>
                        <span>Synchro {{ ago(device.last_sync_at) }}</span>
                    </div>
                    <p v-if="device.last_error" class="mt-2 rounded-lg bg-bad/10 px-3 py-2 text-xs text-bad">{{ device.last_error }}</p>
                </div>
                <div class="flex flex-wrap gap-2">
                    <Button v-if="canOperate && device.plugin" :icon="PlugZap" :loading="busy" @click="test">Tester</Button>
                    <Button v-if="canOperate && device.plugin" variant="primary" :icon="RefreshCw" :loading="busy" @click="sync">Synchroniser</Button>
                    <Button v-if="role === 'admin'" :icon="Pencil" @click="editing = true">Modifier</Button>
                    <Button v-if="role === 'admin'" variant="ghost" :icon="Trash2" title="Supprimer" @click="remove" />
                </div>
            </div>
            <div v-if="physical.length" class="mt-5">
                <SwitchPanel :interfaces="interfaces" :selected="selectedPort?.name" @select="(p) => (selected = p.id)" />
            </div>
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
            <div class="overflow-x-auto">
                <table v-if="tab === 'ports'" class="nm-table">
                    <thead><tr><th>Port</th><th>État</th><th>Vitesse</th><th>VLAN</th><th>PoE</th><th>Raccordé à</th><th class="text-right">↓ Réception</th><th class="text-right">↑ Émission</th></tr></thead>
                    <tbody>
                        <tr v-for="p in physical" :key="p.id" class="clickable" @click="selected = p.id">
                            <td><span class="nm-mono">{{ p.name }}</span> <ArrowUp v-if="p.is_uplink" class="inline size-3.5 text-primary" /> <span v-if="p.comment" class="text-xs text-muted">{{ p.comment }}</span></td>
                            <td><Badge :tone="!p.admin_up ? 'gray' : p.oper_up ? 'green' : 'amber'">{{ !p.admin_up ? 'Désactivé' : p.oper_up ? 'Connecté' : 'Déconnecté' }}</Badge></td>
                            <td>{{ p.oper_up ? speed(p.speed_mbps) : '—' }}</td>
                            <td>
                                <span v-if="p.mode === 'trunk'">Trunk <span class="text-muted">({{ p.tagged_vlans.join(', ') }}<template v-if="p.pvid"> · natif {{ p.pvid }}</template>)</span></span>
                                <span v-else-if="p.mode === 'access'">{{ p.pvid }} <span class="text-muted">{{ vlanName(p.pvid) }}</span></span>
                                <span v-else class="text-muted">routé</span>
                            </td>
                            <td><span v-if="p.poe_supported" class="inline-flex items-center gap-1"><Zap :class="['size-3.5', p.poe_power_w ? 'text-warn' : 'text-muted']" />{{ p.poe_power_w ? p.poe_power_w + ' W' : p.poe_mode }}</span><span v-else class="text-muted">—</span></td>
                            <td class="max-w-56 truncate">
                                {{ p.neighbor_name || (clientsByPort[p.name] || []).map((c) => c.alias || c.hostname || c.ip || c.mac).slice(0, 2).join(', ') || '—' }}
                                <span v-if="(clientsByPort[p.name] || []).length > 2" class="text-muted">+{{ clientsByPort[p.name].length - 2 }}</span>
                            </td>
                            <td class="text-right tabular-nums">{{ bps(p.rx_bps) }}</td>
                            <td class="text-right tabular-nums">{{ bps(p.tx_bps) }}</td>
                        </tr>
                    </tbody>
                </table>

                <template v-else-if="tab === 'clients'">
                    <table v-if="clients.length" class="nm-table">
                        <thead><tr><th>Client</th><th>IP</th><th>MAC</th><th>Port / SSID</th><th>VLAN</th><th>Signal</th></tr></thead>
                        <tbody>
                            <tr v-for="c in clients" :key="c.id">
                                <td>{{ c.alias || c.hostname || '—' }}</td>
                                <td class="nm-mono">{{ c.ip || '—' }}</td>
                                <td class="nm-mono">{{ c.mac }}</td>
                                <td>{{ c.connection === 'wifi' ? c.ssid : c.interface_name }}</td>
                                <td>{{ c.vlan || '—' }}</td>
                                <td>{{ c.signal ? c.signal + ' dBm' : '—' }}</td>
                            </tr>
                        </tbody>
                    </table>
                    <EmptyState v-else title="Aucun client connecté" />
                </template>

                <template v-else-if="tab === 'neighbors'">
                    <table v-if="neighbors.length" class="nm-table">
                        <thead><tr><th>Port local</th><th>Voisin</th><th>Adresse</th><th>Modèle</th><th>Port distant</th></tr></thead>
                        <tbody>
                            <tr v-for="(n, i) in neighbors" :key="i" :class="n.device && 'clickable'" @click="n.device && router.visit(`/devices/${n.device.id}`)">
                                <td class="nm-mono">{{ n.interface }}</td>
                                <td>{{ n.identity || '—' }}</td>
                                <td class="nm-mono">{{ n.address || n.mac }}</td>
                                <td>{{ n.board || n.platform || '—' }}</td>
                                <td class="nm-mono">{{ n.remote_interface || '—' }}</td>
                            </tr>
                        </tbody>
                    </table>
                    <EmptyState v-else title="Aucun voisin détecté" text="Les voisins proviennent de MNDP / LLDP / CDP." />
                </template>

                <table v-else-if="tab === 'aps'" class="nm-table">
                    <thead><tr><th>Borne</th><th>État</th><th>Modèle</th><th>Adresse</th><th>Version</th><th>Clients</th></tr></thead>
                    <tbody>
                        <tr v-for="ap in aps" :key="ap.id" class="clickable" @click="router.visit(`/devices/${ap.id}`)">
                            <td class="font-medium">{{ ap.name }}</td>
                            <td><StatusDot :status="ap.status" :adoption="ap.adoption_state" label /></td>
                            <td>{{ ap.model }}</td>
                            <td class="nm-mono">{{ ap.host || '—' }}</td>
                            <td>{{ ap.os_version }}</td>
                            <td>{{ ap.clients_count }}</td>
                        </tr>
                    </tbody>
                </table>

                <table v-else-if="tab === 'logical'" class="nm-table">
                    <thead><tr><th>Interface</th><th>Type</th><th>État</th><th>MTU</th><th class="text-right">↓</th><th class="text-right">↑</th></tr></thead>
                    <tbody>
                        <tr v-for="i in logical" :key="i.id">
                            <td class="nm-mono">{{ i.name }} <span v-if="device.facts.wan_interface === i.name"><Badge tone="blue">WAN</Badge></span></td>
                            <td>{{ i.type }}</td>
                            <td><Badge :tone="i.oper_up ? 'green' : 'gray'">{{ i.oper_up ? 'Actif' : 'Inactif' }}</Badge></td>
                            <td>{{ i.mtu || '—' }}</td>
                            <td class="text-right tabular-nums">{{ bps(i.rx_bps) }}</td>
                            <td class="text-right tabular-nums">{{ bps(i.tx_bps) }}</td>
                        </tr>
                    </tbody>
                </table>

                <dl v-else-if="tab === 'info'" class="grid gap-x-8 gap-y-3 p-4 text-sm sm:grid-cols-2 lg:grid-cols-3">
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

                <table v-else-if="tab === 'jobs'" class="nm-table">
                    <thead><tr><th>Date</th><th>Tâche</th><th>État</th><th>Par</th><th>Détail</th></tr></thead>
                    <tbody>
                        <tr v-for="j in jobs" :key="j.id">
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

    <Drawer :open="!!selectedPort" :title="selectedPort ? `Port ${selectedPort.name}` : ''" :subtitle="device.name" @close="selected = null">
        <div v-if="selectedPort" class="p-5">
            <PortEditor :device="device" :port="selectedPort" :vlans="vlans" />
        </div>
    </Drawer>
    <DeviceForm :open="editing" :device="device" :credentials="credentials" :plugins="plugins" @close="editing = false" />
</template>
