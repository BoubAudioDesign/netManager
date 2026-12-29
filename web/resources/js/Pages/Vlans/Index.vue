<script setup>
import { computed, reactive, ref, watch } from 'vue';
import { Head, Link, router, useForm, usePage } from '@inertiajs/vue3';
import { AlertTriangle, CheckCircle2, Eye, Layers, Loader2, Network, Plus, RefreshCw, Rocket, Send, Server, Trash2, Wifi } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Button from '../../Components/ui/Button.vue';
import Modal from '../../Components/ui/Modal.vue';
import Field from '../../Components/ui/Field.vue';
import Toggle from '../../Components/ui/Toggle.vue';
import Badge from '../../Components/ui/Badge.vue';
import Tabs from '../../Components/ui/Tabs.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import OrderReset from '../../Components/ui/OrderReset.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import { useSort } from '../../lib/useSort';
import ChangeList from '../../Components/ChangeList.vue';
import ClientDrawer from '../../Components/ClientDrawer.vue';
import { ago, portNumber } from '../../lib/format';
import { errorMessage, http, pollJob } from '../../lib/api';
import { useJobFlow, useSkipPreview } from '../../lib/useJobFlow';
import { toastError, toastSuccess } from '../../lib/toasts';

const props = defineProps({
    vlans: Array, devices: Array,
    routers: { type: Array, default: () => [] }, targets: { type: Array, default: () => [] }, zones: { type: Array, default: () => [] },
});
const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const vlanSort = useSort(() => props.vlans, 'vlans', { network: (v) => v.l3?.address, router: (v) => routerName(v.l3_device_id) }, { reorder: true });
const COLORS = ['#3b82f6', '#22c55e', '#f59e0b', '#ef4444', '#a855f7', '#14b8a6', '#ec4899', '#64748b'];
const routerName = (id) => props.routers.find((r) => r.id === id)?.name || props.targets.find((d) => d.id === id)?.name;

// ------------------------------------------------------------ fiche VLAN
const editingId = ref(null);
const editing = computed(() => props.vlans.find((v) => v.id === editingId.value) || null);
const showForm = ref(false);
const tab = ref('general');
const form = useForm({ vid: null, name: '', description: '', color: COLORS[0], propagate: true });
const tabs = computed(() => [
    { key: 'general', label: 'Général' },
    ...(editing.value ? [{ key: 'network', label: 'Réseau & DHCP' }] : []),
    // serveur DHCP actif sur l'interface du VLAN : baux en cours
    ...(editing.value?.l3?.dhcp?.enabled ? [{ key: 'leases', label: leases.data && leases.id === editing.value.id ? `Baux DHCP (${leases.data.items.length})` : 'Baux DHCP' }] : []),
    ...(editing.value ? [{ key: 'deploy', label: 'Déploiement' }] : []),
]);

// ------------------------------------------------------------ baux DHCP actifs (lus à la dernière collecte du routeur)
const leases = reactive({ id: null, data: null, loading: false, error: null });
const leaseClient = ref(null); // fiche détail du client (panneau par-dessus la fiche VLAN)
async function loadLeases() {
    const id = editing.value?.id;
    if (!id) return;
    leases.loading = true;
    leases.error = null;
    try {
        const { data } = await http.get(`/vlans/${id}/leases`);
        if (editing.value?.id === id) Object.assign(leases, { id, data });
    } catch (e) {
        leases.error = errorMessage(e);
    } finally {
        leases.loading = false;
    }
}
watch(() => [tab.value, editingId.value, showForm.value], () => {
    if (!showForm.value) leases.id = null; // fiche rouverte : baux relus
    else if (tab.value === 'leases' && leases.id !== editingId.value) loadLeases();
});
const leasePort = (c) => (c.connection === 'wifi' ? c.ssid : c.interface_name ? portNumber(c.interface_name) : null);

