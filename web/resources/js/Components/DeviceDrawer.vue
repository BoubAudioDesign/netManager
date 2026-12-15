<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { Link, router, usePage } from '@inertiajs/vue3';
import { ArrowLeft, ExternalLink, Loader2, LocateOff, Plug, Plus, RefreshCw, ScrollText } from 'lucide-vue-next';
import { hasLiveLog, openDeviceLog } from '../lib/deviceLog';
import Drawer from './ui/Drawer.vue';
import Button from './ui/Button.vue';
import StatusDot from './ui/StatusDot.vue';
import OfflineAck from './OfflineAck.vue';
import DeviceIcon from './DeviceIcon.vue';
import SwitchPanel from './SwitchPanel.vue';
import PortEditor from './PortEditor.vue';
import ClientDetail from './ClientDetail.vue';
import NeighborAddForm from './NeighborAddForm.vue';
import { ago, clientPort, portNum, portNumber, ROLE_LABELS, uptime } from '../lib/format';
import { http } from '../lib/api';
import { runJob } from '../lib/useJobFlow';
import { toastError, toastSuccess } from '../lib/toasts';

const props = defineProps({ deviceId: { type: Number, default: null } });
const emit = defineEmits(['close', 'position-reset']);

const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const data = ref(null);
const loading = ref(false);
const selectedPort = ref(null);
const selectedClient = ref(null); // client ouvert dans le panneau (fiche détail)
const busy = ref(false);
const addingNeighbor = ref(null); // voisin en cours d'ajout à l'inventaire

async function load(silent = false) {
    if (!props.deviceId) return;
    const id = props.deviceId;
    if (!silent) loading.value = true;
    try {
        const fresh = (await http.get(`/devices/${id}/panel`)).data;
        if (id !== props.deviceId) return; // autre équipement sélectionné entre-temps
        data.value = fresh;
        if (selectedPort.value) selectedPort.value = data.value.interfaces.find((i) => i.id === selectedPort.value.id) || null;
    } finally {
        loading.value = false;
    }
}
watch(() => props.deviceId, (id) => { selectedPort.value = null; selectedClient.value = null; data.value = null; if (id) load(); }, { immediate: true });

// rafraîchissement automatique tant que le panneau est ouvert (plus rapide pendant une modification)
const busyPorts = computed(() => (Array.isArray(data.value?.busy_ports) ? {} : data.value?.busy_ports || {}));
const hasBusy = computed(() => Object.keys(busyPorts.value).length > 0);
let timer = null;
let polling = false;
function schedule() {
    clearTimeout(timer);
    timer = setTimeout(async () => {
        if (props.deviceId && data.value && !polling && document.visibilityState === 'visible') {
            polling = true;
            try { await load(true); } catch { /* réseau : nouvel essai au cycle suivant */ } finally { polling = false; }
        }
        schedule();
    }, hasBusy.value ? 2000 : 5000);
}
schedule();
onBeforeUnmount(() => clearTimeout(timer));

const d = computed(() => data.value?.device);
// clients découverts, triés par port (ordre naturel) puis par nom
const portCollator = new Intl.Collator('fr', { numeric: true, sensitivity: 'base' });
const clientName = (c) => c.alias || c.known?.name || c.hostname || c.ip || c.mac;
const clients = computed(() => [...(data.value?.clients || [])].sort((a, b) =>
    portCollator.compare((a.connection === 'wifi' ? a.ssid : a.interface_name) || '', (b.connection === 'wifi' ? b.ssid : b.interface_name) || '')
    || portCollator.compare(clientName(a), clientName(b))));
const poe = computed(() => (data.value?.interfaces || []).reduce((s, i) => s + (i.poe_power_w || 0), 0));

