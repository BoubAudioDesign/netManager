<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue';
import { Head, Link, router as inertia, usePage } from '@inertiajs/vue3';
import { AlertTriangle, BookmarkPlus, CheckCircle2, Eye, Gauge, Globe, Network, Plus, RefreshCw, Route, Router, Search, Server, Trash2 } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Badge from '../../Components/ui/Badge.vue';
import Button from '../../Components/ui/Button.vue';
import StatusDot from '../../Components/ui/StatusDot.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import Tabs from '../../Components/ui/Tabs.vue';
import Toggle from '../../Components/ui/Toggle.vue';
import Modal from '../../Components/ui/Modal.vue';
import Field from '../../Components/ui/Field.vue';
import ChangeList from '../../Components/ChangeList.vue';
import ClientDrawer from '../../Components/ClientDrawer.vue';
import QosPanel from '../../Components/QosPanel.vue';
import SectionRow from '../../Components/ui/SectionRow.vue';
import { useCollapse } from '../../lib/useCollapse';
import { useSort } from '../../lib/useSort';
import { useAutoRefresh } from '../../lib/useAutoRefresh';
import { runJob, useJobFlow } from '../../lib/useJobFlow';
import { http } from '../../lib/api';
import { ago, bps, portNum, portTitle, rosUptime, uptime } from '../../lib/format';
import { DETECT_STATES, internetInfo } from '../../lib/internet';

const props = defineProps({
    routers: { type: Array, default: () => [] },
    router: Object,
    interfaces: { type: Array, default: () => [] },
    addresses: { type: Array, default: null }, // null : pas encore lues (collecte à venir)
    routes: { type: Object, default: null }, // { items, total, truncated }
    vlanInterfaces: { type: [Object, Array], default: () => ({}) },
    leases: { type: Object, default: null }, // { items, total, truncated } ; null : pas de serveur DHCP lu
    dhcpServers: { type: Array, default: () => [] },
    leaseNames: { type: [Object, Array], default: () => ({}) }, // MAC → nom de l'appareil
    reserve: { type: String, default: null }, // MAC à réserver (lien depuis la fiche d'un client)
    // liaisons Internet : { supported, detect, list, links, states, interface_lists } ; null : pas encore lues
    internet: { type: Object, default: null },
    // bande passante (décision 0013) : { capacity, parent, policies, orphans, other_simple, tree, options } ; null : pas lue
    qos: { type: Object, default: null },
    qosNew: { type: String, default: null }, // « type:cible » : nouvelle politique préremplie
});
const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));

// ---- onglets (mémorisés dans l'URL : ?tab=routes)
const TABS = ['interfaces', 'addresses', 'routes', 'leases', 'qos'];
const query = new URLSearchParams(window.location.search);
const tab = ref(query.get('new') ? 'qos' : TABS.includes(query.get('tab')) ? query.get('tab') : 'interfaces');
watch(tab, (t) => {
    const url = new URL(window.location.href);
    url.searchParams.set('tab', t);
    window.history.replaceState(window.history.state, '', url);
});
const routeItems = computed(() => props.routes?.items || []);
const leaseItems = computed(() => props.leases?.items || []);
// interfaces actives, et liaisons Internet même sans lien (liaison de secours débranchée…)
const activeIfaces = computed(() => props.interfaces.filter((x) => x.oper_up || !x.physical || x.internet));
const tabs = computed(() => [
    { key: 'interfaces', label: 'Interfaces', count: activeIfaces.value.length },
    { key: 'addresses', label: 'Adresses IP', count: props.addresses?.length ?? 0 },
    { key: 'routes', label: 'Routes', count: routeItems.value.length },
    ...(props.leases ? [{ key: 'leases', label: 'Baux DHCP', count: leaseItems.value.length }] : []),
    ...(props.qos ? [{ key: 'qos', label: 'Bande passante', count: props.qos.policies.length }] : []),
]);
const qosEditing = ref(false);

function switchRouter(id) {
    inertia.get('/router', { device: id, tab: tab.value }, { preserveState: false });
}

// ---- relecture du routeur (collecte complète : interfaces, adresses, routes)
const reading = ref(false);
function readRouter() {
    reading.value = true;
    runJob(() => http.post(`/devices/${props.router.id}/sync`), {
        success: 'Routeur relu.', pending: () => (reading.value = false),
    });
}
useAutoRefresh(['router', 'interfaces', 'addresses', 'routes', 'vlanInterfaces', 'leases', 'dhcpServers', 'leaseNames', 'internet', 'qos'], { ms: 15000, paused: () => reading.value || editor.open || qosEditing.value || clientMac.value !== null });

// ---- interfaces : port physique affiché par son numéro, interface logique par son nom
const byName = computed(() => Object.fromEntries(props.interfaces.map((i) => [i.name, i])));
const ifaceLabel = (name) => {
    const i = name && byName.value[name];
    return i?.physical ? portNum(i) : name;
};
const ifaceTitle = (name) => {
    const i = name && byName.value[name];
    return i ? portTitle(i) : name;
};
const vlanOf = (name) => (name && props.vlanInterfaces[name]) || null;
const wan = computed(() => props.router?.facts?.wan_interface);

const ifSort = useSort(() => activeIfaces.value, 'router-interfaces', {
    internet: (i) => (i.internet ? (i.internet.mode === 'manual' ? 0 : 1) : 2),
});