function openForm(v = null, startTab = 'general') {
    editingId.value = v?.id ?? null;
    form.clearErrors();
    Object.assign(form, v ? { vid: v.vid, name: v.name, description: v.description || '', color: v.color || COLORS[0], propagate: v.propagate }
        : { vid: null, name: '', description: '', color: COLORS[props.vlans.length % COLORS.length], propagate: true });
    form.defaults();
    if (v) resetNetwork(v);
    if (v) resetDeploy(v);
    tab.value = v ? startTab : 'general';
    showForm.value = true;
    if (tab.value === 'deploy') loadPlan();
}
function submit() {
    const creating = !editing.value;
    const vid = form.vid;
    const opts = {
        preserveScroll: true,
        onSuccess: () => {
            form.defaults();
            if (!creating) return;
            // VLAN créé : on enchaîne sur le réseau et le déploiement
            const v = props.vlans.find((x) => x.vid === vid);
            if (v) openForm(v, 'network');
        },
    };
    creating ? form.post('/vlans', opts) : form.put(`/vlans/${editing.value.id}`, opts);
}
function destroy(v) {
    if (confirm(`Supprimer le VLAN ${v.vid} de netManager ? (la configuration des équipements est inchangée)`)) router.delete(`/vlans/${v.id}`, { preserveScroll: true });
}

// ------------------------------------------------------------ réseau (routeur maître)
const net = reactive({ router_id: null, bridge: null, address: '', dhcp_enabled: false, ranges: '', dns: '', domain: '', lease_time: '1d', ntp: '' });
function resetNetwork(v) {
    const l3 = v.l3 || {};
    const d = l3.dhcp || {};
    Object.assign(net, {
        router_id: v.l3_device_id || props.routers[0]?.id || null,
        bridge: l3.bridge || null,
        address: l3.address || '', dhcp_enabled: !!(d.enabled ?? false), ranges: d.ranges || '', dns: d.dns || '',
        domain: d.domain || '', lease_time: d.lease_time || '1d', ntp: d.ntp || '',
    });
}
const ipToInt = (ip) => ip.split('.').reduce((a, o) => a * 256 + Number(o), 0);
const intToIp = (n) => [24, 16, 8, 0].map((s) => Math.floor(n / 2 ** s) % 256).join('.');
const parsed = computed(() => {
    const m = /^(\d{1,3}(?:\.\d{1,3}){3})\/(\d{1,2})$/.exec(net.address.trim());
    if (!m || Number(m[2]) > 30 || m[1].split('.').some((o) => Number(o) > 255)) return null;
    const size = 2 ** (32 - Number(m[2]));
    const base = Math.floor(ipToInt(m[1]) / size) * size;
    return { ip: m[1], prefix: Number(m[2]), base, size, network: `${intToIp(base)}/${m[2]}` };
});
// propositions quand l'adresse est saisie : 2e moitié du réseau en DHCP, le routeur comme DNS
function suggest() {
    const p = parsed.value;
    if (!p) return;
    if (!net.ranges) {
        const start = p.base + Math.max(2, Math.floor(p.size / 2) - (p.size >= 256 ? 28 : 0));
        const end = p.base + p.size - 2 - (p.size >= 256 ? 54 : 0);
        if (end > start) net.ranges = `${intToIp(start)}-${intToIp(end)}`;
    }
    if (!net.dns) net.dns = p.ip;
}
// bridge du VLAN sur le routeur : choix proposé s'il y en a plusieurs ; figé quand l'interface du VLAN existe déjà
const routerBridges = computed(() => props.routers.find((r) => r.id === net.router_id)?.bridges || []);
const bridgeLocked = computed(() => !!(editing.value?.l3?.bridge && editing.value.l3_device_id === net.router_id));
watch([() => net.router_id, routerBridges, () => net.bridge, bridgeLocked], () => {
    if (bridgeLocked.value) net.bridge = editing.value.l3.bridge;
    else if (!routerBridges.value.includes(net.bridge)) net.bridge = routerBridges.value[0] || null;
}, { immediate: true });
const routerHasFirewall = computed(() => props.routers.find((r) => r.id === net.router_id)?.firewall);
const routerZones = computed(() => props.zones.filter((z) => z.device_id === net.router_id));
const currentZone = computed(() => routerZones.value.find((z) => (z.interfaces || []).includes(editing.value?.l3?.interface)));

