<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import { Head, router, useForm, usePage } from '@inertiajs/vue3';
import { CheckCircle2, Eye, EyeOff, KeyRound, Laptop, Plus, RotateCw, Search, ShieldCheck, Trash2, UserPlus, Users, XCircle } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Button from '../../Components/ui/Button.vue';
import Badge from '../../Components/ui/Badge.vue';
import Tabs from '../../Components/ui/Tabs.vue';
import Modal from '../../Components/ui/Modal.vue';
import Field from '../../Components/ui/Field.vue';
import Toggle from '../../Components/ui/Toggle.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import { useSort } from '../../lib/useSort';
import { ago, dateTime, isoToLocal, localToIso } from '../../lib/format';
import { http } from '../../lib/api';
import { runJob } from '../../lib/useJobFlow';
import VlanSelect from '../../Components/VlanSelect.vue';

const props = defineProps({
    tab: String, endpoints: Array, users: Array, log: Array, vlans: Array, known: Array, radius: Object, prefill: Object,
    groups: { type: Array, default: () => [] },
});
const page = usePage();
const role = computed(() => page.props.auth?.user?.role);
const canOperate = computed(() => ['operator', 'admin'].includes(role.value));
const tab = ref(props.tab || 'devices');

// ---- Changement de VLAN d'un device déjà connecté : proposer de redémarrer son port
const BOUNCE_SECONDS = 5;
const bounce = ref([]);
const bouncing = ref(false);
watch(() => page.props.flash?.bounce, (list) => {
    if (list?.length && canOperate.value) bounce.value = list.map((b) => ({ ...b, selected: true, state: null, message: '' }));
}, { immediate: true });
async function runBounce() {
    bouncing.value = true;
    for (const b of bounce.value.filter((x) => x.selected && !x.state)) {
        b.state = 'run';
        const job = await runJob(() => http.post(`/devices/${b.device_id}/interfaces/${b.interface_id}/bounce`), {
            success: (j) => j.result?.message || `Port ${b.interface} redémarré.`, reload: false,
        });
        b.state = job ? 'ok' : 'err';
        b.message = job ? 'Port redémarré : le device rejoint son nouveau VLAN.' : 'Échec du redémarrage (voir la notification).';
    }
    bouncing.value = false;
}
const q = ref('');

const fmtMac = (norm) => (norm || '').toUpperCase().match(/.{1,2}/g)?.join(':') || '';
const vlanLabel = (vid) => (vid ? `${vid}${props.vlans.find((v) => v.vid === vid) ? ' · ' + props.vlans.find((v) => v.vid === vid).name : ''}` : '—');
const byNorm = computed(() => Object.fromEntries(props.endpoints.map((e) => [e.mac_norm, e])));
const unknownCount = computed(() => new Set(props.log.filter((l) => !byNorm.value[l.mac_norm] && l.mac_norm).map((l) => l.mac_norm)).size);

const STATUS = { active: ['green', 'Autorisé'], disabled: ['gray', 'Désactivé'], expired: ['amber', 'Expiré'] };

const epGroup = ref('');
const filteredEndpoints = computed(() => {
    const s = q.value.trim().toLowerCase();
    return props.endpoints.filter((e) => (epGroup.value === '' || (epGroup.value === 'none' ? !e.group_id : e.group_id === Number(epGroup.value)))
        && (!s || [e.name, e.mac, e.user_name, e.description].some((v) => v && v.toLowerCase().includes(s))));
});