// ---- liaisons Internet : liste WAN (manuelle) et détection automatique de RouterOS
const detect = computed(() => props.internet?.detect || null);
const wanList = computed(() => props.internet?.list || 'WAN');
// toutes les interfaces examinées : une interface interne classée « wan » perd l'accès à Internet
const detectBroad = computed(() => ['all', 'dynamic', 'static'].includes(detect.value?.detect_list));
const detectLists = computed(() => [...new Set(['all', ...(props.internet?.interface_lists || [])])].filter((n) => !['none', 'dynamic', 'static'].includes(n)));
const detectState = (name) => props.internet?.states?.[name] || null;
const detectForm = reactive({ enabled: false, detect_list: 'all' });
const linkForm = reactive({ interface: '', enabled: true });
function openDetect(enabled) {
    if (!canOperate.value || !props.internet?.supported) return;
    // reprise du réglage en place, sinon toutes les interfaces (garde-fou : confirmation renforcée)
    Object.assign(detectForm, { enabled, detect_list: detectLists.value.includes(detect.value?.detect_list) ? detect.value.detect_list : 'all' });
    Object.assign(editor, { open: true, kind: 'detect', mode: 'save', item: null });
    flow.reset();
}
function openLink(i, enabled) {
    if (!canOperate.value) return;
    Object.assign(linkForm, { interface: i.name, enabled });
    Object.assign(editor, { open: true, kind: 'link', mode: 'save', item: i });
    flow.reset();
}

// ---- adresses IP
const SOURCE_LABELS = {
    static: 'Statique', dhcp: 'Client DHCP', dynamic: 'Dynamique', connected: 'Connectée', vpn: 'VPN', bgp: 'BGP',
    ospf: 'OSPF', rip: 'RIP', modem: 'Modem', copy: 'Copie',
};
const sourceTone = (s) => (s === 'static' ? 'blue' : s === 'connected' ? 'gray' : 'amber');
const hostOf = (cidr) => String(cidr || '').split('/')[0];
const isMgmt = (a) => props.router && hostOf(a.address) === props.router.host;

const qAddr = ref('');
const addrRows = computed(() => {
    const q = qAddr.value.trim().toLowerCase();
    return (props.addresses || []).filter((a) => !q
        || [a.address, a.network, a.interface, a.comment, vlanOf(a.interface)?.name].some((v) => String(v || '').toLowerCase().includes(q)));
});
const addrSort = useSort(() => addrRows.value, 'router-addresses', {
    address: (a) => hostOf(a.address), interface: (a) => a.interface, source: (a) => SOURCE_LABELS[a.source],
    vlan: (a) => vlanOf(a.interface)?.vid, state: (a) => (a.disabled ? 2 : a.invalid ? 1 : 0),
});

// ---- routes
const qRoute = ref('');
const routeTable = ref('');
const routeSource = ref('');
const activeOnly = ref(false);
const tables = computed(() => [...new Set(routeItems.value.map((r) => r.table))].sort());
const sources = computed(() => [...new Set(routeItems.value.map((r) => r.source))].sort());
const routeRows = computed(() => {
    const q = qRoute.value.trim().toLowerCase();
    return routeItems.value.filter((r) => (!routeTable.value || r.table === routeTable.value)
        && (!routeSource.value || r.source === routeSource.value)
        && (!activeOnly.value || r.active)
        && (!q || [r.dst, r.gateway, r.interface, r.comment, r.pref_src].some((v) => String(v || '').toLowerCase().includes(q))));
});
const routeSort = useSort(() => routeRows.value, 'router-routes', {
    dst: (r) => hostOf(r.dst), prefix: (r) => Number(String(r.dst).split('/')[1] ?? 32), gateway: (r) => r.gateway,
    interface: (r) => r.interface, distance: (r) => r.distance, source: (r) => SOURCE_LABELS[r.source] || r.source,
    table: (r) => r.table, active: (r) => r.active,
});
const isDefault = (r) => r.dst === '0.0.0.0/0';

// ---- baux DHCP : sections par serveur (VLAN du serveur, réseau)
const clientMac = ref(null); // fiche détail du client d'un bail
const qLease = ref('');
const leaseServer = ref('');
const leaseType = ref('');
const leaseName = (l) => (l.mac && props.leaseNames[l.mac]) || l.host || null;
const serverOf = (name) => props.dhcpServers.find((s) => s.name === name) || null;
const serverLabel = (name) => {
    const s = serverOf(name);
    const v = s && vlanOf(s.interface);
    return [name, v ? `VLAN ${v.vid} · ${v.name}` : s?.interface, s?.addresses?.[0]].filter(Boolean).join(' — ');
};
const leaseRows = computed(() => {
    const q = qLease.value.trim().toLowerCase();
    return leaseItems.value.filter((l) => (!leaseServer.value || l.server === leaseServer.value)
        && (!leaseType.value || (leaseType.value === 'static') === !l.dynamic)
        && (!q || [l.address, l.active_address, l.mac, l.host, l.comment, leaseName(l)].some((v) => String(v || '').toLowerCase().includes(q))));
});
const leaseSort = useSort(() => leaseRows.value, 'router-leases', {
    address: (l) => l.address || l.active_address, name: (l) => leaseName(l), type: (l) => (l.dynamic ? 1 : 0),
    status: (l) => l.status, seen: (l) => l.last_seen,
});
const leaseFold = useCollapse('router-leases', { expandWhen: () => qLease.value.trim() || leaseServer.value });
const leaseSections = computed(() => {
    const groups = new Map();
    for (const l of leaseSort.rows.value) {
        const k = l.server || '';
        if (!groups.has(k)) groups.set(k, []);
        groups.get(k).push(l);
    }
    return [...groups.entries()].sort(([a], [b]) => (!a) - (!b) || a.localeCompare(b, 'fr', { numeric: true }))
        .map(([k, rows]) => ({ key: k || 'none', label: k ? serverLabel(k) : 'Sans serveur', color: (k && vlanOf(serverOf(k)?.interface)?.color) || null, rows }));
});
const LEASE_STATUS = { bound: 'Attribué', waiting: 'En attente', offered: 'Proposé', busy: 'Occupé', testing: 'Test', authorizing: 'Autorisation' };