// ------------------------------------------------------------ déploiement sélectif
const dep = reactive({ devices: [], redundant: true, zone: '', plan: null, planLoading: false, state: 'idle', items: [], error: null });
function resetDeploy(v) {
    Object.assign(dep, {
        devices: (v.device_ids || []).filter((id) => props.targets.some((t) => t.id === id)),
        redundant: true, zone: '', plan: null, state: 'idle', items: [], error: null,
    });
}
const grouped = computed(() => ['router', 'switch', 'ap'].map((role) => ({
    role, label: { router: 'Routeurs', switch: 'Switches', ap: 'Bornes wifi' }[role],
    items: props.targets.filter((t) => t.role === role && t.id !== net.router_id),
})).filter((g) => g.items.length));
let planTimer = null;
async function loadPlan() {
    if (!editing.value || !net.router_id) return;
    dep.planLoading = true;
    try {
        dep.plan = (await http.post(`/vlans/${editing.value.id}/plan`, { router_id: net.router_id, devices: dep.devices, redundant: dep.redundant })).data;
    } catch (e) {
        dep.plan = null;
        dep.error = errorMessage(e);
    } finally {
        dep.planLoading = false;
    }
}
watch(() => [tab.value, net.router_id, dep.redundant, [...dep.devices].join()], () => {
    if (tab.value !== 'deploy') return;
    if (dep.state !== 'idle') Object.assign(dep, { state: 'idle', items: [] });
    clearTimeout(planTimer);
    planTimer = setTimeout(loadPlan, 250);
});
const withL3 = computed(() => !!parsed.value);
const skipPreview = useSkipPreview();
async function previewDeploy() {
    dep.state = 'previewing';
    dep.error = null;
    try {
        const { data } = await http.post(`/vlans/${editing.value.id}/deploy`, {
            router_id: net.router_id, devices: dep.devices, redundant: dep.redundant,
            l3: withL3.value ? { ...net } : null, bridge: routerBridges.value.length > 1 ? net.bridge : null,
        });
        dep.items = data.jobs.map((j) => ({ device: j.device, job: j.job, status: 'previewing', changes: [], error: null }));
        await Promise.all(dep.items.map(async (it) => {
            const job = await pollJob(it.job.id);
            it.job = job;
            it.status = job.status === 'failed' ? 'error' : 'preview';
            it.error = job.status === 'failed' ? job.error : null;
            it.changes = job.result?.changes || [];
        }));
        dep.state = dep.items.some((i) => i.status === 'error') ? 'error' : 'preview';
        if (dep.state === 'error') dep.error = 'La prévisualisation a échoué sur au moins un équipement : rien ne sera appliqué.';
        // réglage « Appliquer sans prévisualisation » : tous les équipements ont été validés, déploiement enchaîné
        else if (skipPreview.value && (pending.value.length || zoneWanted.value)) await applyDeploy();
    } catch (e) {
        dep.state = 'error';
        dep.error = errorMessage(e);
    }
}
const pending = computed(() => dep.items.filter((i) => i.changes.length));
const zoneWanted = computed(() => dep.zone && routerHasFirewall.value && withL3.value);
async function applyDeploy() {
    dep.state = 'applying';
    // routeur maître d'abord (interface VLAN, DHCP), puis les switches
    const order = [...pending.value].sort((a, b) => Number(b.device.root) - Number(a.device.root));
    for (const it of order) {
        it.status = 'applying';
        try {
            const { data } = await http.post(`/jobs/${it.job.id}/confirm`);
            const job = await pollJob(data.job.id, { timeout: 300000 });
            if (job.status === 'failed') throw new Error(job.error || 'Application en échec');
            it.status = 'done';
        } catch (e) {
            it.status = 'error';
            it.error = errorMessage(e);
            dep.state = 'error';
            dep.error = `Échec sur ${it.device.name} (modifications de cet équipement annulées) : les équipements suivants n'ont pas été modifiés.`;
            toastError(dep.error);
            router.reload();
            return;
        }
    }
    if (zoneWanted.value) {
        try {
            const { data } = await http.post(`/vlans/${editing.value.id}/zone`, { zone: dep.zone });
            toastSuccess(`Interface rangée dans la zone « ${data.zone.name} » : à appliquer depuis la page Pare-feu.`);
        } catch (e) {
            toastError(errorMessage(e));
        }
    }
    dep.state = 'done';
    toastSuccess(`VLAN ${editing.value.vid} déployé.`);
    router.reload();
}

// ------------------------------------------------------------ propagation globale (tous les trunks, inchangée)
const showPropagate = ref(false);
const target = ref(null);
const selectedVids = ref([]);
const flow = useJobFlow({ successMessage: 'VLAN propagés sur les trunks.' });
function openPropagate() {
    target.value = props.devices[0]?.id ?? null;
    selectedVids.value = props.vlans.filter((x) => x.propagate).map((x) => x.vid);
    flow.reset();
    showPropagate.value = true;
}
function preview() {
    flow.preview((dry) => http.post('/vlans/propagate', { device_id: target.value, vids: selectedVids.value, dry_run: dry }));
}
const STATUS = { previewing: ['gray', 'Prévisualisation…'], preview: ['blue', 'Prêt'], applying: ['amber', 'Application…'], done: ['green', 'Appliqué'], error: ['red', 'Échec'] };
</script>