// ------------------------------------------------------------ devices
const epModal = ref(false);
const epEditing = ref(null);
const ep = useForm({ name: '', mac: '', network_user_id: null, group_id: null, vlan_vid: null, enabled: true, expires_at: '', description: '' });
function openEndpoint(e = null, preset = {}) {
    epEditing.value = e;
    ep.clearErrors();
    Object.assign(ep, e
        ? { name: e.name, mac: e.mac, network_user_id: e.network_user_id, group_id: e.group_id, vlan_vid: e.vlan_vid, enabled: e.enabled, expires_at: isoToLocal(e.expires_at), description: e.description || '' }
        : { name: '', mac: '', network_user_id: null, group_id: epGroup.value && epGroup.value !== 'none' ? Number(epGroup.value) : null,
            vlan_vid: null, enabled: true, expires_at: '', description: '', ...preset });
    if (!e) prefillEndpoint(ep.group_id);
    epModal.value = true;
}
// nouveau device : VLAN et validité pré-remplis d'après le groupe choisi (un device existant n'est jamais modifié)
function prefillEndpoint(groupId) {
    const g = groupOf(groupId);
    if (!g || epEditing.value) return;
    if (g.default_vlan_vid) ep.vlan_vid = g.default_vlan_vid;
    if (g.default_expiry_days) {
        const d = new Date(Date.now() + g.default_expiry_days * 86400000);
        ep.expires_at = isoToLocal(d.toISOString());
    }
}
function pickKnown() {
    const k = props.known.find((c) => c.mac.toUpperCase() === ep.mac.toUpperCase());
    if (k && !ep.name) ep.name = k.hostname || k.ip || '';
}
function saveEndpoint() {
    ep.transform((d) => ({ ...d, expires_at: localToIso(d.expires_at) }));
    const opts = { preserveScroll: true, onSuccess: () => (epModal.value = false) };
    epEditing.value ? ep.put(`/access/endpoints/${epEditing.value.id}`, opts) : ep.post('/access/endpoints', opts);
}
function deleteEndpoint(e) {
    if (confirm(`Retirer l'autorisation de « ${e.name} » (${e.mac}) ?`)) router.delete(`/access/endpoints/${e.id}`, { preserveScroll: true });
}
const endpointSort = useSort(filteredEndpoints, 'access-endpoints', {
    user: 'user_name', vlan: 'effective_vlan', auth: 'last_auth_at', group: (e) => groupOf(e.group_id)?.name || '',
});
// « Tous les groupes » : une section par groupe (ordre alphabétique, « Sans groupe » en dernier), devices par nom
// dans chaque section — sauf si une autre colonne de tri est choisie, qui s'applique alors dans chaque section
const nameCollator = new Intl.Collator('fr', { numeric: true, sensitivity: 'base' });
const endpointsGrouped = computed(() => epGroup.value === '' && props.groups.length > 0);
const endpointSections = computed(() => {
    const k = endpointSort.key.value;
    const rows = !k || k === 'group'
        ? [...filteredEndpoints.value].sort((a, b) => nameCollator.compare(a.name || '', b.name || ''))
        : endpointSort.rows.value;
    if (!endpointsGrouped.value) return [{ key: 'all', group: null, rows: endpointSort.rows.value }];
    const sections = [...props.groups].sort((a, b) => nameCollator.compare(a.name, b.name))
        .map((g) => ({ key: g.id, group: g, rows: rows.filter((e) => e.group_id === g.id) }));
    sections.push({ key: 'none', group: null, label: 'Sans groupe', rows: rows.filter((e) => !groupOf(e.group_id)) });
    return sections.filter((x) => x.rows.length);
});
// groupes : filtre et colonne triable (le VLAN par défaut du groupe pré-remplit les nouveaux membres)
const groupOf = (id) => props.groups.find((g) => g.id === id);
const userGroup = ref('');
const filteredUsers = computed(() => props.users.filter((u) => userGroup.value === '' || (userGroup.value === 'none' ? !u.group_id : u.group_id === Number(userGroup.value))));
const userSort = useSort(() => filteredUsers.value, 'access-users', {
    contact: (u) => u.email || u.phone, group: (u) => groupOf(u.group_id)?.name || '',
});
const logSort = useSort(() => props.log, 'access-log', {
    device: (l) => byNorm.value[l.mac_norm]?.name, nas: (l) => l.nas_identifier || l.nas_ip,
    vlan: (l) => (l.vlan && l.vlan !== '0' ? Number(l.vlan) : null),
});
const userVlan = computed(() => props.users.find((u) => u.id === ep.network_user_id)?.default_vlan_vid);