// ---- écriture : ajout, modification, suppression (prévisualisées ; le routeur reste maître)
const ifaceNames = computed(() => props.interfaces.map((i) => i.name).sort(new Intl.Collator('fr', { numeric: true }).compare));
// adresse modifiable ici : ni dynamique (client DHCP, PPP), ni portée par un VLAN (gérée depuis la page VLAN)
const addrEditable = (a) => !a.dynamic && !vlanOf(a.interface);
const addrLock = (a) => (a.dynamic ? 'Adresse dynamique (client DHCP, PPP…) : non modifiable'
    : vlanOf(a.interface) ? 'Adresse du VLAN : à modifier depuis la page VLAN' : '');
const routeEditable = (r) => r.source === 'static';

const editor = reactive({ open: false, kind: 'address', mode: 'save', item: null }); // kind : address | route | lease | detect | link
const addrForm = reactive({ address: '', interface: '', comment: '', enabled: true });
const routeForm = reactive({ dst: '', gateway: '', distance: 1, table: 'main', comment: '', enabled: true });
const leaseForm = reactive({ mac: '', address: '', server: '', comment: '', enabled: true });
const flow = useJobFlow({
    forceable: true,
    forceWarning: "Cette modification peut couper l'accès au routeur, à Internet ou à netManager.",
    successMessage: 'Routeur modifié.',
    onApplied: () => (editor.open = false),
});

function openAddress(a = null, mode = 'save') {
    if (!canOperate.value || (a && !addrEditable(a))) return;
    Object.assign(addrForm, a ? { address: a.address, interface: a.interface || '', comment: a.comment || '', enabled: !a.disabled }
        : { address: '', interface: '', comment: '', enabled: true });
    Object.assign(editor, { open: true, kind: 'address', mode, item: a });
    flow.reset();
}
function openRoute(r = null, mode = 'save') {
    if (!canOperate.value || (r && !routeEditable(r))) return;
    Object.assign(routeForm, r ? { dst: r.dst, gateway: r.gateway || '', distance: r.distance ?? 1, table: r.table || 'main', comment: r.comment || '', enabled: !r.disabled }
        : { dst: '', gateway: '', distance: 1, table: 'main', comment: '', enabled: true });
    Object.assign(editor, { open: true, kind: 'route', mode, item: r });
    flow.reset();
}
// bail : un bail dynamique est « réservé » (rendu statique), un bail statique modifié
function openLease(l = null, mode = 'save', mac = null) {
    if (!canOperate.value) return;
    Object.assign(leaseForm, l ? { mac: l.mac || '', address: l.address || l.active_address || '', server: l.server || '', comment: l.comment || (l.dynamic ? leaseName(l) || '' : ''), enabled: !l.disabled }
        : { mac: mac || '', address: '', server: '', comment: mac ? props.leaseNames[mac] || '' : '', enabled: true });
    Object.assign(editor, { open: true, kind: 'lease', mode, item: l });
    flow.reset();
}
onMounted(() => {
    if (!props.reserve || !props.leases) return;
    const mac = props.reserve.toUpperCase();
    tab.value = 'leases';
    const url = new URL(window.location.href); // une seule ouverture : pas de nouvelle fenêtre au rechargement
    url.searchParams.delete('reserve');
    window.history.replaceState(window.history.state, '', url);
    const found = leaseItems.value.filter((l) => l.mac === mac);
    openLease(found.find((l) => l.dynamic) || found[0] || null, 'save', mac);
});
const editorTitle = computed(() => {
    const it = editor.item;
    if (editor.kind === 'lease') {
        if (editor.mode === 'remove') return `Supprimer le bail de ${it?.mac}`;
        return !it ? 'Nouveau bail statique' : it.dynamic ? `Réserver l'adresse de ${leaseName(it) || it.mac}` : `Bail statique de ${leaseName(it) || it.mac}`;
    }
    if (editor.kind === 'detect') return detectForm.enabled ? 'Activer la détection Internet automatique' : 'Désactiver la détection Internet automatique';
    if (editor.kind === 'link') return linkForm.enabled ? `Définir ${ifaceLabel(it?.name)} comme liaison Internet` : `Retirer la liaison Internet ${ifaceLabel(it?.name)}`;
    if (editor.kind === 'address') return editor.mode === 'remove' ? `Supprimer l'adresse ${it?.address}` : it ? `Adresse ${it.address}` : 'Nouvelle adresse IP';
    return editor.mode === 'remove' ? `Supprimer la route ${it?.dst}` : it ? `Route ${it.dst}` : 'Nouvelle route statique';
});
function previewEditor() {
    if (editor.kind === 'detect' || editor.kind === 'link') {
        const url = `/router/${props.router.id}/internet/${editor.kind === 'detect' ? 'detect' : 'links'}`;
        const form = editor.kind === 'detect' ? detectForm : linkForm;
        flow.preview((dry, forced) => http.post(url, { ...form, dry_run: dry, force: forced }));
        return;
    }
    const kinds = { address: ['addresses', addrForm, (x) => x.address], route: ['routes', routeForm, (x) => x.dst], lease: ['leases', leaseForm, (x) => x.mac] };
    const [path, form, key] = kinds[editor.kind];
    const base = `/router/${props.router.id}/${path}`;
    const it = editor.item;
    const target = it ? { id: it.id, match: key(it) } : {};
    flow.preview((dry, forced) => (editor.mode === 'remove'
        ? http.post(`${base}/remove`, { ...target, dry_run: dry, force: forced })
        : http.post(base, { ...form, ...target, dry_run: dry, force: forced })));
}
watch([addrForm, routeForm, leaseForm, detectForm], () => { if (flow.state.value === 'preview' || flow.state.value === 'error') flow.reset(); });
</script>

