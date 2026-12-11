<script setup>
import { ref } from 'vue';
import { Head, Link } from '@inertiajs/vue3';
import { AlertTriangle, Cable, Inbox, Laptop, Server, Wifi, Zap } from 'lucide-vue-next';
import Card from '../Components/ui/Card.vue';
import StatTile from '../Components/ui/StatTile.vue';
import StatusDot from '../Components/ui/StatusDot.vue';
import EmptyState from '../Components/ui/EmptyState.vue';
import JobStatus from '../Components/JobStatus.vue';
import TrafficChart from '../Components/TrafficChart.vue';
import DeviceDrawer from '../Components/DeviceDrawer.vue';
import { ago, bps, portNum } from '../lib/format';
import { JOB_LABELS } from '../lib/api';
import { useAutoRefresh } from '../lib/useAutoRefresh';
import SortTh from '../Components/ui/SortTh.vue';
import { useSort } from '../lib/useSort';

const props = defineProps({ stats: Object, wan: Object, busiest: Array, aps: Array, jobs: Array });
const busySort = useSort(() => props.busiest, 'dashboard-busiest');
useAutoRefresh(['stats', 'wan', 'busiest', 'aps', 'jobs']);
const drawer = ref(null);
</script>

<template>
    <Head title="Tableau de bord" />
    <div class="space-y-5">
        <div class="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
            <StatTile :icon="Server" label="Équipements en ligne" :value="`${stats.devices_online} / ${stats.devices_total}`"
                :tone="stats.devices_offline ? 'bad' : 'ok'" :hint="stats.devices_offline ? `${stats.devices_offline} hors ligne` : 'Tous joignables'" href="/devices" />
            <StatTile :icon="Wifi" label="Clients wifi" :value="stats.clients_wifi" href="/clients" />
            <StatTile :icon="Laptop" label="Clients filaires" :value="stats.clients_wired" href="/clients" />
            <StatTile :icon="Zap" label="Consommation PoE" :value="`${stats.poe_watts} W`" tone="warn" />
            <StatTile :icon="Inbox" label="En attente d'adoption" :value="stats.pending" :tone="stats.pending ? 'primary' : 'ok'" href="/devices" />
            <StatTile :icon="AlertTriangle" label="Échecs (24 h)" :value="stats.jobs_failed" :tone="stats.jobs_failed ? 'bad' : 'ok'" href="/journal?status=failed" />
        </div>

        <div class="grid gap-5 xl:grid-cols-3">
            <Card class="xl:col-span-2" title="Trafic Internet" :subtitle="wan ? `${wan.device} · ${wan.interface} — 24 dernières heures` : ''">
                <template v-if="wan" #actions>
                    <span class="text-xs text-muted">↓ <b class="text-fg">{{ bps(wan.rx_bps) }}</b> · ↑ <b class="text-fg">{{ bps(wan.tx_bps) }}</b></span>
                </template>
                <TrafficChart v-if="wan && wan.points.length > 1" :points="wan.points" />
                <EmptyState v-else :icon="Cable" title="Pas encore de données de trafic"
                    text="Définissez le routeur principal et laissez tourner la collecte quelques minutes." />
            </Card>

            <Card title="Bornes wifi" flush>
                <template #actions><Link href="/wifi" class="text-xs text-primary hover:underline">Gérer</Link></template>
                <ul v-if="aps.length" class="divide-y divide-line">
                    <li v-for="ap in aps" :key="ap.id" class="flex cursor-pointer items-center gap-3 px-4 py-2.5 hover:bg-hover" @click="drawer = ap.id">
                        <StatusDot :status="ap.status" :adoption="ap.adoption_state" />
                        <div class="min-w-0 flex-1">
                            <div class="truncate text-sm">{{ ap.name }}</div>
                            <div class="text-xs text-muted">{{ ap.model }}</div>
                        </div>
                        <span class="text-xs text-muted">{{ ap.clients_count }} client(s)</span>
                    </li>
                </ul>
                <EmptyState v-else :icon="Wifi" title="Aucune borne" text="Les bornes sont découvertes via CAPsMAN et les voisins du routeur." />
            </Card>
        </div>

        <div class="grid gap-5 xl:grid-cols-2">
            <Card title="Ports les plus chargés" flush>
                <table v-if="busiest.length" class="nm-table">
                    <thead><tr><SortTh :sort="busySort" k="name">Port</SortTh><SortTh :sort="busySort" k="device">Équipement</SortTh>
                        <SortTh :sort="busySort" k="rx_bps" align="right">Réception</SortTh><SortTh :sort="busySort" k="tx_bps" align="right">Émission</SortTh></tr></thead>
                    <tbody>
                        <tr v-for="p in busySort.rows.value" :key="p.id" class="clickable" @click="drawer = p.device_id">
                            <td class="nm-mono" :title="p.name">{{ portNum(p) }}</td>
                            <td>{{ p.device }}</td>
                            <td class="text-right tabular-nums">{{ bps(p.rx_bps) }}</td>
                            <td class="text-right tabular-nums">{{ bps(p.tx_bps) }}</td>
                        </tr>
                    </tbody>
                </table>
                <EmptyState v-else title="Aucune mesure" text="Les débits apparaissent après deux collectes." />
            </Card>

            <Card title="Activité récente" flush>
                <template #actions><Link href="/journal" class="text-xs text-primary hover:underline">Journal</Link></template>
                <ul v-if="jobs.length" class="divide-y divide-line">
                    <li v-for="j in jobs" :key="j.id" class="flex items-center gap-3 px-4 py-2.5 text-sm">
                        <JobStatus :status="j.status" />
                        <div class="min-w-0 flex-1">
                            <div class="truncate">
                                {{ JOB_LABELS[j.type] || j.type }}<span v-if="j.dry_run" class="text-muted"> (aperçu)</span>
                                <span v-if="j.device" class="text-muted"> · {{ j.device }}</span>
                            </div>
                            <div v-if="j.error" class="truncate text-xs text-bad">{{ j.error }}</div>
                        </div>
                        <span class="text-xs text-muted whitespace-nowrap">{{ ago(j.created_at) }}</span>
                    </li>
                </ul>
                <EmptyState v-else title="Aucune activité" />
            </Card>
        </div>
    </div>
    <DeviceDrawer :device-id="drawer" @close="drawer = null" />
</template>
