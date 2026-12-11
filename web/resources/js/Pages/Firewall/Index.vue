<script setup>
import { computed, ref, watch } from 'vue';
import { Head, router, useForm, usePage } from '@inertiajs/vue3';
import {
    AlertTriangle, ArrowDown, ArrowRight, ArrowUp, Ban, BrickWall, CheckCircle2, Download, Eye, GripVertical, Layers, Lock, Pencil, Plus, RefreshCw, Trash2, Unlock,
} from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Button from '../../Components/ui/Button.vue';
import Badge from '../../Components/ui/Badge.vue';
import Modal from '../../Components/ui/Modal.vue';
import Field from '../../Components/ui/Field.vue';
import Toggle from '../../Components/ui/Toggle.vue';
import Tabs from '../../Components/ui/Tabs.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import ChangeList from '../../Components/ChangeList.vue';
import ClientDrawer from '../../Components/ClientDrawer.vue';

const clientMac = ref(null); // fiche détail du client bloqué
import { ago, dateTime } from '../../lib/format';
import { http } from '../../lib/api';
import { runJob, useJobFlow } from '../../lib/useJobFlow';
import { toastError } from '../../lib/toasts';
import { useAutoRefresh } from '../../lib/useAutoRefresh';

const props = defineProps({
    routers: Array, device: Object, rules: { type: Array, default: () => [] }, interfaces: { type: Array, default: () => [] },
    addressGroups: Array, portGroups: Array, snapshot: Object, backups: { type: Array, default: () => [] },
    zones: { type: Array, default: () => [] }, zonePolicies: { type: Array, default: () => [] },
});
const page = usePage();
const role = computed(() => page.props.auth?.user?.role);
const canOperate = computed(() => ['operator', 'admin'].includes(role.value));
const isAdmin = computed(() => role.value === 'admin');
// onglet et règles mises en évidence depuis l'URL (?tab=rules&highlight=52,53 : lien depuis la page Clients)
const query = new URLSearchParams(window.location.search);
const tab = ref(['zones', 'rules', 'router', 'groups', 'backups'].includes(query.get('tab')) ? query.get('tab') : 'zones');
const highlight = ref(new Set((query.get('highlight') || '').split(',').map(Number).filter(Boolean)));
// règles de blocage de clients (page Clients) : hors zones, signalées aussi dans l'onglet Zones
const blockRules = computed(() => props.rules.filter((r) => r.client_mac));

// ---- réorganisation par glisser-déposer (les règles verrouillées restent à leur rang)
const ordered = ref([...props.rules]);
watch(() => props.rules, (rules) => (ordered.value = [...rules]));
const drag = ref({ from: null, to: null });
function onDragStart(e, i) {
    drag.value = { from: i, to: null };
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', String(ordered.value[i].id)); // requis par Firefox
}
function onDragOver(e, i) {
    if (drag.value.from === null) return;
    e.preventDefault();
    const rect = e.currentTarget.getBoundingClientRect();
    drag.value.to = e.clientY > rect.top + rect.height / 2 ? i + 1 : i; // avant ou après la ligne survolée
}
function onDrop() {
    const { from, to } = drag.value;
    drag.value = { from: null, to: null };
    if (from === null || to === null || to === from || to === from + 1) return;
    const next = [...ordered.value];
    const [moved] = next.splice(from, 1);
    next.splice(to > from ? to - 1 : to, 0, moved);
    if (ordered.value.some((r, i) => r.locked && next[i].id !== r.id)) {
        toastError('Une règle verrouillée ne peut pas être déplacée ni enjambée.');
        return;
    }
    ordered.value = next;
    router.post(`/firewall/${props.device.id}/reorder`, { ids: next.map((r) => r.id) }, {
        preserveScroll: true,
        onError: () => (ordered.value = [...props.rules]),
    });
}
function onDragEnd() {
    drag.value = { from: null, to: null };
}
const dropLine = (i) => (drag.value.from !== null && drag.value.to === i ? 'shadow-[inset_0_2px_0_var(--nm-primary)]' : '')
    + (drag.value.from !== null && i === ordered.value.length - 1 && drag.value.to === ordered.value.length ? ' shadow-[inset_0_-2px_0_var(--nm-primary)]' : '');

const ACTIONS = { accept: ['green', 'Autoriser'], drop: ['red', 'Bloquer'], reject: ['amber', 'Rejeter'], limited: ['amber', 'Limité'] };
const ORIGINS = {
    netmanager: ['blue', 'netManager'], defconf: ['gray', 'par défaut'], hotspot: ['amber', 'hotspot'],
    dynamic: ['gray', 'dynamique'], manual: ['gray', 'manuelle'],
};
const groupName = (id) => props.addressGroups.find((g) => String(g.id) === String(id))?.name || `#${id}`;
const portGroup = (id) => props.portGroups.find((g) => String(g.id) === String(id));
function side(r, s) {
    if (r[`${s}_type`] === 'address') return r[`${s}_value`];
    if (r[`${s}_type`] === 'group') return `groupe « ${groupName(r[`${s}_value`])} »`;
    return 'tout';
}
function proto(r) {
    const p = { any: 'tout protocole', tcp: 'TCP', udp: 'UDP', 'tcp-udp': 'TCP+UDP', icmp: 'ICMP' };
    if (r.port_type === 'group') {
        const g = portGroup(r.port_value);
        return g ? `« ${g.name} » (${svcLabel(g)})` : 'groupe de ports ?';
    }
    return p[r.protocol] + (r.port_type === 'ports' ? ` ${r.port_value}` : '');
}
const zoneById = (id) => props.zones.find((z) => z.id === id);
function scope(r) {
    if (r.src_zone_id || r.dst_zone_id) return `zones ${zoneById(r.src_zone_id)?.name || 'toutes'} → ${zoneById(r.dst_zone_id)?.name || 'toutes'}`;
    const parts = [];
    if (r.in_interface) parts.push(`entrée ${r.in_interface}`);
    if (r.out_interface) parts.push(`sortie ${r.out_interface}`);
    return parts.join(' · ') || 'toutes interfaces';
}

function switchRouter(id) {
    router.get('/firewall', { device: id }, { preserveState: false });
}

// ---- règle (création / modification)
const ruleModal = ref(false);
const editing = ref(null);
const blank = () => ({
    enabled: true, scope: props.zones.some((z) => z.kind !== 'gateway') ? 'zones' : 'interfaces', src_zone_id: '', dst_zone_id: '',
    chain: 'forward', action: 'drop', in_interface: '', out_interface: '', src_type: 'any', src_value: '',
    dst_type: 'any', dst_value: '', protocol: 'any', port_type: 'any', port_value: '', comment: '',
});
const form = useForm(blank());
function openRule(r = null, preset = {}) {
    editing.value = r;
    form.clearErrors();
    Object.assign(form, blank(), r ? Object.fromEntries(Object.keys(blank()).map((k) => [k, r[k] ?? ''])) : {}, preset);
    if (r) form.scope = r.src_zone_id || r.dst_zone_id ? 'zones' : 'interfaces';
    ruleModal.value = true;
}
function saveRule() {
    const opts = { preserveScroll: true, onSuccess: () => (ruleModal.value = false) };
    form.transform((d) => ({
        ...d, in_interface: d.in_interface || null, out_interface: d.out_interface || null,
        src_zone_id: d.src_zone_id || null, dst_zone_id: d.dst_zone_id || null,
    }));
    editing.value ? form.put(`/firewall/rules/${editing.value.id}`, opts) : form.post(`/firewall/${props.device.id}/rules`, opts);
}
const post = (url, data = {}) => router.post(url, data, { preserveScroll: true });
function removeRule(r) {
    if (confirm(`Supprimer la règle n°${r.position} ?`)) router.delete(`/firewall/rules/${r.id}`, { preserveScroll: true });
}
function lockRule(r, locked) {
    if (locked || confirm('Déverrouiller cette règle ? Elle pourra de nouveau être modifiée ou supprimée.')) post(`/firewall/rules/${r.id}/lock`, { locked });
}