<template>
    <Head title="VLAN" />
    <Card title="VLAN" subtitle="Définition centralisée : le routeur MikroTik est maître, propagation sélective le long de la topologie" flush>
        <template v-if="canOperate" #actions>
            <Button :icon="Send" :disabled="!devices.length" title="Ajoute les VLAN sur tous les trunks d'un équipement" @click="openPropagate()">Propager sur les trunks</Button>
            <Button variant="primary" :icon="Plus" @click="openForm()">Nouveau VLAN</Button>
        </template>
        <div class="overflow-x-auto">
            <table v-if="vlans.length" class="nm-table">
                <OrderReset :sort="vlanSort" />
                <thead><tr><SortTh :sort="vlanSort" k="vid">VID</SortTh><SortTh :sort="vlanSort" k="name">Nom</SortTh>
                    <SortTh :sort="vlanSort" k="network">Réseau</SortTh><SortTh :sort="vlanSort" k="router">Routeur</SortTh>
                    <SortTh :sort="vlanSort" k="access_ports">Ports d'accès</SortTh>
                    <SortTh :sort="vlanSort" k="trunk_ports">Trunks</SortTh><SortTh :sort="vlanSort" k="devices">Équipements</SortTh><th /></tr></thead>
                <tbody>
                    <tr v-for="v in vlanSort.rows.value" :key="v.id" v-bind="vlanSort.dragRow(v)" :class="canOperate && 'clickable'" @click="canOperate && openForm(v)">
                        <td><span class="inline-flex items-center gap-2 font-semibold tabular-nums"><i class="size-2.5 rounded-full" :style="{ background: v.color || '#64748b' }" />{{ v.vid }}</span></td>
                        <td><div class="font-medium">{{ v.name }}</div><div v-if="v.description" class="text-xs text-muted">{{ v.description }}</div></td>
                        <td>
                            <template v-if="v.l3?.address">
                                <span class="nm-mono">{{ v.l3.address }}</span>
                                <Badge v-if="v.l3.dhcp?.enabled" tone="green" class="ml-1.5">DHCP</Badge>
                                <div class="text-xs text-muted">{{ v.l3.interface }}</div>
                            </template>
                            <span v-else class="text-xs text-muted">—</span>
                        </td>
                        <td class="text-sm">{{ routerName(v.l3_device_id) || '—' }}</td>
                        <td class="tabular-nums">{{ v.access_ports }}</td>
                        <td class="tabular-nums">{{ v.trunk_ports }}</td>
                        <td class="tabular-nums">{{ v.devices }}</td>
                        <td class="text-right" @click.stop>
                            <div v-if="canOperate" class="flex justify-end gap-1">
                                <Button size="sm" variant="ghost" :icon="Rocket" title="Déployer" @click="openForm(v, 'deploy')" />
                                <Button size="sm" variant="ghost" :icon="Trash2" title="Supprimer" @click="destroy(v)" />
                            </div>
                        </td>
                    </tr>
                </tbody>
            </table>
            <EmptyState v-else :icon="Layers" title="Aucun VLAN" text="Les VLAN existants sont importés lors de la synchronisation des équipements." />
        </div>
    </Card>

    <Modal :open="showForm" :title="editing ? `VLAN ${editing.vid} · ${editing.name}` : 'Nouveau VLAN'" width="max-w-4xl" @close="showForm = false">
        <Tabs v-model="tab" :tabs="tabs" class="-mt-2 mb-4" />

        <!-- Général -->
        <form v-show="tab === 'general'" id="vlan-form" class="grid gap-4 sm:grid-cols-2" @submit.prevent="submit">
            <Field label="VID (1-4094)" :error="form.errors.vid" :hint="editing ? 'Non modifiable : créer un autre VLAN' : ''">
                <input v-model.number="form.vid" type="number" min="1" max="4094" class="nm-input" :disabled="!!editing" required />
            </Field>
            <Field label="Nom" :error="form.errors.name" hint="Appliqué partout lors du déploiement (switches, commentaire sur le routeur)">
                <input v-model="form.name" class="nm-input" maxlength="31" required />
            </Field>
            <Field label="Description" class="sm:col-span-2"><input v-model="form.description" class="nm-input" /></Field>
            <div class="sm:col-span-2">
                <span class="nm-label">Couleur</span>
                <div class="flex gap-2">
                    <button v-for="c in COLORS" :key="c" type="button" :class="['size-7 rounded-full ring-offset-2 ring-offset-surface', form.color === c && 'ring-2 ring-primary']" :style="{ background: c }" @click="form.color = c" />
                </div>
            </div>
            <div class="sm:col-span-2"><Toggle v-model="form.propagate" label="Propagation automatique" description="Inclus par défaut dans « Propager sur les trunks »" /></div>
        </form>

        <!-- Réseau & DHCP -->
        <div v-if="editing" v-show="tab === 'network'" class="space-y-4">
            <p class="flex items-center gap-1.5 text-xs text-muted"
                :title="editing.l3 ? 'Les modifier puis déployer : seules les différences sont appliquées, rien n\'est supprimé.'
                    : 'Renseigner la passerelle pour créer l\'interface VLAN, l\'adresse et, au besoin, le serveur DHCP sur le routeur. Laisser vide pour un VLAN de niveau 2 seulement.'">
                <Server class="size-3.5 shrink-0" />
                <span v-if="editing.l3">Lu sur {{ routerName(editing.l3_device_id) }} · <b class="nm-mono">{{ editing.l3.interface }}</b></span>
                <Link v-if="editing.l3 && editing.id && canOperate" :href="`/router?device=${editing.l3_device_id}&tab=qos&new=vlan:${editing.id}`"
                    class="ml-auto text-primary hover:underline" title="Limite de débit ou priorité du VLAN sur le routeur">Limiter / prioriser…</Link>
                <span v-else>Pas encore d'interface routée</span>
            </p>
            <div class="grid gap-4 sm:grid-cols-2">
                <Field label="Routeur maître">
                    <select v-model="net.router_id" class="nm-input">
                        <option v-for="r in routers" :key="r.id" :value="r.id">{{ r.name }}{{ r.is_seed ? ' (principal)' : '' }}</option>
                    </select>
                </Field>
                <Field v-if="routerBridges.length > 1" label="Bridge"
                    :hint="bridgeLocked ? 'Bridge de l’interface du VLAN existante' : 'Bridge du routeur qui porte le VLAN'">
                    <select v-model="net.bridge" class="nm-input" :disabled="bridgeLocked">
                        <option v-for="(b, i) in routerBridges" :key="b" :value="b">{{ b }}{{ i === 0 ? ' (par défaut)' : '' }}</option>
                    </select>
                </Field>
                <Field label="Passerelle (adresse/préfixe)" :error="net.address && !parsed ? 'Format attendu : 192.168.8.1/24' : ''"
                    :hint="parsed ? `Réseau ${parsed.network}` : 'Ex. 192.168.8.1/24'">
                    <input v-model.trim="net.address" class="nm-input nm-mono" placeholder="192.168.8.1/24" @blur="net.dhcp_enabled && suggest()" />
                </Field>
            </div>
            <fieldset :disabled="!parsed" :class="['space-y-4 rounded-lg border border-line p-4', !parsed && 'opacity-50']">
                <Toggle v-model="net.dhcp_enabled" label="Serveur DHCP" description="Pool d'adresses, serveur et réseau DHCP sur l'interface du VLAN"
                    @update:model-value="(v) => v && suggest()" />
                <div v-if="net.dhcp_enabled" class="grid gap-4 sm:grid-cols-2">
                    <Field label="Plage(s) d'adresses" hint="Ex. 192.168.8.100-192.168.8.200 (plusieurs : séparées par des virgules)" class="sm:col-span-2">
                        <input v-model="net.ranges" class="nm-input nm-mono" />
                    </Field>
                    <Field label="Serveurs DNS" hint="Séparés par des virgules. Le routeur lui-même : sa passerelle (DNS du routeur à autoriser)">
                        <input v-model="net.dns" class="nm-input nm-mono" placeholder="192.168.8.1, 1.1.1.1" />
                    </Field>
                    <Field label="Domaine" hint="Optionnel (ex. maison.lan)"><input v-model="net.domain" class="nm-input" /></Field>
                    <Field label="Durée du bail" hint="Ex. 1d, 12h, 30m"><input v-model="net.lease_time" class="nm-input nm-mono" /></Field>
                    <Field label="Serveurs NTP" hint="Optionnel"><input v-model="net.ntp" class="nm-input nm-mono" /></Field>
                </div>
                <p v-else-if="editing.l3?.dhcp" class="text-xs text-warn">Le serveur DHCP existant sera désactivé (pas supprimé).</p>
            </fieldset>
            <div class="flex justify-end"><Button variant="primary" :icon="Rocket" @click="tab = 'deploy'"
                title="Routage : les VLAN d'un même routeur se joignent par leurs routes connectées, aucune route statique n'est nécessaire. Le filtrage entre VLAN se fait avec les zones du pare-feu (onglet Déploiement).">Continuer vers le déploiement</Button></div>
        </div>

        <!-- Baux DHCP -->
        <div v-if="editing" v-show="tab === 'leases'" class="space-y-3">
            <div class="flex items-center gap-2 text-xs text-muted">
                <Server class="size-3.5 shrink-0" />
                <span v-if="leases.data">
                    Baux actifs des serveurs <b class="nm-mono">{{ leases.data.servers.map((s) => s.name).join(', ') || '—' }}</b>
                    sur {{ leases.data.router?.name }} · <span class="nm-mono">{{ leases.data.interface }}</span>
                    <template v-if="leases.data.read_at"> · lus {{ ago(leases.data.read_at) }}</template>
                </span>
                <span v-else-if="leases.loading">Chargement…</span>
                <div class="flex-1" />
                <Button size="sm" :icon="leases.loading ? Loader2 : RefreshCw" :disabled="leases.loading" title="Relire la dernière collecte du routeur" @click="loadLeases">Actualiser</Button>
            </div>
            <p v-if="leases.error" class="text-sm text-bad">{{ leases.error }}</p>
            <p v-if="leases.data?.truncated" class="text-xs text-warn">Liste du routeur tronquée : certains baux peuvent manquer.</p>
            <div v-if="leases.data?.items.length" class="max-h-[55vh] overflow-auto rounded-lg border border-line">
                <table class="nm-table">
                    <thead><tr><th>Adresse IP</th><th>Appareil</th><th>MAC</th><th>Connecté à</th><th>Bail</th><th /></tr></thead>
                    <tbody>
                        <tr v-for="l in leases.data.items" :key="l.mac || l.address" :class="[l.client && 'clickable', l.client && !l.client.online && 'opacity-60']"
                            :title="l.client ? 'Fiche détail du client' : 'Appareil pas encore vu dans la liste des clients'" @click="l.client && (leaseClient = l.client.id)">
                            <td class="nm-mono">{{ l.address }}</td>
                            <td>
                                <span class="font-medium">{{ l.name || 'Inconnu' }}</span>
                                <span v-if="l.host && l.host !== l.name" class="block text-xs text-muted">{{ l.host }}</span>
                            </td>
                            <td class="nm-mono text-xs">{{ l.mac }}</td>
                            <td @click.stop>
                                <template v-if="l.client?.device">
                                    <a :href="`/devices/${l.client.device.id}`" class="hover:text-primary">{{ l.client.device.name }}</a>
                                    <span class="text-muted" :title="l.client.interface_name"> · <Wifi v-if="l.client.connection === 'wifi'" class="inline size-3" /> {{ leasePort(l.client) }}</span>
                                    <span v-if="l.client.via_uplink" class="block text-xs text-muted">derrière un port montant</span>
                                </template>
                                <span v-else class="text-muted">—</span>
                            </td>
                            <td class="text-xs">
                                <Badge v-if="l.static" tone="blue">Statique</Badge>
                                <span v-else class="text-muted" :title="l.last_seen ? `Vu il y a ${l.last_seen}` : ''">expire dans {{ l.expires_after || '—' }}</span>
                            </td>
                            <td class="text-right" @click.stop>
                                <button v-if="l.client" type="button" class="text-muted hover:text-primary" title="Fiche détail du client" @click="leaseClient = l.client.id"><Eye class="size-4" /></button>
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
            <EmptyState v-else-if="leases.data && !leases.loading" :icon="Server" title="Aucun bail actif" text="Aucun appareil n'a d'adresse attribuée par ce serveur DHCP à la dernière collecte du routeur." />
        </div>

        <!-- Déploiement -->
        <div v-if="editing" v-show="tab === 'deploy'" class="space-y-4">
            <div class="grid gap-4 lg:grid-cols-[1fr_1.3fr]">
                <div class="space-y-3">
                    <div class="nm-label">Disponible sur</div>
                    <div class="rounded-lg border border-line p-3 text-sm">
                        <div class="mb-2 flex items-center gap-2 font-medium"><Network class="size-4 text-primary" />{{ routerName(net.router_id) }} <span class="text-xs font-normal text-muted">routeur maître</span></div>
                        <div v-for="g in grouped" :key="g.role" class="mt-2">
                            <div class="text-xs text-muted">{{ g.label }}</div>
                            <label v-for="d in g.items" :key="d.id" class="flex cursor-pointer items-center gap-2 py-0.5">
                                <input v-model="dep.devices" type="checkbox" :value="d.id" class="accent-[var(--nm-primary)]" />
                                <span>{{ d.name }}</span><span v-if="!d.plugin && d.role !== 'ap'" class="text-xs text-muted">(manuel)</span>
                            </label>
                        </div>
                    </div>
                    <Toggle v-model="dep.redundant" label="Liaisons redondantes" description="Tagger aussi les liaisons en boucle entre équipements concernés (spanning-tree)" />
                    <Field v-if="routerHasFirewall && withL3" label="Zone du pare-feu" hint="Interface du VLAN rangée dans une zone (à appliquer depuis la page Pare-feu)">
                        <select v-model="dep.zone" class="nm-input">
                            <option value="">{{ currentZone ? `Inchangée (${currentZone.name})` : 'Aucune / inchangée' }}</option>
                            <option v-for="z in routerZones" :key="z.id" :value="String(z.id)">{{ z.name }}</option>
                            <option value="new">Nouvelle zone « {{ editing.name }} »</option>
                        </select>
                    </Field>
                </div>

                <div class="space-y-2">
                    <div class="nm-label flex items-center gap-2">Plan de propagation <Loader2 v-if="dep.planLoading" class="size-3.5 animate-spin" /></div>
                    <ul v-if="dep.plan" class="divide-y divide-line rounded-lg border border-line text-sm">
                        <li v-for="d in dep.plan.devices" :key="d.id" class="px-3 py-2">
                            <div class="flex items-center gap-2">
                                <span class="font-medium">{{ d.name }}</span>
                                <Badge v-if="d.root" tone="blue">maître{{ withL3 ? ' · L3' + (net.dhcp_enabled ? ' + DHCP' : '') : '' }}</Badge>
                                <Badge v-else-if="!d.target" tone="gray">transit</Badge>
                            </div>
                            <div class="mt-1 flex flex-wrap gap-1">
                                <span v-for="l in d.links" :key="l.port + l.to" :title="l.guessed ? 'Port déduit (table MAC ou seul port montant) : pas de LLDP en retour' : ''"
                                    :class="['rounded border px-1.5 py-0.5 text-xs', l.port ? 'border-line' : 'border-bad/50 text-bad', l.redundant && 'border-dashed']">
                                    <span class="nm-mono">{{ l.port || '?' }}</span> → {{ l.to }}<span v-if="l.guessed">*</span>
                                </span>
                                <span v-if="!d.links.length && !d.root" class="text-xs text-muted">aucune liaison</span>
                            </div>
                            <p v-if="d.note" class="mt-1 text-xs text-muted">{{ d.note }}</p>
                        </li>
                    </ul>
                    <ul v-if="dep.plan?.warnings.length" class="space-y-1 text-xs text-warn">
                        <li v-for="w in dep.plan.warnings" :key="w" class="flex gap-1.5"><AlertTriangle class="mt-0.5 size-3.5 shrink-0" />{{ w }}</li>
                    </ul>
                    <p class="text-xs text-muted">VLAN déclaré sous le nom « {{ editing.name }} » et taggé sur ces ports uniquement ; les autres ports ne changent pas.
                        Les ports d'accès s'attribuent ensuite port par port (détail de l'équipement).</p>
                </div>
            </div>

            <div v-if="dep.items.length" class="space-y-3 border-t border-line pt-4">
                <div v-for="it in dep.items" :key="it.job.id" class="space-y-2">
                    <div class="flex items-center gap-2 text-sm font-medium">
                        {{ it.device.name }} <Badge :tone="STATUS[it.status][0]">{{ STATUS[it.status][1] }}</Badge>
                        <span v-if="it.status !== 'error' && it.status !== 'previewing' && !it.changes.length" class="text-xs font-normal text-ok">déjà conforme</span>
                    </div>
                    <p v-if="it.error" class="rounded-lg bg-bad/10 p-2 text-xs text-bad">{{ it.error }}</p>
                    <ChangeList v-if="it.changes.length" :changes="it.changes" />
                </div>
            </div>
            <p v-if="dep.error" class="flex gap-2 rounded-lg bg-bad/10 p-3 text-sm text-bad"><AlertTriangle class="size-4 shrink-0" />{{ dep.error }}</p>
            <p v-if="dep.state === 'done'" class="flex items-center gap-2 text-sm text-ok"><CheckCircle2 class="size-4" />Déploiement terminé.</p>
        </div>

        <template #footer>
            <Button @click="showForm = false">Fermer</Button>
            <Button v-if="tab === 'general'" type="submit" form="vlan-form" variant="primary" :loading="form.processing">
                {{ editing ? 'Enregistrer' : 'Créer' }}
            </Button>
            <template v-if="tab === 'deploy'">
                <Button v-if="dep.state !== 'preview' && dep.state !== 'applying'" variant="primary" :icon="Eye" :disabled="form.isDirty || !net.router_id"
                    :title="form.isDirty ? 'Nom modifié non enregistré : enregistrer d\'abord (onglet Général)' : null"
                    :loading="dep.state === 'previewing'" @click="previewDeploy">{{ skipPreview ? 'Déployer' : 'Prévisualiser' }}</Button>
                <Button v-else variant="primary" :icon="Rocket" :disabled="!pending.length && !zoneWanted" :loading="dep.state === 'applying'" @click="applyDeploy">
                    Appliquer {{ pending.length }} équipement(s)
                </Button>
            </template>
        </template>
    </Modal>

    <Modal :open="showPropagate" title="Propager des VLAN sur les trunks" width="max-w-2xl" @close="showPropagate = false">
        <div class="space-y-4">
            <Field label="Équipement">
                <select v-model="target" class="nm-input" @change="flow.reset()">
                    <option v-for="d in devices" :key="d.id" :value="d.id">{{ d.name }} ({{ d.model || d.role }})</option>
                </select>
            </Field>
            <div>
                <span class="nm-label">VLAN à propager</span>
                <div class="flex flex-wrap gap-1.5">
                    <label v-for="v in vlans" :key="v.vid" :class="['flex cursor-pointer items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs', selectedVids.includes(v.vid) ? 'border-primary bg-primary-soft text-primary' : 'border-line text-muted']">
                        <input v-model="selectedVids" type="checkbox" :value="v.vid" class="hidden" @change="flow.reset()" />{{ v.vid }} · {{ v.name }}
                    </label>
                </div>
            </div>
            <p class="text-xs text-muted">Les VLAN sont créés s'ils n'existent pas et ajoutés en taggé sur tous les ports trunk actuels de l'équipement.
                Pour une propagation ciblée le long de la topologie, utiliser « Déployer » sur un VLAN.</p>
            <div v-if="flow.state.value === 'error'" class="flex gap-2 rounded-lg bg-bad/10 p-3 text-sm text-bad"><AlertTriangle class="size-4 shrink-0" />{{ flow.error.value }}</div>
            <ChangeList v-if="flow.state.value === 'preview' && flow.changes.value.length" :changes="flow.changes.value" />
            <p v-if="flow.state.value === 'preview' && !flow.changes.value.length" class="flex items-center gap-2 text-sm text-ok"><CheckCircle2 class="size-4" /> Déjà à jour sur cet équipement.</p>
        </div>
        <template #footer>
            <Button @click="showPropagate = false">Fermer</Button>
            <Button v-if="flow.state.value !== 'preview'" variant="primary" :icon="Eye" :disabled="!target || !selectedVids.length" :loading="flow.state.value === 'previewing'" @click="preview">{{ flow.label.value }}</Button>
            <Button v-else variant="primary" :disabled="!flow.changes.value.length" :loading="flow.state.value === 'applying'" @click="flow.apply()">Appliquer</Button>
        </template>
    </Modal>
    <ClientDrawer stacked :client-key="leaseClient" @close="leaseClient = null" />
</template>
