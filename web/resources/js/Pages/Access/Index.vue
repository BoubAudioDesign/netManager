<script setup>
import { computed, onMounted, ref } from 'vue';
import { Head, router, useForm, usePage } from '@inertiajs/vue3';
import { CheckCircle2, Eye, EyeOff, KeyRound, Laptop, Plus, Search, ShieldCheck, Trash2, UserPlus, Users, XCircle } from 'lucide-vue-next';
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

const props = defineProps({
    tab: String, endpoints: Array, users: Array, log: Array, vlans: Array, known: Array, radius: Object, prefill: Object,
});
const page = usePage();
const role = computed(() => page.props.auth?.user?.role);
const canOperate = computed(() => ['operator', 'admin'].includes(role.value));
const tab = ref(props.tab || 'devices');
const q = ref('');

const fmtMac = (norm) => (norm || '').toUpperCase().match(/.{1,2}/g)?.join(':') || '';
const vlanLabel = (vid) => (vid ? `${vid}${props.vlans.find((v) => v.vid === vid) ? ' · ' + props.vlans.find((v) => v.vid === vid).name : ''}` : '—');
const byNorm = computed(() => Object.fromEntries(props.endpoints.map((e) => [e.mac_norm, e])));
const unknownCount = computed(() => new Set(props.log.filter((l) => !byNorm.value[l.mac_norm] && l.mac_norm).map((l) => l.mac_norm)).size);

const STATUS = { active: ['green', 'Autorisé'], disabled: ['gray', 'Désactivé'], expired: ['amber', 'Expiré'] };

const filteredEndpoints = computed(() => {
    const s = q.value.trim().toLowerCase();
    return props.endpoints.filter((e) => !s || [e.name, e.mac, e.user_name, e.description].some((v) => v && v.toLowerCase().includes(s)));
});

// ------------------------------------------------------------ devices
const epModal = ref(false);
const epEditing = ref(null);
const ep = useForm({ name: '', mac: '', network_user_id: null, vlan_vid: null, enabled: true, expires_at: '', description: '' });
function openEndpoint(e = null, preset = {}) {
    epEditing.value = e;
    ep.clearErrors();
    Object.assign(ep, e
        ? { name: e.name, mac: e.mac, network_user_id: e.network_user_id, vlan_vid: e.vlan_vid, enabled: e.enabled, expires_at: isoToLocal(e.expires_at), description: e.description || '' }
        : { name: '', mac: '', network_user_id: null, vlan_vid: null, enabled: true, expires_at: '', description: '', ...preset });
    epModal.value = true;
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
    user: 'user_name', vlan: 'effective_vlan', auth: 'last_auth_at',
});
const userSort = useSort(() => props.users, 'access-users', { contact: (u) => u.email || u.phone });
const logSort = useSort(() => props.log, 'access-log', {
    device: (l) => byNorm.value[l.mac_norm]?.name, nas: (l) => l.nas_identifier || l.nas_ip,
    vlan: (l) => (l.vlan && l.vlan !== '0' ? Number(l.vlan) : null),
});
const userVlan = computed(() => props.users.find((u) => u.id === ep.network_user_id)?.default_vlan_vid);

// ------------------------------------------------------------ utilisateurs
const userModal = ref(false);
const userEditing = ref(null);
const nu = useForm({ name: '', email: '', phone: '', default_vlan_vid: null, notes: '' });
function openUser(u = null) {
    userEditing.value = u;
    nu.clearErrors();
    Object.assign(nu, u ? { name: u.name, email: u.email || '', phone: u.phone || '', default_vlan_vid: u.default_vlan_vid, notes: u.notes || '' }
        : { name: '', email: '', phone: '', default_vlan_vid: null, notes: '' });
    userModal.value = true;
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
                    <div class="flex-1" />
                    <Button v-if="canOperate" variant="primary" :icon="Plus" @click="openEndpoint()">Autoriser un device</Button>
                </div>
                <div class="overflow-x-auto">
                    <table v-if="filteredEndpoints.length" class="nm-table">
                        <thead><tr><SortTh :sort="endpointSort" k="name">Device</SortTh><SortTh :sort="endpointSort" k="mac">Adresse MAC</SortTh>
                            <SortTh :sort="endpointSort" k="user">Utilisateur</SortTh><SortTh :sort="endpointSort" k="vlan">VLAN</SortTh>
                            <SortTh :sort="endpointSort" k="status">État</SortTh><SortTh :sort="endpointSort" k="auth">Dernière authentification</SortTh><th /></tr></thead>
                        <tbody>
                            <tr v-for="e in endpointSort.rows.value" :key="e.id" :class="canOperate && 'clickable'" @click="canOperate && openEndpoint(e)">
                                <td><div class="font-medium">{{ e.name }}</div><div v-if="e.description" class="text-xs text-muted">{{ e.description }}</div></td>
                                <td class="nm-mono">{{ e.mac }}</td>
                                <td>{{ e.user_name || '—' }}</td>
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
                <div class="flex justify-end p-3"><Button v-if="canOperate" variant="primary" :icon="UserPlus" @click="openUser()">Nouvel utilisateur</Button></div>
                <div class="overflow-x-auto">
                    <table v-if="users.length" class="nm-table">
                        <thead><tr><SortTh :sort="userSort" k="name">Nom</SortTh><SortTh :sort="userSort" k="contact">Contact</SortTh>
                            <SortTh :sort="userSort" k="default_vlan_vid">VLAN par défaut</SortTh><SortTh :sort="userSort" k="endpoints_count">Devices</SortTh><th /></tr></thead>
                        <tbody>
                            <tr v-for="u in userSort.rows.value" :key="u.id" :class="canOperate && 'clickable'" @click="canOperate && openUser(u)">
                                <td class="font-medium">{{ u.name }}</td>
                                <td class="text-muted">{{ [u.email, u.phone].filter(Boolean).join(' · ') || '—' }}</td>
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
            <Field label="VLAN attribué" :hint="!ep.vlan_vid && userVlan ? `Vide : VLAN ${userVlan} de l'utilisateur` : 'Vide : VLAN du port'">
                <select v-model="ep.vlan_vid" class="nm-input">
                    <option :value="null">{{ userVlan ? `Celui de l'utilisateur (${userVlan})` : 'Aucun (VLAN du port)' }}</option>
                    <option v-for="v in vlans" :key="v.vid" :value="v.vid">{{ v.vid }} — {{ v.name }}</option>
                </select>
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
            <Field label="VLAN par défaut" hint="Appliqué à ses devices sans VLAN propre">
                <select v-model="nu.default_vlan_vid" class="nm-input">
                    <option :value="null">— Aucun —</option>
                    <option v-for="v in vlans" :key="v.vid" :value="v.vid">{{ v.vid }} — {{ v.name }}</option>
                </select>
            </Field>
            <Field label="Notes" class="sm:col-span-2"><textarea v-model="nu.notes" rows="3" class="nm-input" /></Field>
        </form>
        <template #footer>
            <Button @click="userModal = false">Annuler</Button>
            <Button type="submit" form="nu-form" variant="primary" :loading="nu.processing">Enregistrer</Button>
        </template>
    </Modal>
</template>