// ---- zones (façon UniFi) : cartes + matrice source → destination
const customZones = computed(() => props.zones.filter((z) => z.kind !== 'gateway'));
const gateway = computed(() => props.zones.find((z) => z.kind === 'gateway'));
const ifaceZone = computed(() => Object.fromEntries(props.zones.flatMap((z) => (z.interfaces || []).map((i) => [i, z]))));
const unzoned = computed(() => props.interfaces.filter((i) => !ifaceZone.value[i.name]));
const ifaceLabel = (name) => {
    const i = props.interfaces.find((x) => x.name === name);
    return i?.comment ? `${name} (${i.comment})` : name;
};
const policyOf = (src, dst) => props.zonePolicies.find((p) => p.src_zone_id === src.id && p.dst_zone_id === dst.id);
const pairRules = (src, dst) => props.rules.filter((r) => r.src_zone_id === src.id && r.dst_zone_id === dst.id);
const POLICIES = {
    router: { label: 'Par défaut', hint: 'Comportement actuel du routeur (règles existantes)', cell: 'bg-surface-2 text-muted' },
    accept: { label: 'Autorisé', hint: 'Tout autoriser', cell: 'bg-ok/15 text-ok' },
    limited: { label: 'Limité', hint: 'Seulement les services choisis, le reste bloqué', cell: 'bg-yellow-400/15 text-yellow-500' },
    drop: { label: 'Bloqué', hint: 'Tout bloquer (les réponses aux connexions établies passent)', cell: 'bg-bad/15 text-bad' },
};
// politiques de zones dans l'ordre de la matrice (paires disjointes : l'ordre entre elles est sans effet)
const sortedPolicies = computed(() => {
    const rank = Object.fromEntries(props.zones.map((z, i) => [z.id, i]));
    return props.zonePolicies.filter((p) => zoneById(p.src_zone_id) && zoneById(p.dst_zone_id))
        .sort((a, b) => rank[a.src_zone_id] - rank[b.src_zone_id] || rank[a.dst_zone_id] - rank[b.dst_zone_id]);
});
// même zone : utile seulement si la zone regroupe plusieurs interfaces (trafic routé entre elles) ;
// avec une seule interface, le trafic reste dans le VLAN et ne traverse pas le pare-feu (case gardée si déjà réglée)
const deadCell = (src, dst) => src.id === dst.id && (src.interfaces || []).length < 2 && !policyOf(src, dst) && !pairRules(src, dst).length;
const cellPolicy = (src, dst) => policyOf(src, dst)?.action || 'router';

const pair = ref(null); // { src, dst }
const pairPolicy = computed(() => (pair.value ? cellPolicy(pair.value.src, pair.value.dst) : 'router'));
const pairLocked = computed(() => (pair.value ? !!policyOf(pair.value.src, pair.value.dst)?.locked : false));
function setPolicy(policy, services = []) {
    router.post(`/firewall/${props.device.id}/zone-policy`, { src_zone_id: pair.value.src.id, dst_zone_id: pair.value.dst.id, policy, services }, {
        preserveScroll: true,
        onSuccess: () => (svcEdit.value = null),
        onError: (e) => toastError(Object.values(e)[0] || 'Enregistrement impossible.'),
    });
}

// ---- services (groupes de ports) : politique « limitée », et services essentiels proposés lors d'un blocage vers le routeur
const ESSENTIALS = ['DNS', 'DHCP', 'NTP', 'Ping'];
const essentialIds = () => props.portGroups.filter((g) => ESSENTIALS.includes(g.name)).map((g) => g.id);
const svcEdit = ref(null); // { ids: [], proposeDrop: bool }
const svcSearch = ref('');
watch(pair, () => { svcEdit.value = null; svcSearch.value = ''; });
const serviceNames = (pol) => (pol?.services || []).map((id) => portGroup(id)?.name).filter(Boolean);
const svcList = computed(() => {
    const q = svcSearch.value.trim().toLowerCase();
    return props.portGroups.filter((g) => !q || g.name.toLowerCase().includes(q) || (g.ports || '').includes(q) || (g.description || '').toLowerCase().includes(q));
});
function clickPolicy(k) {
    const current = policyOf(pair.value.src, pair.value.dst);
    if (k === 'limited') {
        svcEdit.value = { ids: current?.action === 'limited' ? [...(current.services || [])] : pair.value.dst.kind === 'gateway' ? essentialIds() : [], proposeDrop: false };
    } else if (k === 'drop' && pair.value.dst.kind === 'gateway' && pairPolicy.value !== 'drop') {
        svcEdit.value = { ids: essentialIds(), proposeDrop: true }; // proposer de laisser passer le minimum
    } else if (pairPolicy.value !== k) {
        setPolicy(k);
    }
}
function toggleSvc(id) {
    const ids = svcEdit.value.ids;
    svcEdit.value.ids = ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id];
}
const svcLabel = (g) => (g.protocol === 'icmp' ? 'ICMP' : `${{ tcp: 'TCP', udp: 'UDP', 'tcp-udp': 'TCP+UDP' }[g.protocol]} ${g.ports}`);
function addPairRule() {
    const { src, dst } = pair.value;
    pair.value = null;
    openRule(null, { scope: 'zones', src_zone_id: src.id, dst_zone_id: dst.id, action: 'accept' });
}
function editPairRule(r) {
    pair.value = null;
    openRule(r);
}

const ZONE_COLORS = ['#2563eb', '#16a34a', '#ea580c', '#9333ea', '#0891b2', '#db2777', '#ca8a04', '#4f46e5', '#059669', '#dc2626'];
const zoneModal = ref(false);
const zoneEditing = ref(null);
const zf = useForm({ name: '', color: ZONE_COLORS[0], interfaces: [] });
function openZone(z = null) {
    zoneEditing.value = z;
    zf.clearErrors();
    Object.assign(zf, z ? { name: z.name, color: z.color, interfaces: [...(z.interfaces || [])] }
        : { name: '', color: ZONE_COLORS[customZones.value.length % ZONE_COLORS.length], interfaces: [] });
    zoneModal.value = true;
}
function toggleIface(name) {
    zf.interfaces = zf.interfaces.includes(name) ? zf.interfaces.filter((i) => i !== name) : [...zf.interfaces, name];
}
function saveZone() {
    const opts = { preserveScroll: true, onSuccess: () => (zoneModal.value = false) };
    zoneEditing.value ? zf.put(`/firewall/zones/${zoneEditing.value.id}`, opts) : zf.post(`/firewall/${props.device.id}/zones`, opts);
}
function removeZone(z) {
    if (confirm(`Supprimer la zone « ${z.name} » ? Ses politiques par défaut seront supprimées.`)) router.delete(`/firewall/zones/${z.id}`, { preserveScroll: true });
}

