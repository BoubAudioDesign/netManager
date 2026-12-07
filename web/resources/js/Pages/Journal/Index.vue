<script setup>
import { ref, watch } from 'vue';
import { Head, Link, router } from '@inertiajs/vue3';
import { ChevronRight } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Tabs from '../../Components/ui/Tabs.vue';
import JobStatus from '../../Components/JobStatus.vue';
import ChangeList from '../../Components/ChangeList.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import { useSort } from '../../lib/useSort';
import { dateTime } from '../../lib/format';
import { JOB_LABELS } from '../../lib/api';

const props = defineProps({ jobs: Object, audit: Array, tab: String, status: String });
const tab = ref(props.tab || 'jobs');
const open = ref(null);
const status = ref(props.status || '');
watch(status, (s) => router.get('/journal', { tab: 'jobs', status: s || undefined }, { preserveState: true, replace: true }));

const jobSort = useSort(() => props.jobs.data, 'journal-jobs', {
    device: 'device.name', user: (j) => j.user?.name || 'Système',
    duration: (j) => (j.started_at && j.finished_at ? new Date(j.finished_at) - new Date(j.started_at) : null),
});
const auditSort = useSort(() => props.audit, 'journal-audit', { user: (a) => a.user?.name || 'Système' });

function duration(j) {
    if (!j.started_at || !j.finished_at) return '—';
    const s = (new Date(j.finished_at) - new Date(j.started_at)) / 1000;
    return s < 60 ? `${s.toFixed(0)} s` : `${Math.round(s / 60)} min`;
}
</script>

<template>
    <Head title="Journal" />
    <Card flush>
        <div class="flex flex-wrap items-center gap-3 px-4 pt-2">
            <Tabs v-model="tab" :tabs="[{ key: 'jobs', label: 'Tâches' }, { key: 'audit', label: 'Audit des modifications' }]" class="flex-1" />
            <select v-if="tab === 'jobs'" v-model="status" class="nm-input w-auto">
                <option value="">Tous les états</option><option value="failed">Échecs</option><option value="done">Terminées</option>
                <option value="running">En cours</option><option value="queued">En file</option>
            </select>
        </div>

        <template v-if="tab === 'jobs'">
            <div class="overflow-x-auto">
                <table v-if="jobs.data.length" class="nm-table">
                    <thead><tr><th /><SortTh :sort="jobSort" k="created_at">Date</SortTh><SortTh :sort="jobSort" k="type">Tâche</SortTh>
                        <SortTh :sort="jobSort" k="device">Équipement</SortTh><SortTh :sort="jobSort" k="user">Par</SortTh>
                        <SortTh :sort="jobSort" k="status">État</SortTh><SortTh :sort="jobSort" k="duration">Durée</SortTh><SortTh :sort="jobSort" k="error">Détail</SortTh></tr></thead>
                    <tbody>
                        <template v-for="j in jobSort.rows.value" :key="j.id">
                            <tr class="clickable" @click="open = open === j.id ? null : j.id">
                                <td class="w-6"><ChevronRight :class="['size-4 text-muted transition', open === j.id && 'rotate-90']" /></td>
                                <td>{{ dateTime(j.created_at) }}</td>
                                <td>{{ JOB_LABELS[j.type] || j.type }}<span v-if="j.payload?.dry_run" class="text-muted"> (aperçu)</span></td>
                                <td>{{ j.device?.name || '—' }}</td>
                                <td>{{ j.user?.name || 'Système' }}</td>
                                <td><JobStatus :status="j.status" /></td>
                                <td>{{ duration(j) }}</td>
                                <td class="max-w-80 truncate text-bad">{{ j.error }}</td>
                            </tr>
                            <tr v-if="open === j.id">
                                <td colspan="8" class="bg-surface-2 !whitespace-normal">
                                    <div class="space-y-3 py-1">
                                        <p v-if="j.error" class="text-sm text-bad">{{ j.error }}</p>
                                        <ChangeList v-if="j.result?.changes?.length" :changes="j.result.changes" />
                                        <details>
                                            <summary class="cursor-pointer text-xs text-muted">Données brutes</summary>
                                            <pre class="nm-mono mt-2 max-h-80 overflow-auto rounded-lg bg-surface p-3">{{ JSON.stringify({ payload: j.payload, result: j.result }, null, 2) }}</pre>
                                        </details>
                                    </div>
                                </td>
                            </tr>
                        </template>
                    </tbody>
                </table>
                <EmptyState v-else title="Aucune tâche" />
            </div>
            <div v-if="jobs.last_page > 1" class="flex flex-wrap gap-1 p-3">
                <Link v-for="l in jobs.links" :key="l.label" :href="l.url || ''" preserve-scroll
                    :class="['rounded-md px-2.5 py-1 text-xs', l.active ? 'bg-primary text-white' : 'text-muted hover:bg-hover', !l.url && 'pointer-events-none opacity-40']"
                    v-html="l.label" />
            </div>
        </template>

        <div v-else class="overflow-x-auto">
            <table v-if="audit.length" class="nm-table">
                <thead><tr><SortTh :sort="auditSort" k="created_at">Date</SortTh><SortTh :sort="auditSort" k="user">Utilisateur</SortTh>
                    <SortTh :sort="auditSort" k="action">Action</SortTh><SortTh :sort="auditSort" k="target">Cible</SortTh><th>Détails</th></tr></thead>
                <tbody>
                    <tr v-for="a in auditSort.rows.value" :key="a.id">
                        <td>{{ dateTime(a.created_at) }}</td>
                        <td>{{ a.user?.name || 'Système' }}</td>
                        <td class="nm-mono">{{ a.action }}</td>
                        <td>{{ a.target || '—' }}</td>
                        <td class="nm-mono max-w-[32rem] truncate text-muted" :title="JSON.stringify(a.details)">{{ JSON.stringify(a.details) }}</td>
                    </tr>
                </tbody>
            </table>
            <EmptyState v-else title="Aucune modification enregistrée" />
        </div>
    </Card>
</template>