// ------------------------------------------------------------ utilisateurs
const userModal = ref(false);
const userEditing = ref(null);
const nu = useForm({ name: '', email: '', phone: '', default_vlan_vid: null, group_id: null, notes: '' });
function openUser(u = null) {
    userEditing.value = u;
    nu.clearErrors();
    Object.assign(nu, u ? { name: u.name, email: u.email || '', phone: u.phone || '', default_vlan_vid: u.default_vlan_vid, group_id: u.group_id, notes: u.notes || '' }
        : { name: '', email: '', phone: '', default_vlan_vid: null, group_id: userGroup.value && userGroup.value !== 'none' ? Number(userGroup.value) : null, notes: '' });
    if (!u) prefillUser(nu.group_id);
    userModal.value = true;
}
// nouvel utilisateur : VLAN pré-rempli d'après le groupe choisi
function prefillUser(groupId) {
    const g = groupOf(groupId);
    if (g?.default_vlan_vid && !userEditing.value) nu.default_vlan_vid = g.default_vlan_vid;
}
function saveUser() {
    const opts = { preserveScroll: true, onSuccess: () => (userModal.value = false) };
    userEditing.value ? nu.put(`/access/users/${userEditing.value.id}`, opts) : nu.post('/access/users', opts);
}
function deleteUser(u) {
    if (confirm(`Supprimer l'utilisateur « ${u.name} » ? Ses devices restent autorisés, sans propriétaire.`)) router.delete(`/access/users/${u.id}`, { preserveScroll: true });
}

// ------------------------------------------------------------ paramètres
const showSecret = ref(false);
const rs = useForm({ server: props.radius.server || '', default_vlan: props.radius.default_vlan ?? null });
const saveRadius = () => rs.put('/access/settings', { preserveScroll: true });

onMounted(() => {
    if (props.prefill?.mac && canOperate.value) openEndpoint(null, { mac: props.prefill.mac, name: props.prefill.name || '' });
});
</script>