// ---- groupes
const agModal = ref(false);
const agEditing = ref(null);
const ag = useForm({ name: '', addresses: '', description: '' });
function openAg(g = null) {
    agEditing.value = g;
    ag.clearErrors();
    Object.assign(ag, g ? { name: g.name, addresses: (g.addresses || []).join('\n'), description: g.description || '' } : { name: '', addresses: '', description: '' });
    agModal.value = true;
}
function saveAg() {
    const opts = { preserveScroll: true, onSuccess: () => (agModal.value = false) };
    agEditing.value ? ag.put(`/firewall/address-groups/${agEditing.value.id}`, opts) : ag.post('/firewall/address-groups', opts);
}
const pgModal = ref(false);
const pgEditing = ref(null);
const pg = useForm({ name: '', protocol: 'tcp', ports: '', description: '' });
function openPg(g = null) {
    pgEditing.value = g;
    pg.clearErrors();
    Object.assign(pg, g ? { name: g.name, protocol: g.protocol, ports: g.ports, description: g.description || '' } : { name: '', protocol: 'tcp', ports: '', description: '' });
    pgModal.value = true;
}
function savePg() {
    const opts = { preserveScroll: true, onSuccess: () => (pgModal.value = false) };
    pgEditing.value ? pg.put(`/firewall/port-groups/${pgEditing.value.id}`, opts) : pg.post('/firewall/port-groups', opts);
}
function removeGroup(kind, g) {
    if (confirm(`Supprimer le groupe « ${g.name} » ?`)) router.delete(`/firewall/${kind}/${g.id}`, { preserveScroll: true });
}

// ---- routeur : lecture, prévisualisation, application
const reading = ref(false);
useAutoRefresh(['rules', 'device', 'zones', 'zonePolicies', 'snapshot', 'backups'], {
    ms: 10000,
    paused: () => ruleModal.value || zoneModal.value || agModal.value || pgModal.value || !!pair.value || !!svcEdit.value
        || drag.value.from !== null || reading.value || ['previewing', 'preview', 'applying'].includes(flow.state.value),
});
function readRouter() {
    reading.value = true;
    runJob(() => http.post(`/firewall/${props.device.id}/read`), {
        success: (j) => j.result?.message || 'Règles lues.', pending: () => (reading.value = false),
    });
}
const flow = useJobFlow({ successMessage: 'Pare-feu appliqué (sauvegarde des règles faite avant).' });
async function preview() {
    await flow.preview(() => http.post(`/firewall/${props.device.id}/apply`));
    // routeur déjà conforme : le moteur l'a noté, on rafraîchit l'indicateur « Modifications à appliquer »
    if (flow.state.value === 'preview' && !flow.changes.value.length) router.reload({ only: ['device'] });
}

const routerRules = computed(() => props.snapshot?.data?.rules || []);
const chains = computed(() => [...new Set(routerRules.value.map((r) => r.chain))]);
const tabs = computed(() => [
    { key: 'zones', label: 'Zones', count: customZones.value.length },
    { key: 'rules', label: 'Règles netManager', count: props.rules.length + props.zonePolicies.length },
    { key: 'router', label: 'Règles du routeur', count: routerRules.value.length },
    { key: 'groups', label: 'Groupes', count: props.addressGroups.length + props.portGroups.length },
    { key: 'backups', label: 'Sauvegardes', count: props.backups.length },
]);
</script>