<template>
    <Head title="Routeur" />
    <Card v-if="!router"><EmptyState :icon="Router" title="Aucun routeur" text="Ajoutez le routeur principal dans Équipements." /></Card>
    <div v-else class="space-y-5">
        <Card>
            <div class="flex flex-wrap items-center gap-4">
                <span class="grid size-12 place-items-center rounded-lg bg-primary-soft text-primary"><Router class="size-6" /></span>
                <div class="flex-1">
                    <div class="flex flex-wrap items-center gap-2">
                        <select v-if="routers.length > 1" class="nm-input w-auto font-semibold" :value="router.id" @change="switchRouter($event.target.value)">
                            <option v-for="r in routers" :key="r.id" :value="r.id">{{ r.name }} ({{ r.host }})</option>
                        </select>
                        <Link v-else :href="`/devices/${router.id}`" class="text-lg font-semibold hover:text-primary">{{ router.name }}</Link>
                    </div>
                    <div class="flex flex-wrap items-center gap-x-4 text-sm text-muted">
                        <StatusDot :status="router.status" label />
                        <span>{{ router.model }}</span><span>RouterOS {{ router.os_version }}</span><span>Uptime {{ uptime(router.uptime_seconds) }}</span>
                        <span v-if="wan">WAN : <b class="text-fg">{{ ifaceLabel(wan) }}</b></span>
                        <span v-if="router.last_sync_at" :title="'Adresses et routes lues à la dernière collecte du routeur'">Lu {{ ago(router.last_sync_at) }}</span>
                    </div>
                </div>
                <Button v-if="canOperate" :icon="RefreshCw" :loading="reading" @click="readRouter">Relire le routeur</Button>
            </div>
        </Card>

        <Card flush>
            <div class="px-4 pt-2"><Tabs v-model="tab" :tabs="tabs" /></div>

            <!-- ============================================================ interfaces -->
            <template v-if="tab === 'interfaces'">
                <!-- liaisons Internet : liste WAN du routeur ; détection automatique de RouterOS -->
                <div v-if="internet" class="flex flex-wrap items-center gap-x-4 gap-y-2 p-3">
                    <span class="flex items-center gap-1.5 text-sm font-medium"><Globe class="size-4 text-primary" /> Liaisons Internet</span>
                    <span v-if="!internet.links.length" class="text-sm text-muted">aucune (liste {{ wanList }} vide)</span>
                    <span v-for="l in internet.links" :key="l.interface" class="inline-flex items-center gap-1 text-sm" :title="internetInfo(l)">
                        <span class="nm-mono">{{ ifaceLabel(l.interface) }}</span>
                        <Badge :tone="l.mode === 'auto' ? 'amber' : 'blue'">{{ l.mode === 'auto' ? 'Auto' : 'Manuel' }}</Badge>
                    </span>
                    <div class="flex-1" />
                    <span v-if="!internet.supported" class="text-xs text-muted" title="RouterOS 6.44 ou plus requis">Détection automatique non disponible</span>
                    <template v-else>
                        <AlertTriangle v-if="detect?.enabled && detectBroad" class="size-4 text-warn"
                            title="La détection examine toutes les interfaces : une interface interne classée « wan » est ajoutée à la liste WAN et ses clients perdent l'accès à Internet." />
                        <span :title="detect?.enabled ? `Interfaces examinées : ${detect.detect_list} ; ajoutées à la liste ${detect.wan_list}` : 'Liaisons Internet définies à la main uniquement'">
                            <Toggle :model-value="!!detect?.enabled" :disabled="!canOperate" label="Détection automatique" @update:model-value="openDetect" />
                        </span>
                    </template>
                </div>
                <div class="overflow-x-auto">
                    <table class="nm-table">
                        <thead><tr><SortTh :sort="ifSort" k="name">Interface</SortTh><SortTh :sort="ifSort" k="type">Type</SortTh>
                            <SortTh :sort="ifSort" k="oper_up">État</SortTh><SortTh v-if="internet" :sort="ifSort" k="internet">Internet</SortTh>
                            <SortTh :sort="ifSort" k="rx_bps" align="right">↓</SortTh>
                            <SortTh :sort="ifSort" k="tx_bps" align="right">↑</SortTh><th v-if="internet && canOperate" /></tr></thead>
                        <tbody>
                            <tr v-for="i in ifSort.rows.value" :key="i.id">
                                <td class="nm-mono" :title="portTitle(i)">{{ i.physical ? portNum(i) : i.name }}
                                    <Badge v-if="wan === i.name" tone="blue" title="Interface de la route par défaut">WAN</Badge></td>
                                <td>{{ i.type }}</td>
                                <td><Badge :tone="i.oper_up ? 'green' : 'gray'">{{ i.oper_up ? 'Actif' : 'Inactif' }}</Badge></td>
                                <td v-if="internet">
                                    <span v-if="i.internet" class="inline-flex items-center gap-1" :title="internetInfo(i.internet)">
                                        <Globe :class="['size-3.5', i.internet.mode === 'auto' ? 'text-warn' : 'text-primary']" />
                                        <Badge :tone="i.internet.mode === 'auto' ? 'amber' : 'blue'">{{ i.internet.mode === 'auto' ? 'Auto' : 'Manuel' }}</Badge>
                                    </span>
                                    <span v-else-if="detectState(i.name)?.state" class="text-xs text-muted" title="Classement de la détection automatique">
                                        {{ DETECT_STATES[detectState(i.name).state] || detectState(i.name).state }}</span>
                                </td>
                                <td class="text-right tabular-nums">{{ bps(i.rx_bps) }}</td>
                                <td class="text-right tabular-nums">{{ bps(i.tx_bps) }}</td>
                                <td v-if="internet && canOperate" class="whitespace-nowrap text-right">
                                    <button v-if="qos && i.name !== wan" type="button" class="rounded p-1 text-muted hover:bg-hover hover:text-primary"
                                        title="Limiter / prioriser cette interface" @click="inertia.get('/router', { device: router.id, tab: 'qos', new: `interface:${i.name}` }, { preserveState: false })"><Gauge class="size-4" /></button>
                                    <button v-if="!i.internet" type="button" class="rounded p-1 text-muted hover:bg-hover hover:text-primary"
                                        title="Définir comme liaison Internet (manuelle)" @click="openLink(i, true)"><Globe class="size-4" /></button>
                                    <button v-else-if="i.internet.mode === 'manual'" type="button" class="rounded p-1 text-muted hover:bg-hover hover:text-bad"
                                        title="Retirer la liaison Internet" @click="openLink(i, false)"><Trash2 class="size-4" /></button>
                                    <span v-else class="px-1 text-xs text-muted" title="Ajoutée par la détection automatique : désactiver la détection ou limiter les interfaces examinées">auto</span>
                                </td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </template>

            <!-- ============================================================ adresses IP -->
            <template v-else-if="tab === 'addresses'">
                <EmptyState v-if="addresses === null" :icon="Network" title="Adresses pas encore lues"
                    text="Les adresses IP sont lues sur le routeur à chaque collecte. Relisez le routeur pour les afficher." />
                <template v-else>
                    <div class="flex flex-wrap items-center gap-2 p-3">
                        <div class="relative">
                            <Search class="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted" />
                            <input v-model="qAddr" class="nm-input w-72 pl-8" placeholder="Adresse, réseau, interface, commentaire, VLAN…" />
                        </div>
                        <div class="flex-1" />
                        <Button v-if="canOperate" :icon="Plus" @click="openAddress()">Ajouter une adresse</Button>
                    </div>
                    <div class="overflow-x-auto">
                        <table v-if="addrRows.length" class="nm-table">
                            <thead><tr>
                                <SortTh :sort="addrSort" k="address">Adresse</SortTh><SortTh :sort="addrSort" k="network">Réseau</SortTh>
                                <SortTh :sort="addrSort" k="interface">Interface</SortTh><SortTh :sort="addrSort" k="vlan">VLAN</SortTh>
                                <SortTh :sort="addrSort" k="source">Origine</SortTh><SortTh :sort="addrSort" k="comment">Commentaire</SortTh>
                                <SortTh :sort="addrSort" k="state">État</SortTh><th v-if="canOperate" />
                            </tr></thead>
                            <tbody>
                                <tr v-for="a in addrSort.rows.value" :key="a.id || a.address" :title="canOperate ? addrLock(a) : ''"
                                    :class="[(a.disabled || a.invalid) && 'opacity-55', canOperate && addrEditable(a) && 'cursor-pointer']" @click="openAddress(a)">
                                    <td class="nm-mono">
                                        {{ a.address }}
                                        <Badge v-if="isMgmt(a)" tone="blue" title="Adresse par laquelle netManager joint ce routeur">Accès netManager</Badge>
                                    </td>
                                    <td class="nm-mono text-muted">{{ a.network || '—' }}</td>
                                    <td class="nm-mono" :title="ifaceTitle(a.interface)">
                                        {{ ifaceLabel(a.interface) || '—' }} <Badge v-if="wan && a.interface === wan" tone="blue">WAN</Badge>
                                    </td>
                                    <td>
                                        <Link v-if="vlanOf(a.interface)" href="/vlans" @click.stop class="inline-flex items-center gap-1.5 hover:text-primary"
                                            title="Adresse gérée depuis la page VLAN (réseau du VLAN)">
                                            <span class="size-2.5 rounded-full" :style="{ background: vlanOf(a.interface).color || 'var(--color-line)' }" />
                                            {{ vlanOf(a.interface).vid }} · {{ vlanOf(a.interface).name }}
                                        </Link>
                                        <span v-else class="text-muted">—</span>
                                    </td>
                                    <td><Badge :tone="sourceTone(a.source)">{{ SOURCE_LABELS[a.source] || a.source }}</Badge></td>
                                    <td class="text-muted">{{ a.comment || '' }}</td>
                                    <td>
                                        <Badge v-if="a.disabled" tone="gray">Désactivée</Badge>
                                        <Badge v-else-if="a.invalid" tone="red" title="Interface absente ou adresse en conflit">Invalide</Badge>
                                        <Badge v-else tone="green">Active</Badge>
                                    </td>
                                    <td v-if="canOperate" class="text-right">
                                        <button v-if="addrEditable(a)" type="button" class="rounded p-1 text-muted hover:bg-hover hover:text-bad"
                                            title="Supprimer l'adresse" @click.stop="openAddress(a, 'remove')"><Trash2 class="size-4" /></button>
                                    </td>
                                </tr>
                            </tbody>
                        </table>
                        <EmptyState v-else :icon="Network" title="Aucune adresse" text="Aucune adresse IP ne correspond à la recherche." />
                    </div>
                </template>
            </template>

            <!-- ============================================================ routes -->
            <template v-else-if="tab === 'routes'">
                <EmptyState v-if="routes === null" :icon="Route" title="Routes pas encore lues"
                    text="La table de routage est lue sur le routeur à chaque collecte. Relisez le routeur pour l'afficher." />
                <template v-else>
                    <div class="flex flex-wrap items-center gap-2 p-3">
                        <div class="relative">
                            <Search class="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted" />
                            <input v-model="qRoute" class="nm-input w-72 pl-8" placeholder="Destination, passerelle, interface, commentaire…" />
                        </div>
                        <select v-if="tables.length > 1" v-model="routeTable" class="nm-input w-auto">
                            <option value="">Toutes les tables</option>
                            <option v-for="t in tables" :key="t" :value="t">Table {{ t }}</option>
                        </select>
                        <select v-model="routeSource" class="nm-input w-auto">
                            <option value="">Toutes les origines</option>
                            <option v-for="s in sources" :key="s" :value="s">{{ SOURCE_LABELS[s] || s }}</option>
                        </select>
                        <div class="flex-1" />
                        <span v-if="routes.truncated" class="text-xs text-warn">{{ routeItems.length }} routes affichées sur {{ routes.total }}</span>
                        <Toggle v-model="activeOnly" label="Actives uniquement" />
                        <Button v-if="canOperate" :icon="Plus" @click="openRoute()">Ajouter une route</Button>
                    </div>
                    <div class="overflow-x-auto">
                        <table v-if="routeRows.length" class="nm-table">
                            <thead><tr>
                                <SortTh :sort="routeSort" k="dst">Destination</SortTh><SortTh :sort="routeSort" k="gateway">Passerelle</SortTh>
                                <SortTh :sort="routeSort" k="interface">Interface</SortTh><SortTh :sort="routeSort" k="distance" align="right">Distance</SortTh>
                                <SortTh v-if="tables.length > 1" :sort="routeSort" k="table">Table</SortTh>
                                <SortTh :sort="routeSort" k="source">Origine</SortTh><SortTh :sort="routeSort" k="comment">Commentaire</SortTh>
                                <SortTh :sort="routeSort" k="active">État</SortTh><th v-if="canOperate" />
                            </tr></thead>
                            <tbody>
                                <tr v-for="r in routeSort.rows.value" :key="r.id || `${r.table}-${r.dst}-${r.gateway}`"
                                    :title="canOperate && !routeEditable(r) ? 'Route non statique (connectée, DHCP, VPN…) : non modifiable' : ''"
                                    :class="[!r.active && 'opacity-55', canOperate && routeEditable(r) && 'cursor-pointer']" @click="openRoute(r)">
                                    <td class="nm-mono">{{ r.dst }} <Badge v-if="isDefault(r)" tone="blue" title="Route par défaut (accès Internet)">Par défaut</Badge></td>
                                    <td class="nm-mono">{{ r.blackhole ? 'blackhole' : (r.gateway ? ifaceLabel(r.gateway) : '—') }}</td>
                                    <td class="nm-mono" :title="ifaceTitle(r.interface)">{{ ifaceLabel(r.interface) || '—' }}</td>
                                    <td class="text-right tabular-nums">{{ r.distance ?? '—' }}</td>
                                    <td v-if="tables.length > 1">{{ r.table }}</td>
                                    <td><Badge :tone="sourceTone(r.source)">{{ SOURCE_LABELS[r.source] || r.source }}</Badge></td>
                                    <td class="text-muted">{{ r.comment || '' }}</td>
                                    <td>
                                        <Badge v-if="r.disabled" tone="gray">Désactivée</Badge>
                                        <Badge v-else-if="r.active" tone="green">Active</Badge>
                                        <Badge v-else tone="amber" title="Passerelle injoignable ou route moins prioritaire (distance plus grande)">Inactive</Badge>
                                    </td>
                                    <td v-if="canOperate" class="text-right">
                                        <button v-if="routeEditable(r)" type="button" class="rounded p-1 text-muted hover:bg-hover hover:text-bad"
                                            title="Supprimer la route" @click.stop="openRoute(r, 'remove')"><Trash2 class="size-4" /></button>
                                    </td>
                                </tr>
                            </tbody>
                        </table>
                        <EmptyState v-else :icon="Route" title="Aucune route" text="Aucune route ne correspond aux filtres." />
                    </div>
                </template>
            </template>
            <!-- ============================================================ baux DHCP -->
            <template v-else-if="tab === 'leases'">
                <div class="flex flex-wrap items-center gap-2 p-3">
                    <div class="relative">
                        <Search class="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted" />
                        <input v-model="qLease" class="nm-input w-72 pl-8" placeholder="Adresse, MAC, nom, commentaire…" />
                    </div>
                    <select v-model="leaseServer" class="nm-input w-auto">
                        <option value="">Tous les serveurs</option>
                        <option v-for="s in dhcpServers" :key="s.name" :value="s.name">{{ serverLabel(s.name) }}</option>
                    </select>
                    <select v-model="leaseType" class="nm-input w-auto">
                        <option value="">Statiques et dynamiques</option>
                        <option value="static">Statiques (réservés)</option>
                        <option value="dynamic">Dynamiques</option>
                    </select>
                    <div class="flex-1" />
                    <span v-if="leases.truncated" class="text-xs text-warn">{{ leaseItems.length }} baux affichés sur {{ leases.total }}</span>
                    <Button v-if="canOperate && dhcpServers.length" :icon="Plus" @click="openLease()">Ajouter un bail statique</Button>
                </div>
                <div class="overflow-x-auto">
                    <table v-if="leaseRows.length" class="nm-table">
                        <thead><tr>
                            <SortTh :sort="leaseSort" k="address">Adresse</SortTh><SortTh :sort="leaseSort" k="mac">MAC</SortTh>
                            <SortTh :sort="leaseSort" k="name">Appareil</SortTh><SortTh :sort="leaseSort" k="type">Type</SortTh>
                            <SortTh :sort="leaseSort" k="status">État</SortTh><SortTh :sort="leaseSort" k="seen">Vu il y a</SortTh>
                            <SortTh :sort="leaseSort" k="comment">Commentaire</SortTh><th v-if="canOperate" />
                        </tr></thead>
                        <tbody v-for="sec in leaseSections" :key="sec.key">
                            <SectionRow :colspan="canOperate ? 8 : 7" :label="sec.label" :count="sec.rows.length" :color="sec.color"
                                :collapsed="leaseFold.isCollapsed(sec.key)" @toggle="leaseFold.toggle(sec.key)" @toggle-all="leaseFold.toggleAll(leaseSections.map((x) => x.key))" />
                            <tr v-for="l in (leaseFold.isCollapsed(sec.key) ? [] : sec.rows)" :key="l.id || `${l.server}-${l.mac}`"
                                :class="[(l.disabled || l.status !== 'bound') && 'opacity-55', canOperate && !l.dynamic && 'cursor-pointer']"
                                :title="canOperate && !l.dynamic ? 'Modifier le bail statique' : ''" @click="!l.dynamic && openLease(l)">
                                <td class="nm-mono">{{ l.address || l.active_address || '—' }}</td>
                                <td class="nm-mono text-muted">{{ l.mac || '—' }}</td>
                                <td>
                                    <button v-if="l.mac" type="button" class="hover:text-primary" title="Fiche du client" @click.stop="clientMac = l.mac">
                                        {{ leaseName(l) || 'Inconnu' }}
                                    </button>
                                </td>
                                <td><Badge :tone="l.dynamic ? 'gray' : 'blue'">{{ l.dynamic ? 'Dynamique' : 'Statique' }}</Badge>
                                    <Badge v-if="l.blocked" tone="red" title="Accès bloqué (block-access)">Bloqué</Badge></td>
                                <td>
                                    <Badge v-if="l.disabled" tone="gray">Désactivé</Badge>
                                    <Badge v-else :tone="l.status === 'bound' ? 'green' : 'gray'"
                                        :title="l.expires_after ? `Expire dans ${rosUptime(l.expires_after)}` : ''">{{ LEASE_STATUS[l.status] || l.status || '—' }}</Badge>
                                </td>
                                <td class="text-muted">{{ l.last_seen && l.last_seen !== 'never' ? rosUptime(l.last_seen) : '—' }}</td>
                                <td class="text-muted">{{ l.comment || '' }}</td>
                                <td v-if="canOperate" class="whitespace-nowrap text-right">
                                    <button v-if="l.dynamic" type="button" class="rounded p-1 text-muted hover:bg-hover hover:text-primary"
                                        title="Réserver cette adresse (bail statique)" @click.stop="openLease(l)"><BookmarkPlus class="size-4" /></button>
                                    <button v-else type="button" class="rounded p-1 text-muted hover:bg-hover hover:text-bad"
                                        title="Supprimer le bail statique" @click.stop="openLease(l, 'remove')"><Trash2 class="size-4" /></button>
                                </td>
                            </tr>
                        </tbody>
                    </table>
                    <EmptyState v-else :icon="Server" title="Aucun bail"
                        :text="leaseItems.length ? 'Aucun bail ne correspond aux filtres.' : 'Les baux sont lus sur les serveurs DHCP du routeur à chaque collecte.'" />
                </div>
            </template>
            <!-- ============================================================ bande passante -->
            <QosPanel v-else-if="tab === 'qos'" :router="router" :qos="qos" :interfaces="interfaces" :can-operate="canOperate"
                :initial="qosNew" @editing="qosEditing = $event" />
        </Card>
    </div>

    <ClientDrawer :client-key="clientMac" @close="clientMac = null" />

    <Modal :open="editor.open" :title="editorTitle" width="max-w-xl" @close="editor.open = false">
        <div class="space-y-4">
            <p v-if="editor.mode === 'remove'" class="text-sm">
                <template v-if="editor.kind === 'address'">L'adresse <b class="nm-mono">{{ editor.item?.address }}</b> sera retirée de l'interface
                    <b class="nm-mono">{{ editor.item?.interface }}</b>. Le réseau correspondant ne sera plus joignable par ce routeur.</template>
                <template v-else-if="editor.kind === 'route'">La route <b class="nm-mono">{{ editor.item?.dst }}</b> via <b class="nm-mono">{{ editor.item?.gateway }}</b> sera retirée.</template>
                <template v-else>Le bail statique <b class="nm-mono">{{ editor.item?.address }}</b> de <b>{{ leaseName(editor.item) || editor.item?.mac }}</b>
                    sera supprimé. L'appareil recevra une adresse du pool au renouvellement de son bail.</template>
            </p>
            <template v-else-if="editor.kind === 'detect'">
                <p v-if="detectForm.enabled" class="text-sm text-muted">RouterOS teste l'accès à Internet sur les interfaces examinées. Celles qu'il classe
                    « wan » ou « internet » sont ajoutées automatiquement à la liste <b class="nm-mono">{{ detect?.wan_list && detect.wan_list !== 'none' ? detect.wan_list : 'WAN' }}</b>.</p>
                <p v-else class="text-sm text-muted">Les interfaces ajoutées par la détection sortent de la liste <b class="nm-mono">{{ wanList }}</b> ;
                    les liaisons manuelles restent en place.</p>
                <Field v-if="detectForm.enabled" label="Interfaces examinées"
                    hint="« all » examine aussi les VLAN et ponts internes : préférer une liste limitée aux interfaces externes.">
                    <select v-model="detectForm.detect_list" class="nm-input">
                        <option v-for="n in detectLists" :key="n" :value="n">{{ n === 'all' ? 'Toutes les interfaces (all)' : `Liste ${n}` }}</option>
                    </select>
                </Field>
            </template>
            <template v-else-if="editor.kind === 'link'">
                <p v-if="linkForm.enabled" class="text-sm">L'interface <b class="nm-mono">{{ linkForm.interface }}</b> est ajoutée à la liste
                    <b class="nm-mono">{{ wanList }}</b> : le masquage NAT et les règles du pare-feu liées à cette liste s'y appliquent.</p>
                <p v-else class="text-sm">L'interface <b class="nm-mono">{{ linkForm.interface }}</b> est retirée de la liste <b class="nm-mono">{{ wanList }}</b>.
                    Le masquage NAT et les règles liées à cette liste ne s'y appliquent plus.</p>
            </template>
            <template v-else-if="editor.kind === 'lease'">
                <p v-if="editor.item?.dynamic" class="text-sm text-muted">Le bail est rendu statique : l'appareil gardera cette adresse.
                    Une nouvelle adresse est prise en compte au renouvellement de son bail (ou en redémarrant son port).</p>
                <div class="grid gap-3 sm:grid-cols-2">
                    <Field label="Adresse MAC">
                        <input v-model.trim="leaseForm.mac" class="nm-input nm-mono" placeholder="AA:BB:CC:DD:EE:01" :readonly="!!editor.item" />
                    </Field>
                    <Field label="Adresse IP réservée">
                        <input v-model.trim="leaseForm.address" class="nm-input nm-mono" placeholder="192.168.10.50" />
                    </Field>
                    <Field label="Serveur DHCP" class="sm:col-span-2">
                        <select v-model="leaseForm.server" class="nm-input">
                            <option value="">Automatique, d'après l'adresse</option>
                            <option v-for="s in dhcpServers" :key="s.name" :value="s.name">{{ serverLabel(s.name) }}</option>
                        </select>
                    </Field>
                </div>
                <Field label="Commentaire"><input v-model="leaseForm.comment" class="nm-input" maxlength="120" /></Field>
                <Toggle v-model="leaseForm.enabled" label="Bail actif" />
            </template>
            <template v-else-if="editor.kind === 'address'">
                <div class="grid gap-3 sm:grid-cols-2">
                    <Field label="Adresse" hint="Avec son préfixe, ex. 192.168.10.1/24">
                        <input v-model.trim="addrForm.address" class="nm-input nm-mono" placeholder="192.168.10.1/24" />
                    </Field>
                    <Field label="Interface">
                        <select v-model="addrForm.interface" class="nm-input">
                            <option value="" disabled>Choisir…</option>
                            <option v-for="n in ifaceNames" :key="n" :value="n">{{ n }}</option>
                        </select>
                    </Field>
                </div>
                <Field label="Commentaire"><input v-model="addrForm.comment" class="nm-input" maxlength="120" /></Field>
                <Toggle v-model="addrForm.enabled" label="Adresse active" />
            </template>
            <template v-else>
                <div class="grid gap-3 sm:grid-cols-2">
                    <Field label="Destination" hint="Réseau, ex. 10.20.0.0/16 (0.0.0.0/0 : route par défaut)">
                        <input v-model.trim="routeForm.dst" class="nm-input nm-mono" placeholder="10.20.0.0/16" />
                    </Field>
                    <Field label="Passerelle" hint="Adresse IP du prochain routeur, ou interface">
                        <input v-model.trim="routeForm.gateway" class="nm-input nm-mono" list="router-ifaces" placeholder="192.168.1.254" />
                        <datalist id="router-ifaces"><option v-for="n in ifaceNames" :key="n" :value="n" /></datalist>
                    </Field>
                    <Field label="Distance" hint="1 à 255 ; la plus petite l'emporte">
                        <input v-model.number="routeForm.distance" type="number" min="1" max="255" class="nm-input" />
                    </Field>
                    <Field label="Table de routage">
                        <input v-model.trim="routeForm.table" class="nm-input" list="router-tables" />
                        <datalist id="router-tables"><option v-for="t in tables" :key="t" :value="t" /></datalist>
                    </Field>
                </div>
                <Field label="Commentaire"><input v-model="routeForm.comment" class="nm-input" maxlength="120" /></Field>
                <Toggle v-model="routeForm.enabled" label="Route active" />
            </template>
            <div v-if="flow.state.value === 'error'" class="flex gap-2 rounded-lg bg-bad/10 p-3 text-sm text-bad"><AlertTriangle class="size-4 shrink-0" />{{ flow.error.value }}</div>
            <ChangeList v-if="flow.state.value === 'preview' && flow.changes.value.length" :changes="flow.changes.value" />
            <p v-if="flow.state.value === 'preview' && !flow.changes.value.length" class="flex items-center gap-2 text-sm text-ok"><CheckCircle2 class="size-4" /> Rien à modifier sur le routeur.</p>
        </div>
        <template #footer>
            <Button @click="editor.open = false">Fermer</Button>
            <Button v-if="flow.state.value !== 'preview'" variant="primary" :icon="editor.mode === 'remove' || (editor.kind === 'link' && !linkForm.enabled) ? Trash2 : Eye"
                :loading="['previewing', 'applying'].includes(flow.state.value)" @click="previewEditor">{{ flow.label.value }}</Button>
            <Button v-else variant="primary" :disabled="!flow.changes.value.length" :loading="flow.state.value === 'applying'" @click="flow.apply()">Appliquer</Button>
        </template>
    </Modal>
</template>
