<script setup>
import { computed, ref, watch } from 'vue';
import { Head, Link, router, usePage } from '@inertiajs/vue3';
import { ChevronRight, Filter, Trash2 } from 'lucide-vue-next';
import Button from '../../Components/ui/Button.vue';
import Card from '../../Components/ui/Card.vue';
import Modal from '../../Components/ui/Modal.vue';
import Tabs from '../../Components/ui/Tabs.vue';
import JobStatus from '../../Components/JobStatus.vue';
import ChangeList from '../../Components/ChangeList.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import { useSort } from '../../lib/useSort';
import { dateTime } from '../../lib/format';
import { JOB_LABELS } from '../../lib/api';

const props = defineProps({
    jobs: Object, audit: Array, tab: String, status: String, device: Number, devices: { type: Array, default: () => [] },
    skipSuccess: { type: Array, default: () => [] }, autoCounts: { type: [Object, Array], default: () => ({}) },
});
const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const isAdmin = computed(() => page.props.auth?.user?.role === 'admin');
const tab = ref(props.tab || 'jobs');

// ---- filtre d'enregistrement : réussites automatiques non gardées pour les types choisis
const filterOpen = ref(false);
const filterForm = ref({ skip: [], purge: false });
const counts = computed(() => (Array.isArray(props.autoCounts) ? {} : props.autoCounts));
// types proposés : connus, ou vus dans les réussites automatiques ; les plus fréquents d'abord
const filterTypes = computed(() => [...new Set([...Object.keys(JOB_LABELS), ...Object.keys(counts.value), ...props.skipSuccess])]
    .sort((a, b) => (counts.value[b] || 0) - (counts.value[a] || 0) || (JOB_LABELS[a] || a).localeCompare(JOB_LABELS[b] || b)));
function openFilter() {
    filterForm.value = { skip: [...props.skipSuccess], purge: false };
    filterOpen.value = true;
}
function toggleSkip(t) {
    const s = filterForm.value.skip;
    filterForm.value.skip = s.includes(t) ? s.filter((x) => x !== t) : [...s, t];
}
function saveFilter() {
    router.put('/journal/filters', filterForm.value, { preserveScroll: true, onSuccess: () => (filterOpen.value = false) });
}
const open = ref(null);
const status = ref(props.status || '');
const device = ref(props.device || '');
watch([status, device], ([s, d]) => {
    selected.value = [];
    router.get('/journal', { tab: 'jobs', status: s || undefined, device: d || undefined }, { preserveState: true, replace: true });
});