<template>
    <Head title="Pare-feu" />
    <EmptyState v-if="!device" :icon="BrickWall" title="Aucun routeur compatible"
        text="Le pare-feu simplifié est disponible pour les routeurs MikroTik adoptés (d'autres équipements suivront)." />
    <div v-else class="space-y-5">
        <Card>
            <div class="flex flex-wrap items-center gap-3">
                <BrickWall class="size-5 text-primary" />
                <select v-if="routers.length > 1" class="nm-input w-auto" :value="device.id" @change="switchRouter($event.target.value)">
                    <option v-for="r in routers" :key="r.id" :value="r.id">{{ r.name }} ({{ r.host }})</option>
                </select>
                <span v-else class="font-semibold">{{ device.name }} <span class="nm-mono text-xs text-muted">{{ device.host }}</span></span>
                <Badge v-if="device.pending" tone="amber">Modifications à appliquer</Badge>
                <span v-else-if="device.synced_at" class="text-xs text-muted">Appliqué {{ ago(device.synced_at) }}</span>
                <div class="flex-1" />
                <Button v-if="canOperate" :icon="RefreshCw" :loading="reading" @click="readRouter">Lire le routeur</Button>
                <Button v-if="canOperate && flow.state.value !== 'preview'" variant="primary" :icon="Eye"
                    :loading="flow.state.value === 'previewing'" @click="preview">Prévisualiser l'application</Button>
            </div>
            <div v-if="canOperate && ['preview', 'applying', 'error'].includes(flow.state.value)" class="mt-4 space-y-3 border-t border-line pt-4">
                <div v-if="flow.state.value === 'error'" class="flex gap-2 rounded-lg bg-bad/10 p-3 text-sm text-bad"><AlertTriangle class="size-4 shrink-0" />{{ flow.error.value }}</div>
                <template v-else>
                    <p class="text-xs text-muted">Seules les règles netManager sont modifiées ; les règles par défaut, du hotspot et manuelles restent intactes.
                        Une sauvegarde des règles en place est faite juste avant l'application.</p>
                    <ChangeList v-if="flow.changes.value.length" :changes="flow.changes.value" />
                    <p v-else class="flex items-center gap-2 text-sm text-ok"><CheckCircle2 class="size-4" /> Le routeur est déjà à jour.</p>
                </template>
                <div class="flex justify-end gap-2">
                    <Button @click="flow.reset()">Fermer</Button>
                    <Button v-if="flow.state.value !== 'error'" variant="primary" :loading="flow.state.value === 'applying'"
                        :disabled="!flow.changes.value.length" @click="flow.apply()">Sauvegarder puis appliquer</Button>
                </div>
            </div>
        </Card>

        <Card flush>
            <div class="px-4 pt-2"><Tabs v-model="tab" :tabs="tabs" /></div>

            <!-- zones + matrice -->
            <div v-if="tab === 'zones'" class="space-y-6 p-4">
                <div v-if="blockRules.length" class="flex flex-wrap items-center gap-2 rounded-lg bg-bad/10 p-3 text-sm">
                    <Ban class="size-4 text-bad" />
                    <span class="font-medium">{{ blockRules.length }} règle(s) de blocage de clients</span>
                    <span class="text-muted">— {{ [...new Set(blockRules.map((r) => r.comment?.replace(/^Blocage client /, '').replace(/ → routeur$/, '')))].join(', ') }}</span>
                    <div class="flex-1" />
                    <Button size="sm" @click="highlight = new Set(blockRules.map((r) => r.id)); tab = 'rules'">Voir dans les règles netManager</Button>
                </div>
                <div>
                    <div class="mb-3 flex flex-wrap items-center gap-2">
                        <span class="font-medium">Zones</span>
                        <span class="text-xs text-muted">Regroupez VLAN et ports : les règles s'écrivent ensuite d'une zone à l'autre.</span>
                        <div class="flex-1" />
                        <Button v-if="canOperate && interfaces.some((i) => i.type === 'vlan' && !ifaceZone[i.name])" size="sm" :icon="Layers"
                            @click="post(`/firewall/${device.id}/zones/per-vlan`)">Une zone par VLAN</Button>
                        <Button v-if="canOperate" variant="primary" size="sm" :icon="Plus" @click="openZone()">Nouvelle zone</Button>
                    </div>
                    <div class="grid grid-cols-[repeat(auto-fill,minmax(14rem,17rem))] gap-3">
                        <div v-for="z in zones" :key="z.id" class="rounded-xl border border-line bg-surface p-3" :style="{ borderTop: `4px solid ${z.color}` }">
                            <div class="flex items-center gap-2">
                                <span class="size-2.5 rounded-full" :style="{ background: z.color }" />
                                <span class="font-semibold">{{ z.name }}</span>
                                <div class="flex-1" />
                                <template v-if="canOperate && z.kind !== 'gateway'">
                                    <Button size="sm" variant="ghost" :icon="Pencil" title="Modifier" @click="openZone(z)" />
                                    <Button size="sm" variant="ghost" :icon="Trash2" title="Supprimer" @click="removeZone(z)" />
                                </template>
                            </div>
                            <p v-if="z.kind === 'gateway'" class="mt-2 text-xs text-muted">Le routeur lui-même : administration, DNS, DHCP…</p>
                            <div v-else class="mt-2 flex flex-wrap gap-1">
                                <span v-for="i in z.interfaces" :key="i" class="nm-mono rounded-md bg-surface-2 px-1.5 py-0.5 text-xs">{{ ifaceLabel(i) }}</span>
                                <span v-if="!(z.interfaces || []).length" class="text-xs text-warn">Aucune interface</span>
                            </div>
                        </div>
                    </div>
                    <p v-if="unzoned.length" class="mt-2 text-xs text-muted">
                        Hors zone : <span class="nm-mono">{{ unzoned.map((i) => i.name).join(', ') }}</span>
                    </p>
                </div>

                <div v-if="customZones.length">
                    <div class="mb-2 flex flex-wrap items-center gap-3">
                        <span class="font-medium">Matrice des flux</span>
                        <span class="text-xs text-muted">Cliquez une case pour choisir la politique et ajouter des règles entre deux zones.</span>
                        <div class="flex-1" />
                        <span v-for="(p, k) in POLICIES" :key="k" :class="['rounded-md px-2 py-0.5 text-xs font-medium', p.cell]">{{ p.label }}</span>
                    </div>
                    <div class="overflow-x-auto">
                        <table class="border-separate border-spacing-1.5 text-sm">
                            <thead>
                                <tr>
                                    <th class="p-1 text-left text-xs font-normal text-muted">Source ↓ &nbsp; Destination →</th>
                                    <th v-for="d in zones" :key="d.id" class="min-w-28 p-1 text-center">
                                        <span class="inline-flex items-center gap-1.5"><span class="size-2.5 rounded-full" :style="{ background: d.color }" />{{ d.name }}</span>
                                    </th>
                                </tr>
                            </thead>
                            <tbody>
                                <tr v-for="s in customZones" :key="s.id">
                                    <th class="p-1 pr-3 text-left">
                                        <span class="inline-flex items-center gap-1.5"><span class="size-2.5 rounded-full" :style="{ background: s.color }" />{{ s.name }}</span>
                                    </th>
                                    <td v-for="d in zones" :key="d.id" class="p-0">
                                        <div v-if="deadCell(s, d)" class="flex h-16 w-full items-center justify-center rounded-lg border border-dashed border-line text-xs text-muted/60"
                                            title="Une seule interface : le trafic interne reste dans le VLAN (pont) et ne passe pas par le pare-feu">—</div>
                                        <button v-else type="button" :class="['flex h-16 w-full flex-col items-center justify-center rounded-lg px-2 transition hover:ring-2 hover:ring-primary', POLICIES[cellPolicy(s, d)].cell]"
                                            :title="`${s.name} → ${d.name} : ${cellPolicy(s, d) === 'limited' ? 'seulement ' + serviceNames(policyOf(s, d)).join(', ') : POLICIES[cellPolicy(s, d)].hint}`" @click="pair = { src: s, dst: d }">
                                            <span class="flex items-center gap-1 text-xs font-semibold">
                                                <Lock v-if="policyOf(s, d)?.locked" class="size-3" />{{ POLICIES[cellPolicy(s, d)].label }}
                                            </span>
                                            <span v-if="cellPolicy(s, d) === 'limited'" class="max-w-32 truncate text-[11px]" :title="serviceNames(policyOf(s, d)).join(', ')">
                                                {{ serviceNames(policyOf(s, d)).join(', ') }}
                                            </span>
                                            <span v-if="s.id === d.id" class="text-[10px] opacity-70">entre ses interfaces</span>
                                            <span v-if="pairRules(s, d).length" class="mt-0.5 rounded-full bg-surface px-1.5 text-[11px] text-fg">
                                                {{ pairRules(s, d).length }} règle{{ pairRules(s, d).length > 1 ? 's' : '' }}
                                            </span>
                                        </button>
                                    </td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                    <p class="mt-2 text-xs text-muted">
                        Ordre d'évaluation : règles d'état du routeur (connexions établies), puis règles spécifiques (onglet « Règles netManager »),
                        puis la politique de la case. « Par défaut » laisse les règles existantes du routeur décider.
                    </p>
                </div>
                <EmptyState v-else :icon="Layers" title="Aucune zone"
                    text="Créez des zones (ex. « Administration », « Élèves », « Invités », « Internet ») en y rangeant les VLAN et ports du routeur." />
            </div>

            <!-- règles netManager -->
            <div v-else-if="tab === 'rules'">
                <div class="flex flex-wrap items-center gap-2 p-3 text-xs text-muted">
                    Évaluées dans l'ordre, pour les nouvelles connexions, juste après les règles d'état par défaut du routeur.
                    <div class="flex-1" />
                    <Button v-if="canOperate" variant="primary" size="sm" :icon="Plus" @click="openRule()">Nouvelle règle</Button>
                </div>
                <div class="overflow-x-auto">
                    <table v-if="ordered.length" class="nm-table">
                        <thead><tr><th class="w-6" /><th>#</th><th>Active</th><th>Action</th><th>Trafic</th><th>Zones / interfaces</th><th>Source</th><th>Destination</th><th>Protocole / ports</th><th>Commentaire</th><th /></tr></thead>
                        <tbody>
                            <tr v-for="(r, i) in ordered" :key="r.id" :class="[!r.enabled && 'opacity-55', drag.from === i && 'opacity-40', dropLine(i), highlight.has(r.id) && 'bg-warn/15']"
                                :draggable="canOperate && !r.locked" @dragstart="onDragStart($event, i)" @dragover="onDragOver($event, i)"
                                @drop.prevent="onDrop" @dragend="onDragEnd">
                                <td class="pr-0">
                                    <GripVertical v-if="canOperate && !r.locked" class="size-4 cursor-grab text-muted active:cursor-grabbing" title="Glisser pour déplacer" />
                                </td>
                                <td class="tabular-nums text-muted">{{ i + 1 }}</td>
                                <td><input type="checkbox" class="accent-[var(--nm-primary)]" :checked="r.enabled" :disabled="!canOperate || r.locked" @change="post(`/firewall/rules/${r.id}/toggle`)" /></td>
                                <td><Badge :tone="ACTIONS[r.action][0]">{{ ACTIONS[r.action][1] }}</Badge></td>
                                <td class="text-xs">{{ r.chain === 'input' ? 'vers le routeur' : 'traversant' }}</td>
                                <td class="text-xs">
                                    <span v-if="r.src_zone_id || r.dst_zone_id" class="inline-flex items-center gap-1 whitespace-nowrap">
                                        <span class="rounded-md px-1.5 py-0.5 text-white" :style="{ background: zoneById(r.src_zone_id)?.color || '#94a3b8' }">{{ zoneById(r.src_zone_id)?.name || 'toutes' }}</span>
                                        <ArrowRight class="size-3 text-muted" />
                                        <span class="rounded-md px-1.5 py-0.5 text-white" :style="{ background: zoneById(r.dst_zone_id)?.color || '#94a3b8' }">{{ zoneById(r.dst_zone_id)?.name || 'toutes' }}</span>
                                    </span>
                                    <span v-else class="nm-mono">{{ scope(r) }}</span>
                                </td>
                                <td class="nm-mono text-xs">{{ side(r, 'src') }}</td>
                                <td class="nm-mono text-xs">{{ side(r, 'dst') }}</td>
                                <td class="text-xs">{{ proto(r) }}</td>
                                <td class="max-w-56 truncate text-xs text-muted" :title="r.comment">
                                    <button v-if="r.client_mac" class="hover:text-primary hover:underline" title="Fiche détail du client bloqué" @click.stop="clientMac = r.client_mac"><Ban class="mr-1 inline size-3.5 text-bad" />{{ r.comment }}</button>
                                    <template v-else>{{ r.comment }}</template>
                                </td>
                                <td class="whitespace-nowrap text-right">
                                    <span v-if="r.locked" class="mr-1 inline-flex items-center gap-1 text-xs text-warn" :title="`Verrouillée${r.locked_by ? ' par ' + r.locked_by.name : ''}`"><Lock class="size-3.5" /></span>
                                    <template v-if="canOperate && !r.locked">
                                        <Button size="sm" variant="ghost" :icon="ArrowUp" title="Monter" :disabled="i === 0" @click="post(`/firewall/rules/${r.id}/move`, { direction: 'up' })" />
                                        <Button size="sm" variant="ghost" :icon="ArrowDown" title="Descendre" :disabled="i === ordered.length - 1" @click="post(`/firewall/rules/${r.id}/move`, { direction: 'down' })" />
                                        <Button size="sm" variant="ghost" :icon="Pencil" title="Modifier" @click="openRule(r)" />
                                        <Button size="sm" variant="ghost" :icon="Trash2" title="Supprimer" @click="removeRule(r)" />
                                    </template>
                                    <Button v-if="isAdmin" size="sm" variant="ghost" :icon="r.locked ? Unlock : Lock" :title="r.locked ? 'Déverrouiller' : 'Verrouiller'" @click="lockRule(r, !r.locked)" />
                                </td>
                            </tr>
                        </tbody>
                    </table>
                    <EmptyState v-else-if="!sortedPolicies.length" :icon="BrickWall" title="Aucune règle netManager" text="Ajoutez une règle d'autorisation ou de filtrage pour un VLAN ou un port du routeur." />
                </div>
                <div v-if="sortedPolicies.length" class="border-t border-line">
                    <div class="flex flex-wrap items-center gap-2 p-3 text-xs text-muted">
                        <Layers class="size-4" />
                        <span class="font-medium text-fg">Politiques de zones</span>
                        évaluées après les règles ci-dessus (à modifier depuis la matrice de l'onglet « Zones »).
                    </div>
                    <div class="overflow-x-auto">
                        <table class="nm-table">
                            <thead><tr><th class="w-6" /><th>#</th><th>Active</th><th>Action</th><th>Trafic</th><th>Zones</th><th>Source</th><th>Destination</th><th>Protocole / ports</th><th /></tr></thead>
                            <tbody>
                                <tr v-for="(p, i) in sortedPolicies" :key="p.id">
                                    <td />
                                    <td class="tabular-nums text-muted">{{ ordered.length + i + 1 }}</td>
                                    <td><input type="checkbox" class="accent-[var(--nm-primary)]" :checked="p.enabled" disabled /></td>
                                    <td><Badge :tone="ACTIONS[p.action][0]">{{ ACTIONS[p.action][1] }}</Badge></td>
                                    <td class="text-xs">{{ zoneById(p.dst_zone_id)?.kind === 'gateway' ? 'vers le routeur' : 'traversant' }}</td>
                                    <td class="text-xs">
                                        <span class="inline-flex items-center gap-1 whitespace-nowrap">
                                            <span class="rounded-md px-1.5 py-0.5 text-white" :style="{ background: zoneById(p.src_zone_id)?.color }">{{ zoneById(p.src_zone_id)?.name }}</span>
                                            <ArrowRight class="size-3 text-muted" />
                                            <span class="rounded-md px-1.5 py-0.5 text-white" :style="{ background: zoneById(p.dst_zone_id)?.color }">{{ zoneById(p.dst_zone_id)?.name }}</span>
                                        </span>
                                    </td>
                                    <td class="nm-mono text-xs">tout</td>
                                    <td class="nm-mono text-xs">tout</td>
                                    <td class="text-xs">{{ p.action === 'limited' ? `seulement ${serviceNames(p).join(', ')}, reste bloqué` : 'tout protocole' }}</td>
                                    <td class="whitespace-nowrap text-right">
                                        <Lock v-if="p.locked" class="mr-1 inline size-3.5 text-warn" />
                                        <Button size="sm" variant="ghost" :icon="Pencil" title="Modifier dans la matrice"
                                            @click="pair = { src: zoneById(p.src_zone_id), dst: zoneById(p.dst_zone_id) }" />
                                        <Button v-if="isAdmin" size="sm" variant="ghost" :icon="p.locked ? Unlock : Lock" :title="p.locked ? 'Déverrouiller' : 'Verrouiller'" @click="lockRule(p, !p.locked)" />
                                    </td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                </div>
            </div>

            <!-- règles en place sur le routeur -->
            <div v-else-if="tab === 'router'" class="p-4">
                <p class="mb-3 text-xs text-muted">
                    <template v-if="snapshot">Lues {{ ago(snapshot.read_at) }}.</template> Lecture seule : netManager ne modifie que ses propres règles (badge « netManager »).
                    <button v-if="canOperate" type="button" class="text-primary hover:underline" @click="readRouter">Relire</button>
                </p>
                <EmptyState v-if="!snapshot" title="Règles non lues" text="« Lire le routeur » affiche les règles en place." />
                <div v-for="c in chains" :key="c" class="mb-4">
                    <div class="nm-label">Chaîne {{ c }}</div>
                    <ul class="divide-y divide-line rounded-lg border border-line text-xs">
                        <li v-for="r in routerRules.filter((x) => x.chain === c)" :key="r.id" :class="['flex flex-wrap items-center gap-2 px-3 py-1.5', r.disabled && 'opacity-50', r.origin === 'netmanager' && 'bg-primary-soft/40']">
                            <span class="w-6 tabular-nums text-muted">{{ r.position }}</span>
                            <Badge :tone="ORIGINS[r.origin]?.[0] || 'gray'">{{ ORIGINS[r.origin]?.[1] || r.origin }}</Badge>
                            <span class="font-medium">{{ r.action }}</span>
                            <span class="nm-mono text-muted">{{ r.summary }}</span>
                            <span class="ml-auto max-w-80 truncate text-muted" :title="r.comment">{{ r.comment }}</span>
                        </li>
                    </ul>
                </div>
            </div>

            <!-- groupes -->
            <div v-else-if="tab === 'groups'" class="grid gap-5 p-4 lg:grid-cols-2">
                <div>
                    <div class="mb-2 flex items-center"><span class="font-medium">Groupes d'adresses</span><div class="flex-1" />
                        <Button v-if="canOperate" size="sm" :icon="Plus" @click="openAg()">Nouveau</Button></div>
                    <ul class="divide-y divide-line rounded-lg border border-line text-sm">
                        <li v-for="g in addressGroups" :key="g.id" class="flex items-center gap-2 px-3 py-2">
                            <div class="min-w-0 flex-1"><div class="font-medium">{{ g.name }}</div>
                                <div class="nm-mono truncate text-xs text-muted">{{ (g.addresses || []).join(', ') }}</div></div>
                            <Button v-if="canOperate" size="sm" variant="ghost" :icon="Pencil" @click="openAg(g)" />
                            <Button v-if="canOperate" size="sm" variant="ghost" :icon="Trash2" @click="removeGroup('address-groups', g)" />
                        </li>
                        <li v-if="!addressGroups.length" class="px-3 py-2 text-xs text-muted">Aucun groupe.</li>
                    </ul>
                </div>
                <div>
                    <div class="mb-2 flex items-center"><span class="font-medium">Services (groupes de ports)</span><div class="flex-1" />
                        <Button v-if="canOperate" size="sm" :icon="Plus" @click="openPg()">Nouveau</Button></div>
                    <ul class="divide-y divide-line rounded-lg border border-line text-sm">
                        <li v-for="g in portGroups" :key="g.id" class="flex items-center gap-2 px-3 py-2">
                            <div class="min-w-0 flex-1"><div class="font-medium">{{ g.name }}</div>
                                <div class="nm-mono text-xs text-muted">{{ svcLabel(g) }}<span v-if="g.description" class="font-sans"> · {{ g.description }}</span></div></div>
                            <Button v-if="canOperate" size="sm" variant="ghost" :icon="Pencil" @click="openPg(g)" />
                            <Button v-if="canOperate" size="sm" variant="ghost" :icon="Trash2" @click="removeGroup('port-groups', g)" />
                        </li>
                        <li v-if="!portGroups.length" class="px-3 py-2 text-xs text-muted">Aucun groupe.</li>
                    </ul>
                </div>
            </div>

            <!-- sauvegardes -->
            <div v-else class="p-4">
                <p class="mb-3 text-xs text-muted">Export « /ip firewall » du routeur, fait automatiquement avant chaque application.</p>
                <ul class="divide-y divide-line rounded-lg border border-line text-sm">
                    <li v-for="b in backups" :key="b.id" class="flex items-center gap-4 px-3 py-2">
                        <span class="tabular-nums">{{ dateTime(b.created_at) }}</span>
                        <span class="text-xs text-muted">{{ (b.size / 1024).toFixed(1) }} Ko</span>
                        <span v-if="b.user" class="text-xs text-muted">par {{ b.user }}</span>
                        <a v-if="canOperate" :href="`/exports/${b.id}/download`" class="ml-auto inline-flex items-center gap-1 text-primary hover:underline"><Download class="size-3.5" /> Télécharger</a>
                    </li>
                    <li v-if="!backups.length" class="px-3 py-2 text-xs text-muted">Aucune sauvegarde pour l'instant.</li>
                </ul>
            </div>
        </Card>
    </div>

    <!-- formulaire de règle -->
    <Modal :open="ruleModal" :title="editing ? `Règle n°${ordered.findIndex((r) => r.id === editing.id) + 1}` : 'Nouvelle règle'" width="max-w-2xl" @close="ruleModal = false">
        <form id="rule-form" class="grid gap-4 sm:grid-cols-2" @submit.prevent="saveRule">
            <Field label="Action" :error="form.errors.action">
                <select v-model="form.action" class="nm-input">
                    <option value="accept">Autoriser</option><option value="drop">Bloquer (silencieux)</option><option value="reject">Rejeter (avec réponse)</option>
                </select>
            </Field>
            <Field label="Portée">
                <div class="flex rounded-lg border border-line p-0.5 text-sm">
                    <button v-for="o in [['zones', 'Zones'], ['interfaces', 'Interfaces']]" :key="o[0]" type="button"
                        :class="['flex-1 rounded-md px-3 py-1', form.scope === o[0] ? 'bg-primary text-white' : 'text-muted hover:text-fg']"
                        :disabled="o[0] === 'zones' && !customZones.length" @click="form.scope = o[0]">{{ o[1] }}</button>
                </div>
            </Field>
            <template v-if="form.scope === 'zones'">
                <Field label="Zone source" hint="D'où vient le trafic" :error="form.errors.src_zone_id">
                    <select v-model="form.src_zone_id" class="nm-input">
                        <option value="">— Toutes —</option>
                        <option v-for="z in customZones" :key="z.id" :value="z.id">{{ z.name }}</option>
                    </select>
                </Field>
                <Field label="Zone destination" hint="« Routeur » = le routeur lui-même" :error="form.errors.dst_zone_id">
                    <select v-model="form.dst_zone_id" class="nm-input">
                        <option value="">— Toutes —</option>
                        <option v-for="z in zones" :key="z.id" :value="z.id">{{ z.name }}</option>
                    </select>
                </Field>
                <div />
            </template>
            <template v-else>
            <Field label="Trafic" :error="form.errors.chain">
                <select v-model="form.chain" class="nm-input">
                    <option value="forward">Traversant le routeur (entre réseaux / Internet)</option>
                    <option value="input">À destination du routeur lui-même</option>
                </select>
            </Field>
            <Field label="Interface d'entrée (VLAN ou port)" hint="D'où vient le trafic" :error="form.errors.in_interface">
                <select v-model="form.in_interface" class="nm-input">
                    <option value="">— Toutes —</option>
                    <option v-for="i in interfaces" :key="i.name" :value="i.name">{{ i.name }}{{ i.comment ? ` (${i.comment})` : '' }}</option>
                </select>
            </Field>
            <Field v-if="form.chain === 'forward'" label="Interface de sortie" hint="Où va le trafic" :error="form.errors.out_interface">
                <select v-model="form.out_interface" class="nm-input">
                    <option value="">— Toutes —</option>
                    <option v-for="i in interfaces" :key="i.name" :value="i.name">{{ i.name }}{{ i.comment ? ` (${i.comment})` : '' }}</option>
                </select>
            </Field>
            <div v-else />
            <div />
            </template>
            <template v-for="s in [['src', 'Source'], ['dst', 'Destination']]" :key="s[0]">
                <Field :label="s[1]" :error="form.errors[`${s[0]}_value`]">
                    <div class="flex gap-2">
                        <select v-model="form[`${s[0]}_type`]" class="nm-input w-36 shrink-0">
                            <option value="any">Toutes</option><option value="address">Adresse</option><option value="group">Groupe</option>
                        </select>
                        <input v-if="form[`${s[0]}_type`] === 'address'" v-model="form[`${s[0]}_value`]" class="nm-input nm-mono" placeholder="192.168.10.0/24" />
                        <select v-else-if="form[`${s[0]}_type`] === 'group'" v-model="form[`${s[0]}_value`]" class="nm-input">
                            <option value="">— Choisir —</option>
                            <option v-for="g in addressGroups" :key="g.id" :value="String(g.id)">{{ g.name }}</option>
                        </select>
                    </div>
                </Field>
            </template>
            <Field label="Protocole" :error="form.errors.protocol">
                <select v-model="form.protocol" class="nm-input" :disabled="form.port_type === 'group'">
                    <option value="any">Tous</option><option value="tcp">TCP</option><option value="udp">UDP</option>
                    <option value="tcp-udp">TCP et UDP</option><option value="icmp">ICMP (ping)</option>
                </select>
            </Field>
            <Field label="Ports de destination" :error="form.errors.port_value">
                <div class="flex gap-2">
                    <select v-model="form.port_type" class="nm-input w-36 shrink-0">
                        <option value="any">Tous</option><option value="ports">Liste</option><option value="group">Groupe</option>
                    </select>
                    <input v-if="form.port_type === 'ports'" v-model="form.port_value" class="nm-input nm-mono" placeholder="80,443,8000-8100" />
                    <select v-else-if="form.port_type === 'group'" v-model="form.port_value" class="nm-input">
                        <option value="">— Choisir —</option>
                        <option v-for="g in portGroups" :key="g.id" :value="String(g.id)">{{ g.name }} ({{ g.ports }})</option>
                    </select>
                </div>
            </Field>
            <Field label="Commentaire" class="sm:col-span-2" :error="form.errors.comment"><input v-model="form.comment" class="nm-input" maxlength="120" /></Field>
            <div class="sm:col-span-2"><Toggle v-model="form.enabled" label="Règle active" /></div>
            <p v-if="(form.scope === 'zones' ? form.dst_zone_id === gateway?.id : form.chain === 'input') && form.action !== 'accept'" class="text-xs text-warn sm:col-span-2">
                Règle vers le routeur : netManager ajoute automatiquement une règle protégée qui garde son propre accès d'administration.
            </p>
            <p v-if="form.scope === 'interfaces' && interfaces.find((i) => i.name === form.in_interface || i.name === form.out_interface)?.physical" class="text-xs text-muted sm:col-span-2">
                Port physique : la règle ne s'applique qu'au trafic routé par ce port (un port membre d'un bridge passe par son VLAN).
            </p>
        </form>
        <template #footer>
            <Button @click="ruleModal = false">Annuler</Button>
            <Button type="submit" form="rule-form" variant="primary" :loading="form.processing">Enregistrer</Button>
        </template>
    </Modal>

    <!-- case de la matrice : politique d'une paire de zones -->
    <Modal :open="!!pair" :title="pair ? `${pair.src.name} → ${pair.dst.name}` : ''" width="max-w-2xl" @close="pair = null">
        <div v-if="pair" class="space-y-5">
            <div class="flex items-center justify-center gap-3 text-sm">
                <span class="rounded-lg px-3 py-1.5 font-semibold text-white" :style="{ background: pair.src.color }">{{ pair.src.name }}</span>
                <ArrowRight class="size-5 text-muted" />
                <span class="rounded-lg px-3 py-1.5 font-semibold text-white" :style="{ background: pair.dst.color }">{{ pair.dst.name }}</span>
            </div>
            <div>
                <div class="nm-label">Politique par défaut</div>
                <div class="grid gap-2 sm:grid-cols-4">
                    <button v-for="(p, k) in POLICIES" :key="k" type="button" :disabled="!canOperate || pairLocked"
                        :class="['rounded-lg border p-3 text-left transition', pairPolicy === k ? 'border-primary ring-2 ring-primary/40' : 'border-line hover:border-primary/60', p.cell]"
                        @click="clickPolicy(k)">
                        <div class="text-sm font-semibold">{{ p.label }}</div>
                        <div class="mt-1 text-xs opacity-80">{{ p.hint }}</div>
                    </button>
                </div>
                <p v-if="pairLocked" class="mt-2 flex items-center gap-1 text-xs text-warn"><Lock class="size-3.5" /> Politique verrouillée.</p>
                <div v-if="pairPolicy === 'limited' && !svcEdit" class="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
                    <span class="text-muted">Services autorisés :</span>
                    <span v-for="n in serviceNames(policyOf(pair.src, pair.dst))" :key="n" class="rounded-md bg-yellow-400/15 px-1.5 py-0.5 font-medium text-yellow-500">{{ n }}</span>
                    <button v-if="canOperate && !pairLocked" type="button" class="text-primary hover:underline" @click="clickPolicy('limited')">Modifier</button>
                </div>
                <p v-if="pairPolicy === 'drop' && pair.dst.kind === 'gateway' && !svcEdit" class="mt-2 text-xs text-warn">
                    Tout est bloqué vers le routeur depuis cette zone, y compris DNS et DHCP.
                    <button v-if="canOperate && !pairLocked" type="button" class="text-primary hover:underline" @click="svcEdit = { ids: essentialIds(), proposeDrop: false }">Laisser passer des services essentiels</button>
                </p>

                <!-- choix des services -->
                <div v-if="svcEdit" class="mt-3 space-y-3 rounded-lg border border-yellow-400/40 bg-yellow-400/5 p-3">
                    <p class="text-sm font-medium">
                        {{ svcEdit.proposeDrop ? 'Bloquer l\'accès au routeur, mais laisser passer au minimum :' : 'Services à laisser passer (tout le reste est bloqué) :' }}
                    </p>
                    <p v-if="pair.dst.kind === 'gateway'" class="text-xs text-muted">
                        Les services essentiels (DNS, DHCP, NTP, Ping) sont présélectionnés : sans eux, les appareils de la zone n'obtiennent plus d'adresse ni de résolution de noms
                        si le routeur rend ces services. L'accès de netManager reste protégé.
                    </p>
                    <input v-model="svcSearch" class="nm-input" placeholder="Rechercher un service (nom, port)…" />
                    <div class="flex max-h-56 flex-wrap gap-1.5 overflow-y-auto">
                        <button v-for="g in svcList" :key="g.id" type="button" :title="`${svcLabel(g)}${g.description ? ' — ' + g.description : ''}`"
                            :class="['rounded-md border px-2 py-1 text-xs transition', svcEdit.ids.includes(g.id) ? 'border-yellow-500 bg-yellow-400/20 font-medium text-yellow-500' : 'border-line hover:border-yellow-500']"
                            @click="toggleSvc(g.id)">
                            {{ g.name }} <span class="nm-mono opacity-60">{{ svcLabel(g) }}</span>
                        </button>
                        <span v-if="!svcList.length" class="text-xs text-muted">Aucun service trouvé.</span>
                    </div>
                    <div class="flex flex-wrap items-center gap-2">
                        <button type="button" class="text-xs text-primary hover:underline" @click="pair = null; tab = 'groups'">Ajouter / modifier des services</button>
                        <div class="flex-1" />
                        <Button size="sm" @click="svcEdit = null">Annuler</Button>
                        <Button v-if="svcEdit.proposeDrop" size="sm" @click="setPolicy('drop')">Tout bloquer quand même</Button>
                        <Button size="sm" variant="primary" :disabled="!svcEdit.ids.length" @click="setPolicy('limited', svcEdit.ids)">
                            {{ svcEdit.ids.length ? `Autoriser ${svcEdit.ids.length} service${svcEdit.ids.length > 1 ? 's' : ''}, bloquer le reste` : 'Choisir au moins un service' }}
                        </Button>
                    </div>
                </div>
            </div>
            <div>
                <div class="mb-2 flex items-center">
                    <span class="nm-label mb-0">Règles spécifiques (évaluées avant la politique)</span>
                    <div class="flex-1" />
                    <Button v-if="canOperate" size="sm" :icon="Plus" @click="addPairRule">Ajouter une règle</Button>
                </div>
                <ul class="divide-y divide-line rounded-lg border border-line text-sm">
                    <li v-for="r in pairRules(pair.src, pair.dst)" :key="r.id" :class="['flex items-center gap-2 px-3 py-2', !r.enabled && 'opacity-55']">
                        <Badge :tone="ACTIONS[r.action][0]">{{ ACTIONS[r.action][1] }}</Badge>
                        <span class="text-xs">{{ proto(r) }}</span>
                        <span class="nm-mono text-xs text-muted">{{ side(r, 'src') }} → {{ side(r, 'dst') }}</span>
                        <span class="min-w-0 flex-1 truncate text-xs text-muted" :title="r.comment">{{ r.comment }}</span>
                        <Lock v-if="r.locked" class="size-3.5 text-warn" />
                        <Button v-else-if="canOperate" size="sm" variant="ghost" :icon="Pencil" @click="editPairRule(r)" />
                    </li>
                    <li v-if="!pairRules(pair.src, pair.dst).length" class="px-3 py-2 text-xs text-muted">
                        Aucune règle : seule la politique par défaut s'applique. Exemple : « Bloqué » + une règle « Autoriser HTTPS vers le serveur ».
                    </li>
                </ul>
            </div>
        </div>
        <template #footer><Button @click="pair = null">Fermer</Button></template>
    </Modal>

    <!-- zone -->
    <Modal :open="zoneModal" :title="zoneEditing ? `Zone « ${zoneEditing.name} »` : 'Nouvelle zone'" width="max-w-2xl" @close="zoneModal = false">
        <form id="zone-form" class="space-y-4" @submit.prevent="saveZone">
            <Field label="Nom" :error="zf.errors.name"><input v-model="zf.name" class="nm-input" required maxlength="64" placeholder="Élèves, Invités, Internet…" /></Field>
            <Field label="Couleur">
                <div class="flex flex-wrap gap-2">
                    <button v-for="c in ZONE_COLORS" :key="c" type="button" :class="['size-7 rounded-full ring-offset-2 ring-offset-surface', zf.color === c && 'ring-2 ring-fg']"
                        :style="{ background: c }" :title="c" @click="zf.color = c" />
                </div>
            </Field>
            <Field label="Interfaces de la zone" hint="VLAN, bridge ou port du routeur ; une interface n'appartient qu'à une zone" :error="zf.errors.interfaces">
                <div class="flex flex-wrap gap-1.5">
                    <button v-for="i in interfaces" :key="i.name" type="button"
                        :disabled="ifaceZone[i.name] && ifaceZone[i.name].id !== zoneEditing?.id"
                        :title="ifaceZone[i.name] && ifaceZone[i.name].id !== zoneEditing?.id ? `Déjà dans la zone ${ifaceZone[i.name].name}` : i.type"
                        :class="['nm-mono rounded-md border px-2 py-1 text-xs transition disabled:cursor-not-allowed disabled:opacity-40',
                                 zf.interfaces.includes(i.name) ? 'border-transparent text-white' : 'border-line hover:border-primary']"
                        :style="zf.interfaces.includes(i.name) ? { background: zf.color } : {}" @click="toggleIface(i.name)">
                        {{ i.name }}<span v-if="i.comment" class="opacity-70"> · {{ i.comment }}</span>
                    </button>
                </div>
            </Field>
            <p class="text-xs text-muted">Un port membre d'un bridge est vu par le pare-feu à travers son bridge ou son VLAN : choisissez plutôt ceux-ci.</p>
        </form>
        <template #footer>
            <Button @click="zoneModal = false">Annuler</Button>
            <Button type="submit" form="zone-form" variant="primary" :loading="zf.processing">Enregistrer</Button>
        </template>
    </Modal>

    <Modal :open="agModal" :title="agEditing ? `Groupe « ${agEditing.name} »` : 'Nouveau groupe d\'adresses'" @close="agModal = false">
        <form id="ag-form" class="space-y-4" @submit.prevent="saveAg">
            <Field label="Nom" :error="ag.errors.name"><input v-model="ag.name" class="nm-input" required /></Field>
            <Field label="Adresses" hint="Une par ligne : IP, réseau (192.168.10.0/24) ou plage (10.0.0.10-10.0.0.20)" :error="ag.errors.addresses">
                <textarea v-model="ag.addresses" rows="6" class="nm-input nm-mono" />
            </Field>
            <Field label="Description"><input v-model="ag.description" class="nm-input" /></Field>
        </form>
        <template #footer>
            <Button @click="agModal = false">Annuler</Button>
            <Button type="submit" form="ag-form" variant="primary" :loading="ag.processing">Enregistrer</Button>
        </template>
    </Modal>

    <Modal :open="pgModal" :title="pgEditing ? `Groupe « ${pgEditing.name} »` : 'Nouveau service (groupe de ports)'" @close="pgModal = false">
        <form id="pg-form" class="space-y-4" @submit.prevent="savePg">
            <Field label="Nom" :error="pg.errors.name"><input v-model="pg.name" class="nm-input" required /></Field>
            <Field label="Protocole">
                <select v-model="pg.protocol" class="nm-input"><option value="tcp">TCP</option><option value="udp">UDP</option><option value="tcp-udp">TCP et UDP</option><option value="icmp">ICMP (ping)</option></select>
            </Field>
            <Field v-if="pg.protocol !== 'icmp'" label="Ports" hint="Séparés par des virgules : 80,443,8000-8100" :error="pg.errors.ports"><input v-model="pg.ports" class="nm-input nm-mono" required /></Field>
            <Field label="Description"><input v-model="pg.description" class="nm-input" /></Field>
        </form>
        <template #footer>
            <Button @click="pgModal = false">Annuler</Button>
            <Button type="submit" form="pg-form" variant="primary" :loading="pg.processing">Enregistrer</Button>
        </template>
    </Modal>
    <ClientDrawer :client-key="clientMac" @close="clientMac = null" />
</template>