<template>
    <Head title="Accès réseau" />
    <div class="space-y-5">
        <div v-if="!radius.configured" class="rounded-xl border border-warn/40 bg-warn/10 p-4 text-sm text-warn">
            Le serveur RADIUS n'est pas encore configuré : relancez <code class="nm-mono">deploy/install.sh</code> sur le serveur.
        </div>

        <Card flush>
            <div class="flex flex-wrap items-center gap-3 px-4 pt-2">
                <Tabs v-model="tab" class="flex-1" :tabs="[
                    { key: 'devices', label: 'Devices', count: endpoints.length },
                    { key: 'users', label: 'Utilisateurs', count: users.length },
                    { key: 'log', label: 'Journal RADIUS', count: unknownCount ? `${unknownCount} inconnu(s)` : undefined },
                    ...(role === 'admin' ? [{ key: 'settings', label: 'Paramètres RADIUS' }] : []),
                ]" />
            </div>

            <!-- Devices -->
            <template v-if="tab === 'devices'">
                <div class="flex flex-wrap items-center gap-2 p-3">
                    <div class="relative">
                        <Search class="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted" />
                        <input v-model="q" class="nm-input w-72 pl-8" placeholder="Nom, MAC, utilisateur…" />
                    </div>
                    <select v-if="groups.length" v-model="epGroup" class="nm-input w-auto">
                        <option value="">Tous les groupes</option>
                        <option v-for="g in groups" :key="g.id" :value="String(g.id)">{{ g.name }}</option>
                        <option value="none">Sans groupe</option>
                    </select>
                    <div class="flex-1" />
                    <Button v-if="canOperate" variant="primary" :icon="Plus" @click="openEndpoint()">Autoriser un device</Button>
                </div>
                <div class="overflow-x-auto">
                    <table v-if="filteredEndpoints.length" class="nm-table">
                        <thead><tr><SortTh :sort="endpointSort" k="name">Device</SortTh><SortTh :sort="endpointSort" k="mac">Adresse MAC</SortTh>
                            <SortTh :sort="endpointSort" k="user">Utilisateur</SortTh><SortTh :sort="endpointSort" k="group">Groupe</SortTh><SortTh :sort="endpointSort" k="vlan">VLAN</SortTh>
                            <SortTh :sort="endpointSort" k="status">État</SortTh><SortTh :sort="endpointSort" k="auth">Dernière authentification</SortTh><th /></tr></thead>
                        <tbody v-for="sec in endpointSections" :key="sec.key">
                            <tr v-if="endpointsGrouped">
                                <td colspan="8" class="bg-surface-2 py-1.5 text-xs font-semibold">
                                    <span class="inline-flex items-center gap-1.5">
                                        <span class="size-2.5 rounded-full" :style="{ background: sec.group?.color || '#94a3b8' }" />{{ sec.group?.name || sec.label }}
                                        <span class="font-normal text-muted">({{ sec.rows.length }})</span>
                                    </span>
                                </td>
                            </tr>
                            <tr v-for="e in sec.rows" :key="e.id" :class="canOperate && 'clickable'" @click="canOperate && openEndpoint(e)">
                                <td><div class="font-medium">{{ e.name }}</div><div v-if="e.description" class="text-xs text-muted">{{ e.description }}</div></td>
                                <td class="nm-mono">{{ e.mac }}</td>
                                <td>{{ e.user_name || '—' }}</td>
                                <td>
                                    <span v-if="groupOf(e.group_id)" class="inline-flex items-center gap-1.5">
                                        <span class="size-2.5 rounded-full" :style="{ background: groupOf(e.group_id).color }" />{{ groupOf(e.group_id).name }}
                                    </span>
                                    <span v-else class="text-xs text-muted">—</span>
                                </td>
                                <td>{{ vlanLabel(e.effective_vlan) }}<span v-if="!e.vlan_vid && e.effective_vlan" class="text-xs text-muted"> (utilisateur)</span></td>
                                <td>
                                    <Badge :tone="STATUS[e.status][0]">{{ STATUS[e.status][1] }}</Badge>
                                    <div v-if="e.expires_at" class="text-xs text-muted">jusqu'au {{ dateTime(e.expires_at) }}</div>
                                </td>
                                <td class="text-xs">
                                    <template v-if="e.last_auth_at">
                                        <Badge :tone="e.last_result === 'accept' ? 'green' : 'red'">{{ e.last_result === 'accept' ? 'acceptée' : 'refusée' }}</Badge>
                                        {{ ago(e.last_auth_at) }} <span class="text-muted">· {{ e.last_nas_ip }} {{ e.last_port }}</span>
                                    </template>
                                    <span v-else class="text-muted">jamais</span>
                                </td>
                                <td class="text-right" @click.stop>
                                    <Button v-if="canOperate" size="sm" variant="ghost" :icon="Trash2" title="Supprimer" @click="deleteEndpoint(e)" />
                                </td>
                            </tr>
                        </tbody>
                    </table>
                    <EmptyState v-else :icon="Laptop" title="Aucun device autorisé"
                        text="Ajoutez les adresses MAC autorisées et le VLAN attribué. Les MAC inconnus vus par les switches apparaissent dans le journal RADIUS." />
                </div>
            </template>

            <!-- Utilisateurs -->
            <template v-else-if="tab === 'users'">
                <div class="flex flex-wrap items-center gap-2 p-3">
                    <select v-if="groups.length" v-model="userGroup" class="nm-input w-auto">
                        <option value="">Tous les groupes</option>
                        <option v-for="g in groups" :key="g.id" :value="String(g.id)">{{ g.name }}</option>
                        <option value="none">Sans groupe</option>
                    </select>
                    <div class="flex-1" />
                    <Button v-if="canOperate" variant="primary" :icon="UserPlus" @click="openUser()">Nouvel utilisateur</Button>
                </div>
                <div class="overflow-x-auto">
                    <table v-if="filteredUsers.length" class="nm-table">
                        <thead><tr><SortTh :sort="userSort" k="name">Nom</SortTh><SortTh :sort="userSort" k="contact">Contact</SortTh><SortTh :sort="userSort" k="group">Groupe</SortTh>
                            <SortTh :sort="userSort" k="default_vlan_vid">VLAN par défaut</SortTh><SortTh :sort="userSort" k="endpoints_count">Devices</SortTh><th /></tr></thead>
                        <tbody>
                            <tr v-for="u in userSort.rows.value" :key="u.id" :class="canOperate && 'clickable'" @click="canOperate && openUser(u)">
                                <td class="font-medium">{{ u.name }}</td>
                                <td class="text-muted">{{ [u.email, u.phone].filter(Boolean).join(' · ') || '—' }}</td>
                                <td>
                                    <span v-if="groupOf(u.group_id)" class="inline-flex items-center gap-1.5">
                                        <span class="size-2.5 rounded-full" :style="{ background: groupOf(u.group_id).color }" />{{ groupOf(u.group_id).name }}
                                    </span>
                                    <span v-else class="text-xs text-muted">—</span>
                                </td>
                                <td>{{ vlanLabel(u.default_vlan_vid) }}</td>
                                <td class="tabular-nums">{{ u.endpoints_count }}</td>
                                <td class="text-right" @click.stop><Button v-if="canOperate" size="sm" variant="ghost" :icon="Trash2" @click="deleteUser(u)" /></td>
                            </tr>
                        </tbody>
                    </table>
                    <EmptyState v-else :icon="Users" title="Aucun utilisateur" text="Regroupez les devices par personne ; le VLAN par défaut de l'utilisateur s'applique à ses devices sans VLAN propre." />
                </div>
            </template>

            <!-- Journal -->
            <div v-else-if="tab === 'log'" class="overflow-x-auto">
                <table v-if="log.length" class="nm-table">
                    <thead><tr><SortTh :sort="logSort" k="created_at">Date</SortTh><SortTh :sort="logSort" k="result">Résultat</SortTh>
                        <SortTh :sort="logSort" k="mac_norm">Adresse MAC</SortTh><SortTh :sort="logSort" k="device">Device</SortTh>
                        <SortTh :sort="logSort" k="nas">Équipement</SortTh><SortTh :sort="logSort" k="nas_port">Port</SortTh>
                        <SortTh :sort="logSort" k="vlan">VLAN</SortTh><th /></tr></thead>
                    <tbody>
                        <tr v-for="l in logSort.rows.value" :key="l.id">
                            <td>{{ dateTime(String(l.created_at).replace(' ', 'T') + 'Z') }}</td>
                            <td><span :class="['inline-flex items-center gap-1', l.result === 'accept' ? 'text-ok' : 'text-bad']">
                                <component :is="l.result === 'accept' ? CheckCircle2 : XCircle" class="size-4" />{{ l.result === 'accept' ? 'Accepté' : 'Refusé' }}</span></td>
                            <td class="nm-mono">{{ fmtMac(l.mac_norm) || l.username }}</td>
                            <td>{{ byNorm[l.mac_norm]?.name || '' }}<Badge v-if="!byNorm[l.mac_norm]" tone="amber">inconnu</Badge></td>
                            <td class="nm-mono">{{ l.nas_identifier || l.nas_ip }}</td>
                            <td class="nm-mono">{{ l.nas_port || '—' }}</td>
                            <td>{{ l.vlan && l.vlan !== '0' ? l.vlan : '—' }}</td>
                            <td class="text-right">
                                <Button v-if="canOperate && !byNorm[l.mac_norm] && l.mac_norm" size="sm" :icon="Plus" @click="openEndpoint(null, { mac: fmtMac(l.mac_norm) })">Autoriser</Button>
                            </td>
                        </tr>
                    </tbody>
                </table>
                <EmptyState v-else :icon="ShieldCheck" title="Aucune authentification" text="Activez l'authentification MAC sur des ports (fiche du port) : chaque tentative apparaîtra ici." />
            </div>

            <!-- Paramètres -->
            <div v-else-if="tab === 'settings'" class="grid max-w-3xl gap-5 p-5 sm:grid-cols-2">
                <Field label="Adresse du serveur RADIUS" hint="Adresse que les switches utilisent pour joindre netManager" :error="rs.errors.server">
                    <input v-model="rs.server" class="nm-input nm-mono" />
                </Field>
                <Field label="VLAN des devices inconnus" hint="Vide : les MAC inconnus sont refusés (port bloqué)" :error="rs.errors.default_vlan">
                    <select v-model="rs.default_vlan" class="nm-input">
                        <option :value="null">Refuser l'accès</option>
                        <option v-for="v in vlans" :key="v.vid" :value="v.vid">{{ v.vid }} — {{ v.name }}</option>
                    </select>
                </Field>
                <div class="sm:col-span-2">
                    <span class="nm-label">Secret partagé RADIUS</span>
                    <div class="flex items-center gap-2">
                        <code class="nm-mono rounded-lg border border-line bg-surface-2 px-3 py-2">{{ showSecret ? radius.secret : '••••••••••••••••' }}</code>
                        <Button size="sm" variant="ghost" :icon="showSecret ? EyeOff : Eye" @click="showSecret = !showSecret" />
                    </div>
                    <p class="mt-1 text-xs text-muted">Poussé automatiquement sur les équipements lors de l'activation de l'authentification MAC sur un port. Ports UDP 1812 (authentification) et 1813 (comptabilité).</p>
                </div>
                <div class="sm:col-span-2"><Button variant="primary" :icon="KeyRound" :loading="rs.processing" @click="saveRadius">Enregistrer</Button></div>
            </div>
        </Card>
    </div>

    <Modal :open="epModal" :title="epEditing ? epEditing.name : 'Autoriser un device'" @close="epModal = false">
        <form id="ep-form" class="grid gap-4 sm:grid-cols-2" @submit.prevent="saveEndpoint">
            <Field label="Adresse MAC" :error="ep.errors.mac" hint="Tous formats acceptés (00:11:22…, 0011.2233…, 001122…)">
                <input v-model="ep.mac" list="known-macs" class="nm-input nm-mono" required @change="pickKnown" />
                <datalist id="known-macs">
                    <option v-for="k in known" :key="k.mac" :value="k.mac">{{ k.hostname || k.ip }}</option>
                </datalist>
            </Field>
            <Field label="Nom" :error="ep.errors.name"><input v-model="ep.name" class="nm-input" required /></Field>
            <Field label="Utilisateur">
                <select v-model="ep.network_user_id" class="nm-input">
                    <option :value="null">— Aucun —</option>
                    <option v-for="u in users" :key="u.id" :value="u.id">{{ u.name }}</option>
                </select>
            </Field>
            <Field v-if="groups.length" label="Groupe" :hint="!epEditing && groupOf(ep.group_id) ? 'VLAN et validité pré-remplis d\'après le groupe' : ''">
                <select v-model="ep.group_id" class="nm-input" @change="prefillEndpoint(ep.group_id)">
                    <option :value="null">— Aucun —</option>
                    <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}</option>
                </select>
            </Field>
            <Field label="VLAN attribué" :hint="!ep.vlan_vid && userVlan ? `Vide : VLAN ${userVlan} de l'utilisateur` : 'Vide : VLAN du port'">
                <VlanSelect v-model="ep.vlan_vid" :vlans="vlans" :editable="canOperate"
                    :placeholder="userVlan ? `Celui de l'utilisateur (${userVlan})` : 'Aucun (VLAN du port)'" />
            </Field>
            <Field label="Expiration" hint="Vide : permanent"><input v-model="ep.expires_at" type="datetime-local" class="nm-input" /></Field>
            <Field label="Description"><input v-model="ep.description" class="nm-input" /></Field>
            <div class="sm:col-span-2"><Toggle v-model="ep.enabled" label="Autorisé" description="Désactiver pour bloquer temporairement le device" /></div>
        </form>
        <template #footer>
            <Button @click="epModal = false">Annuler</Button>
            <Button type="submit" form="ep-form" variant="primary" :loading="ep.processing">Enregistrer</Button>
        </template>
    </Modal>

    <Modal :open="userModal" :title="userEditing ? userEditing.name : 'Nouvel utilisateur'" @close="userModal = false">
        <form id="nu-form" class="grid gap-4 sm:grid-cols-2" @submit.prevent="saveUser">
            <Field label="Nom" :error="nu.errors.name" class="sm:col-span-2"><input v-model="nu.name" class="nm-input" required /></Field>
            <Field label="E-mail" :error="nu.errors.email"><input v-model="nu.email" type="email" class="nm-input" /></Field>
            <Field label="Téléphone"><input v-model="nu.phone" class="nm-input" /></Field>
            <Field label="Groupe">
                <select v-model="nu.group_id" class="nm-input" @change="prefillUser(nu.group_id)">
                    <option :value="null">— Aucun —</option>
                    <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}</option>
                </select>
            </Field>
            <Field label="VLAN par défaut" hint="Appliqué à ses devices sans VLAN propre">
                <VlanSelect v-model="nu.default_vlan_vid" :vlans="vlans" :editable="canOperate" />
            </Field>
            <Field label="Notes" class="sm:col-span-2"><textarea v-model="nu.notes" rows="3" class="nm-input" /></Field>
        </form>
        <template #footer>
            <Button @click="userModal = false">Annuler</Button>
            <Button type="submit" form="nu-form" variant="primary" :loading="nu.processing">Enregistrer</Button>
        </template>
    </Modal>
    <Modal :open="bounce.length > 0" title="Appliquer le nouveau VLAN maintenant ?" @close="bounce = []">
        <p class="text-sm">
            Le changement de VLAN s'appliquera à la prochaine connexion du device. Pour l'appliquer tout de suite, netManager
            peut redémarrer le port où il est branché (désactivation, {{ BOUNCE_SECONDS }} s de pause, réactivation) : le device
            se reconnecte et rejoint son nouveau VLAN.
        </p>
        <ul class="mt-4 space-y-2">
            <li v-for="b in bounce" :key="b.interface_id" class="rounded-lg border border-line p-3 text-sm">
                <label class="flex items-start gap-2.5">
                    <input v-model="b.selected" type="checkbox" class="mt-0.5 accent-[var(--nm-primary)]" />
                    <span class="flex-1">
                        <span class="font-medium">{{ b.endpoints.join(', ') }}</span>
                        <span class="text-muted"> — {{ b.device }} · </span><span class="nm-mono">{{ b.interface }}</span>
                        <span v-if="b.others > 0" class="mt-1 block text-xs text-warn">
                            {{ b.others }} autre(s) appareil(s) en ligne sur ce port seront aussi coupés quelques secondes
                        </span>
                        <span v-if="b.state" :class="['mt-1 block text-xs', b.state === 'ok' ? 'text-ok' : b.state === 'run' ? 'text-muted' : 'text-bad']">
                            {{ b.state === 'run' ? 'Redémarrage en cours…' : b.message }}
                        </span>
                    </span>
                </label>
            </li>
        </ul>
        <template #footer>
            <Button @click="bounce = []">{{ bounce.some((b) => b.state === 'ok') ? 'Fermer' : 'Plus tard' }}</Button>
            <Button variant="primary" :icon="RotateCw" :loading="bouncing" :disabled="!bounce.some((b) => b.selected && !b.state)" @click="runBounce">
                Redémarrer {{ bounce.filter((b) => b.selected && !b.state).length > 1 ? 'les ports' : 'le port' }}
            </Button>
        </template>
    </Modal>
</template>