function sync() {
    busy.value = true;
    runJob(() => http.post(`/devices/${props.deviceId}/sync`), {
        success: 'Synchronisation terminée.', pending: () => { busy.value = false; load(); },
    });
}
// position figée à la main sur la carte (relative à l'équipement amont) : retour au placement automatique
async function resetPosition() {
    try {
        await http.delete(`/devices/${props.deviceId}/position`);
        data.value.device.map_parent_id = data.value.device.map_x = data.value.device.map_y = null;
        toastSuccess('Position automatique rétablie sur la carte.');
        emit('position-reset', props.deviceId);
    } catch {
        toastError('Position non réinitialisée.');
    }
}
function adopt() {
    busy.value = true;
    runJob(() => http.post(`/devices/${props.deviceId}/adopt`), {
        success: 'Adoption lancée.', pending: () => { busy.value = false; load(); },
    });
}
</script>

<template>
    <Drawer :open="!!deviceId" width="max-w-2xl" @close="emit('close')">
        <template #header>
            <div v-if="d" class="flex items-center gap-3">
                <button v-if="selectedPort || selectedClient" class="rounded-lg p-1 text-muted hover:bg-hover" aria-label="Retour" @click="selectedPort = null; selectedClient = null">
                    <ArrowLeft class="size-5" />
                </button>
                <DeviceIcon v-else :role="d.role" />
                <div class="min-w-0">
                    <h2 class="truncate text-base font-semibold">{{ selectedClient ? `${d.name} · ${clientName(selectedClient)}` : selectedPort ? `${d.name} · port ${portNum(selectedPort)}` : d.name }}</h2>
                    <p class="flex items-center gap-2 text-xs text-muted">
                        <StatusDot :status="d.status" :adoption="d.adoption_state" label />
                        <OfflineAck :device="d" />
                        <span>{{ d.model || ROLE_LABELS[d.role] }}</span>
                        <span v-if="d.host">· {{ d.host }}</span>
                    </p>
                </div>
            </div>
            <div v-else class="h-10" />
        </template>

        <div v-if="!data" class="p-6 text-sm text-muted">Chargement…</div>
        <div v-else-if="selectedClient" class="p-5">
            <ClientDetail :client-key="selectedClient.id" />
        </div>
        <div v-else-if="selectedPort" class="p-5">
            <PortEditor :device="d" :port="selectedPort" :vlans="data.vlans" :busy="busyPorts[selectedPort.name] || null" @applied="load(true)" />
        </div>
        <div v-else class="space-y-5 p-5">
            <div class="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                <div><div class="nm-label">Version</div>{{ d.os_version || '—' }}</div>
                <div><div class="nm-label">Uptime</div>{{ uptime(d.uptime_seconds) }}</div>
                <div><div class="nm-label">CPU</div>{{ d.cpu_load !== null ? d.cpu_load + ' %' : '—' }}</div>
                <div><div class="nm-label">Clients</div>{{ data.clients.length }}</div>
                <div><div class="nm-label">MAC</div><span class="nm-mono">{{ d.mac || '—' }}</span></div>
                <div><div class="nm-label">Série</div>{{ d.serial || '—' }}</div>
                <div><div class="nm-label">PoE total</div>{{ poe.toFixed(1) }} W</div>
                <div><div class="nm-label">Synchro</div>{{ ago(d.last_sync_at) }}</div>
            </div>
            <p v-if="d.last_error" class="rounded-lg bg-bad/10 p-3 text-xs text-bad">{{ d.last_error }}</p>

            <div v-if="data.interfaces.some((i) => i.physical)">
                <div class="nm-label mb-2">Ports — cliquer pour configurer</div>
                <SwitchPanel :interfaces="data.interfaces" :busy="busyPorts" @select="(p) => (selectedPort = p)" />
                <p v-if="hasBusy" class="mt-2 flex items-center gap-2 text-xs text-warn">
                    <Loader2 class="size-3.5 animate-spin" /> Modification en cours — mise à jour automatique à la fin de la tâche.
                </p>
            </div>

            <div v-if="data.aps.length">
                <div class="nm-label mb-2">Bornes gérées (CAPsMAN)</div>
                <ul class="divide-y divide-line rounded-lg border border-line">
                    <li v-for="ap in data.aps" :key="ap.id" class="flex items-center gap-3 px-3 py-2 text-sm">
                        <StatusDot :status="ap.status" :adoption="ap.adoption_state" />
                        <span class="flex-1">{{ ap.name }}</span>
                        <span class="text-xs text-muted">{{ ap.clients_count }} client(s)</span>
                    </li>
                </ul>
            </div>

            <div v-if="clients.length">
                <div class="nm-label mb-2">Clients découverts ({{ clients.length }})</div>
                <ul class="divide-y divide-line rounded-lg border border-line text-sm">
                    <li v-for="c in clients" :key="c.id" class="flex cursor-pointer items-center gap-3 px-3 py-2 hover:bg-hover" title="Fiche détail" @click="selectedClient = c"
                        :style="c.known ? { boxShadow: `inset 3px 0 0 ${c.known.color || 'var(--color-primary)'}` } : null">
                        <span class="nm-mono w-20 shrink-0 truncate" :title="c.connection === 'wifi' ? c.ssid : c.interface_name">
                            {{ c.connection === 'wifi' ? (c.ssid || 'wifi') : clientPort(c) || '—' }}
                        </span>
                        <span class="min-w-0 flex-1 truncate" :class="c.known && 'font-medium'" :title="c.mac">{{ clientName(c) }}</span>
                        <span v-if="c.known?.group" class="inline-flex max-w-32 shrink-0 items-center gap-1.5 truncate text-xs">
                            <span class="size-2 shrink-0 rounded-full" :style="{ background: c.known.color }" />{{ c.known.group }}
                        </span>
                        <span class="nm-mono w-28 shrink-0 truncate text-right text-xs text-muted">{{ c.ip || c.mac }}</span>
                    </li>
                </ul>
                <p v-if="clients.some((c) => c.via_uplink)" class="mt-1 text-xs text-muted">
                    Certains clients sont vus derrière un port montant (équipement non géré entre les deux).
                </p>
            </div>

            <div v-if="data.neighbors.length">
                <div class="nm-label mb-2">Voisins</div>
                <ul class="divide-y divide-line rounded-lg border border-line text-sm">
                    <li v-for="(n, i) in data.neighbors" :key="i" class="flex items-center gap-3 px-3 py-2">
                        <Plug class="size-4 shrink-0 text-muted" />
                        <span class="nm-mono w-20 shrink-0 truncate" :title="n.interface">{{ portNumber(n.interface) }}</span>
                        <span class="min-w-0 flex-1 truncate" :title="n.identity || n.address || n.mac">{{ n.identity || n.address || n.mac }}</span>
                        <span class="max-w-28 shrink-0 truncate text-xs text-muted" :title="n.board">{{ n.board }}</span>
                        <button v-if="canOperate && !n.device" type="button" class="shrink-0 rounded p-1 text-muted hover:bg-hover hover:text-primary"
                            title="Ajouter cet équipement à l'inventaire" @click="addingNeighbor = n"><Plus class="size-4" /></button>
                    </li>
                </ul>
            </div>
        </div>

        <template v-if="d && !selectedPort" #footer>
            <Button v-if="canOperate && d.adoption_state === 'pending'" variant="primary" :loading="busy" @click="adopt">Adopter</Button>
            <Button v-if="canOperate && d.map_parent_id" :icon="LocateOff" title="Position figée à la main sur la carte, par rapport à l'équipement amont : revenir au placement automatique" @click="resetPosition">Position auto</Button>
            <Button v-if="canOperate && hasLiveLog(d)" :icon="ScrollText" title="Journal en temps réel (nouvelle fenêtre)" @click="openDeviceLog(d)">Journal</Button>
            <Button v-if="canOperate && d.adoption_state === 'managed' && d.plugin" :icon="RefreshCw" :loading="busy" @click="sync">Synchroniser</Button>
            <Link :href="`/devices/${d.id}`"><Button :icon="ExternalLink">Ouvrir</Button></Link>
        </template>
    </Drawer>
    <NeighborAddForm v-if="d" :device-id="d.id" :neighbor="addingNeighbor" @close="addingNeighbor = null" @added="load(true)" />
</template>
