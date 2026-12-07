<script setup>
import { computed, ref, watch } from 'vue';
import { Link, router, usePage } from '@inertiajs/vue3';
import { ArrowLeft, ExternalLink, Plug, RefreshCw } from 'lucide-vue-next';
import Drawer from './ui/Drawer.vue';
import Button from './ui/Button.vue';
import StatusDot from './ui/StatusDot.vue';
import DeviceIcon from './DeviceIcon.vue';
import SwitchPanel from './SwitchPanel.vue';
import PortEditor from './PortEditor.vue';
import { ago, ifaceShort, ROLE_LABELS, uptime } from '../lib/format';
import { http } from '../lib/api';
import { runJob } from '../lib/useJobFlow';

const props = defineProps({ deviceId: { type: Number, default: null } });
const emit = defineEmits(['close']);

const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const data = ref(null);
const loading = ref(false);
const selectedPort = ref(null);
const busy = ref(false);

async function load() {
    if (!props.deviceId) return;
    loading.value = true;
    try {
        data.value = (await http.get(`/devices/${props.deviceId}/panel`)).data;
        if (selectedPort.value) selectedPort.value = data.value.interfaces.find((i) => i.id === selectedPort.value.id) || null;
    } finally {
        loading.value = false;
    }
}
watch(() => props.deviceId, (id) => { selectedPort.value = null; data.value = null; if (id) load(); }, { immediate: true });

const d = computed(() => data.value?.device);
const poe = computed(() => (data.value?.interfaces || []).reduce((s, i) => s + (i.poe_power_w || 0), 0));

function sync() {
    busy.value = true;
    runJob(() => http.post(`/devices/${props.deviceId}/sync`), {
        success: 'Synchronisation terminée.', pending: () => { busy.value = false; load(); },
    });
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
                <button v-if="selectedPort" class="rounded-lg p-1 text-muted hover:bg-hover" aria-label="Retour" @click="selectedPort = null">
                    <ArrowLeft class="size-5" />
                </button>
                <DeviceIcon v-else :role="d.role" />
                <div class="min-w-0">
                    <h2 class="truncate text-base font-semibold">{{ selectedPort ? `${d.name} · ${selectedPort.name}` : d.name }}</h2>
                    <p class="flex items-center gap-2 text-xs text-muted">
                        <StatusDot :status="d.status" :adoption="d.adoption_state" label />
                        <span>{{ d.model || ROLE_LABELS[d.role] }}</span>
                        <span v-if="d.host">· {{ d.host }}</span>
                    </p>
                </div>
            </div>
            <div v-else class="h-10" />
        </template>

        <div v-if="!data" class="p-6 text-sm text-muted">Chargement…</div>
        <div v-else-if="selectedPort" class="p-5">
            <PortEditor :device="d" :port="selectedPort" :vlans="data.vlans" @applied="load" />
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
                <SwitchPanel :interfaces="data.interfaces" @select="(p) => (selectedPort = p)" />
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

            <div v-if="data.neighbors.length">
                <div class="nm-label mb-2">Voisins</div>
                <ul class="divide-y divide-line rounded-lg border border-line text-sm">
                    <li v-for="(n, i) in data.neighbors" :key="i" class="flex items-center gap-3 px-3 py-2">
                        <Plug class="size-4 shrink-0 text-muted" />
                        <span class="nm-mono w-20 shrink-0 truncate" :title="n.interface">{{ ifaceShort(n.interface) }}</span>
                        <span class="min-w-0 flex-1 truncate" :title="n.identity || n.address || n.mac">{{ n.identity || n.address || n.mac }}</span>
                        <span class="max-w-28 shrink-0 truncate text-xs text-muted" :title="n.board">{{ n.board }}</span>
                    </li>
                </ul>
            </div>
        </div>

        <template v-if="d && !selectedPort" #footer>
            <Button v-if="canOperate && d.adoption_state === 'pending'" variant="primary" :loading="busy" @click="adopt">Adopter</Button>
            <Button v-if="canOperate && d.adoption_state === 'managed' && d.plugin" :icon="RefreshCw" :loading="busy" @click="sync">Synchroniser</Button>
            <Link :href="`/devices/${d.id}`"><Button :icon="ExternalLink">Ouvrir</Button></Link>
        </template>
    </Drawer>
</template>