// ---- effacement : sélection, ou par état (pour l'équipement filtré le cas échéant)
const selected = ref([]);
const deletable = computed(() => props.jobs.data.filter((j) => ['done', 'failed'].includes(j.status)));
const allSelected = computed(() => deletable.value.length > 0 && deletable.value.every((j) => selected.value.includes(j.id)));
function toggleAll() {
    selected.value = allSelected.value ? [] : deletable.value.map((j) => j.id);
}
function toggle(id) {
    selected.value = selected.value.includes(id) ? selected.value.filter((x) => x !== id) : [...selected.value, id];
}
const deviceName = computed(() => props.devices.find((d) => d.id === Number(device.value))?.name);
function clear(what) {
    const scope = deviceName.value ? ` de ${deviceName.value}` : '';
    const label = { selection: `les ${selected.value.length} entrée(s) sélectionnée(s)`, failed: `tous les échecs${scope}`, done: `toutes les tâches terminées${scope}`, all: `tout l'historique${scope} (hors tâches en cours)` }[what];
    if (!confirm(`Effacer ${label} ?`)) return;
    const data = what === 'selection' ? { ids: selected.value } : { status: what, device: device.value || null };
    router.delete('/journal/jobs', { data, preserveScroll: true, onSuccess: () => (selected.value = []) });
}
const clearChoice = ref('');
watch(clearChoice, (v) => { if (v) { clear(v); clearChoice.value = ''; } });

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
            <template v-if="tab === 'jobs' && canOperate">
                <Button v-if="selected.length" size="sm" :icon="Trash2" @click="clear('selection')">Effacer la sélection ({{ selected.length }})</Button>
                <select v-model="clearChoice" class="nm-input w-auto" title="Effacer des entrées du journal">
                    <option value="">Effacer…</option>
                    <option value="failed">Les échecs{{ deviceName ? ` (${deviceName})` : '' }}</option>
                    <option value="done">Les tâches terminées{{ deviceName ? ` (${deviceName})` : '' }}</option>
                    <option value="all">Tout l'historique{{ deviceName ? ` (${deviceName})` : '' }}</option>
                </select>
            </template>
            <select v-if="tab === 'jobs'" v-model="device" class="nm-input w-auto">
                <option value="">Tous les équipements</option>
                <option v-for="d in devices" :key="d.id" :value="d.id">{{ d.name }}</option>
            </select>
            <select v-if="tab === 'jobs'" v-model="status" class="nm-input w-auto">
                <option value="">Tous les états</option><option value="failed">Échecs</option><option value="done">Terminées</option>
                <option value="running">En cours</option><option value="queued">En file</option>
            </select>
            <Button v-if="tab === 'jobs' && isAdmin" size="sm" :icon="Filter" :variant="skipSuccess.length ? 'primary' : undefined"
                :title="skipSuccess.length ? `Réussites automatiques non enregistrées : ${skipSuccess.map((t) => JOB_LABELS[t] || t).join(', ')}` : 'Filtre d\'enregistrement : tout est enregistré'"
                @click="openFilter">Filtre{{ skipSuccess.length ? ` (${skipSuccess.length})` : '' }}</Button>
        </div>

        <template v-if="tab === 'jobs'">
            <div class="overflow-x-auto">
                <table v-if="jobs.data.length" class="nm-table">
                    <thead><tr><th class="w-6"><input v-if="canOperate" type="checkbox" class="accent-[var(--nm-primary)]" :checked="allSelected" title="Tout sélectionner" @change="toggleAll" /></th><th /><SortTh :sort="jobSort" k="created_at">Date</SortTh><SortTh :sort="jobSort" k="type">Tâche</SortTh>
                        <SortTh :sort="jobSort" k="device">Équipement</SortTh><SortTh :sort="jobSort" k="user">Par</SortTh>
                        <SortTh :sort="jobSort" k="status">État</SortTh><SortTh :sort="jobSort" k="duration">Durée</SortTh><SortTh :sort="jobSort" k="error">Détail</SortTh></tr></thead>
                    <tbody>
                        <template v-for="j in jobSort.rows.value" :key="j.id">
                            <tr class="clickable" @click="open = open === j.id ? null : j.id">
                                <td class="w-6" @click.stop>
                                    <input v-if="canOperate && ['done', 'failed'].includes(j.status)" type="checkbox" class="accent-[var(--nm-primary)]"
                                        :checked="selected.includes(j.id)" @change="toggle(j.id)" />
                                </td>
                                <td class="w-6"><ChevronRight :class="['size-4 text-muted transition', open === j.id && 'rotate-90']" /></td>
                                <td>{{ dateTime(j.created_at) }}</td>
                                <td>{{ JOB_LABELS[j.type] || j.type }}<span v-if="j.payload?.dry_run" class="text-muted"> (aperçu)</span></td>
                                <td>{{ j.device?.name || '—' }}</td>
                                <td>{{ j.user?.name || 'Système' }}</td>
                                <td><JobStatus :status="j.status" /></td>
                                <td>{{ duration(j) }}</td>
                                <td v-if="j.error" class="max-w-80 truncate text-bad" :title="j.error">{{ j.error }}</td>
                                <td v-else :class="['max-w-80 truncate', j.type === 'presence' ? 'text-ok' : 'text-muted']">{{ j.result?.message }}</td>
                            </tr>
                            <tr v-if="open === j.id">
                                <td colspan="9" class="bg-surface-2 !whitespace-normal">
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

    <Modal :open="filterOpen" title="Filtre d'enregistrement" @close="filterOpen = false">
        <div class="space-y-4 text-sm">
            <p class="text-muted">
                Les réussites des tâches <strong>automatiques</strong> cochées ne sont plus enregistrées dans le journal.
                Les échecs, et les tâches lancées par un utilisateur, le sont toujours.
            </p>
            <ul class="divide-y divide-line rounded-lg border border-line">
                <li v-for="t in filterTypes" :key="t">
                    <label class="flex cursor-pointer items-center gap-3 px-3 py-2 hover:bg-hover">
                        <input type="checkbox" class="accent-[var(--nm-primary)]" :checked="filterForm.skip.includes(t)" @change="toggleSkip(t)" />
                        <span class="flex-1">{{ JOB_LABELS[t] || t }}</span>
                        <span class="text-xs tabular-nums text-muted" title="Réussites automatiques des dernières 24 heures">{{ counts[t] || 0 }} / 24 h</span>
                    </label>
                </li>
            </ul>
            <label v-if="filterForm.skip.length" class="flex items-center gap-2 text-xs">
                <input v-model="filterForm.purge" type="checkbox" class="accent-[var(--nm-primary)]" />
                Retirer aussi les réussites automatiques déjà enregistrées de ces types
            </label>
        </div>
        <template #footer>
            <Button @click="filterOpen = false">Annuler</Button>
            <Button variant="primary" @click="saveFilter">Enregistrer</Button>
        </template>
    </Modal>
</template>
