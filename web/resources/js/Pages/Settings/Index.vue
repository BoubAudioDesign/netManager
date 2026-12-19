<script setup>
import { computed, ref, watch } from 'vue';
import { Head, router, useForm } from '@inertiajs/vue3';
import { KeyRound, Pencil, Plus, Puzzle, Trash2, Users, UsersRound } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Button from '../../Components/ui/Button.vue';
import Tabs from '../../Components/ui/Tabs.vue';
import Field from '../../Components/ui/Field.vue';
import Modal from '../../Components/ui/Modal.vue';
import Toggle from '../../Components/ui/Toggle.vue';
import Badge from '../../Components/ui/Badge.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import { ago } from '../../lib/format';
import { useAutoRefresh } from '../../lib/useAutoRefresh';
import OrderReset from '../../Components/ui/OrderReset.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import SectionRow from '../../Components/ui/SectionRow.vue';
import { useCollapse } from '../../lib/useCollapse';
import VlanSelect from '../../Components/VlanSelect.vue';
import { useSort } from '../../lib/useSort';

const props = defineProps({
    tab: String, settings: Object, devices: Array, credentials: Array, users: Array, plugins: Object,
    snmp: Object, snmpDevices: Array, groups: { type: Array, default: () => [] }, vlans: { type: Array, default: () => [] }, networkUsers: { type: Array, default: () => [] }, endpoints: { type: Array, default: () => [] }, scopeDevices: { type: Array, default: () => [] },
});
const tab = ref(props.tab || 'general');

// --- Général
const general = useForm({ ...props.settings });
const saveGeneral = () => general.put('/settings', { preserveScroll: true });

// --- Temps réel (SNMP)
const snmp = useForm({ ...props.snmp });
const saveSnmp = () => snmp.put('/settings/snmp', { preserveScroll: true });
const snmpBusy = ref(false);
function configureAll(all = false) {
    const n = props.snmpDevices.filter((d) => d.configurable && (all || d.snmp_state !== 'ok')).length;
    if (!n) return;
    if (!confirm(`Configurer l'agent SNMP et les traps sur ${n} équipement(s) ?\n(communauté en lecture seule, traps vers ${props.snmp.snmp_trap_host})`)) return;
    snmpBusy.value = true;
    router.post('/settings/snmp/configure-all', { all }, { preserveScroll: true, onFinish: () => (snmpBusy.value = false) });
}
function generateCommunity() {
    const a = new Uint8Array(8);
    crypto.getRandomValues(a);
    snmp.snmp_community = 'nm' + [...a].map((b) => b.toString(16).padStart(2, '0')).join('');
}
const SNMP_STATES = { ok: ['green', 'Temps réel actif'], configured: ['blue', 'Configuré'], error: ['amber', 'En erreur'] };
// intervalle de sondage propre à un équipement (vide = réglage global)
const POLL_CHOICES = [10, 15, 30, 60, 120, 300];
function setPollInterval(d, value) {
    router.put(`/settings/snmp/devices/${d.id}/interval`, { poll_interval: value ? Number(value) : null }, { preserveScroll: true, preserveState: true });
}
const snmpSort = useSort(() => props.snmpDevices, 'settings-snmp', {}, { reorder: true });
const credSort = useSort(() => props.credentials, 'settings-credentials', {}, { reorder: true });
// comptes : filtre et regroupement par groupe
const groupOf = (id) => props.groups.find((g) => g.id === id);
const userGroup = ref(''); // '' : tous, 'none' : sans groupe, sinon id
const groupedUsers = ref(localStorage.getItem('nm-users-grouped') === '1');
const userFold = useCollapse('settings-users');
const filteredUsers = computed(() => props.users.filter((u) => userGroup.value === '' || (userGroup.value === 'none' ? !u.group_id : u.group_id === Number(userGroup.value))));
const userSort = useSort(() => filteredUsers.value, 'settings-users', { group: (u) => groupOf(u.group_id)?.name || '' }, { reorder: true });
const userSections = computed(() => {
    if (!groupedUsers.value) return [{ key: 'all', group: null, rows: userSort.rows.value }];
    const sections = props.groups.map((g) => ({ key: g.id, group: g, rows: userSort.rows.value.filter((u) => u.group_id === g.id) }));
    sections.push({ key: 'none', group: null, label: 'Sans groupe', rows: userSort.rows.value.filter((u) => !u.group_id) });
    return sections.filter((x) => x.rows.length);
});
function toggleGrouped() {
    groupedUsers.value = !groupedUsers.value;
    localStorage.setItem('nm-users-grouped', groupedUsers.value ? '1' : '0');
}

// --- Groupes
const GROUP_COLORS = ['#2563eb', '#16a34a', '#ea580c', '#9333ea', '#0891b2', '#db2777', '#ca8a04', '#4f46e5', '#64748b', '#dc2626'];
const groupModal = ref(false);
const groupEditing = ref(null);
const grp = useForm({ name: '', color: GROUP_COLORS[0], description: '', default_vlan_vid: null, default_role: null, default_expiry_days: null, devices: [] });
const restrictDevices = ref(false);
function openGroup(g = null) {
    groupEditing.value = g;
    grp.clearErrors();
    Object.assign(grp, g ? { name: g.name, color: g.color, description: g.description || '', default_vlan_vid: g.default_vlan_vid,
        default_role: g.default_role, default_expiry_days: g.default_expiry_days, devices: [...(g.devices || [])] }
        : { name: '', color: GROUP_COLORS[props.groups.length % GROUP_COLORS.length], description: '', default_vlan_vid: null, default_role: null, default_expiry_days: null, devices: [] });
    restrictDevices.value = !!(g?.devices || []).length;
    groupModal.value = true;
}
function toggleDevice(id) {
    grp.devices = grp.devices.includes(id) ? grp.devices.filter((x) => x !== id) : [...grp.devices, id];
}
function saveGroup() {
    const opts = { preserveScroll: true, onSuccess: () => (groupModal.value = false) };
    grp.transform((d) => ({ ...d, devices: restrictDevices.value ? d.devices : [] }));
    groupEditing.value ? grp.put(`/groups/${groupEditing.value.id}`, opts) : grp.post('/groups', opts);
}
function deleteGroup(g) {
    if (confirm(`Supprimer le groupe « ${g.name} » ? Ses membres sont conservés, sans groupe.`)) router.delete(`/groups/${g.id}`, { preserveScroll: true });
}
// membres : listes complètes cochées ; seule l'appartenance change (réglages des membres conservés)
const MEMBER_KINDS = [
    { key: 'users', label: 'Comptes netManager', sub: (x) => x.email },
    { key: 'network_users', label: 'Utilisateurs RADIUS', sub: () => '' },
    { key: 'endpoints', label: 'Devices RADIUS', sub: (x) => x.mac },
];
const memberSource = (key) => ({ users: props.users, network_users: props.networkUsers, endpoints: props.endpoints }[key]);
const membersGroup = ref(null);
const membersKind = ref('users');
const membersSearch = ref('');
const members = ref({ users: [], network_users: [], endpoints: [] });
const membersSaving = ref(false);
function openMembers(g) {
    membersGroup.value = g;
    membersSearch.value = '';
    members.value = Object.fromEntries(MEMBER_KINDS.map((k) => [k.key, memberSource(k.key).filter((x) => x.group_id === g.id).map((x) => x.id)]));
}
const memberRows = computed(() => {
    const s = membersSearch.value.trim().toLowerCase();
    const kind = MEMBER_KINDS.find((k) => k.key === membersKind.value);
    return memberSource(membersKind.value).filter((x) => !s || [x.name, kind.sub(x)].some((v) => v && v.toLowerCase().includes(s)));
});
function toggleMember(id) {
    const list = members.value[membersKind.value];
    members.value[membersKind.value] = list.includes(id) ? list.filter((x) => x !== id) : [...list, id];
}
function saveMembers() {
    membersSaving.value = true;
    router.put(`/groups/${membersGroup.value.id}/members`, members.value, {
        preserveScroll: true, onSuccess: () => (membersGroup.value = null), onFinish: () => (membersSaving.value = false),
    });
}
const deviceName = (id) => props.scopeDevices.find((d) => d.id === id)?.name || `#${id}`;
const pendingSnmp = computed(() => props.snmpDevices.filter((d) => d.configurable && d.snmp_state !== 'ok').length);
useAutoRefresh(['snmpDevices'], { ms: 10000, paused: () => tab.value !== 'realtime' });

// --- Identifiants
const credModal = ref(false);
const credEditing = ref(null);
const cred = useForm({ name: '', username: 'admin', secret: '', port: null, use_tls: false, snmp_community: '', clear_snmp_community: false });
function openCred(c = null) {
    credEditing.value = c;
    cred.clearErrors();
    Object.assign(cred, { snmp_community: '', clear_snmp_community: false });
    Object.assign(cred, c ? { name: c.name, username: c.username, secret: '', port: c.port, use_tls: c.use_tls }
        : { name: '', username: 'admin', secret: '', port: null, use_tls: false });
    credModal.value = true;
}
function saveCred() {
    const opts = { preserveScroll: true, onSuccess: () => (credModal.value = false) };
    credEditing.value ? cred.put(`/credentials/${credEditing.value.id}`, opts) : cred.post('/credentials', opts);
}
function deleteCred(c) {
    if (confirm(`Supprimer l'identifiant « ${c.name} » ?`)) router.delete(`/credentials/${c.id}`, { preserveScroll: true });
}

// --- Utilisateurs
const userModal = ref(false);
const userEditing = ref(null);
const user = useForm({ name: '', email: '', role: 'viewer', group_id: null, password: '' });
const ROLES = { viewer: 'Lecture seule', operator: 'Opérateur', admin: 'Administrateur' };
function openUser(u = null) {
    userEditing.value = u;
    user.clearErrors();
    Object.assign(user, u ? { name: u.name, email: u.email, role: u.role, group_id: u.group_id, password: '' }
        : { name: '', email: '', role: 'operator', group_id: userGroup.value && userGroup.value !== 'none' ? Number(userGroup.value) : null, password: '' });
    userModal.value = true;
}
watch(() => user.group_id, (id) => {
    const role = groupOf(id)?.default_role;
    if (!userEditing.value && role) user.role = role; // nouveau compte : rôle par défaut du groupe
});
function saveUser() {
    const opts = { preserveScroll: true, onSuccess: () => (userModal.value = false) };
    userEditing.value ? user.put(`/users/${userEditing.value.id}`, opts) : user.post('/users', opts);
}
function deleteUser(u) {
    if (confirm(`Supprimer l'utilisateur ${u.email} ?`)) router.delete(`/users/${u.id}`, { preserveScroll: true });
}
</script>

<template>
    <Head title="Paramètres" />
    <Card flush>
        <div class="px-4 pt-2">
            <Tabs v-model="tab" :tabs="[
                { key: 'general', label: 'Découverte & collecte' },
                { key: 'realtime', label: 'Temps réel (SNMP)' },
                { key: 'credentials', label: 'Identifiants', count: credentials.length },
                { key: 'users', label: 'Utilisateurs', count: users.length },
                { key: 'groups', label: 'Groupes', count: groups.length },
                { key: 'plugins', label: 'Plug-ins', count: plugins.plugins.length },
            ]" />
        </div>

        <form v-if="tab === 'general'" class="grid max-w-3xl gap-5 p-5 sm:grid-cols-2" @submit.prevent="saveGeneral">
            <Field label="Routeur principal" hint="Point de départ de la découverte (ARP, DHCP, voisins, CAPsMAN)" :error="general.errors.seed_device_id">
                <select v-model="general.seed_device_id" class="nm-input">
                    <option :value="null">— Aucun —</option>
                    <option v-for="d in devices" :key="d.id" :value="d.id">{{ d.name }} ({{ d.host }})</option>
                </select>
            </Field>
            <Field label="Identifiant par défaut" hint="Utilisé pour les équipements sans identifiant propre">
                <select v-model="general.default_credential_id" class="nm-input">
                    <option :value="null">— Aucun —</option>
                    <option v-for="c in credentials" :key="c.id" :value="c.id">{{ c.name }}</option>
                </select>
            </Field>
            <Field label="Identifiant des bornes à adopter" hint="Vide : admin sans mot de passe (configuration usine)">
                <select v-model="general.ap_default_credential_id" class="nm-input">
                    <option :value="null">admin / (vide)</option>
                    <option v-for="c in credentials" :key="c.id" :value="c.id">{{ c.name }}</option>
                </select>
            </Field>
            <div />
            <Field label="Intervalle de collecte (secondes)" :error="general.errors.poll_interval">
                <input v-model.number="general.poll_interval" type="number" min="30" class="nm-input" />
            </Field>
            <Field label="Intervalle de découverte (secondes, 0 = manuel)" :error="general.errors.discovery_interval">
                <input v-model.number="general.discovery_interval" type="number" min="0" class="nm-input" />
            </Field>
            <Field label="Client hors ligne après (minutes)" hint="Sans être revu (wifi, table MAC, ARP active) alors que son équipement a été relu depuis"
                :error="general.errors.client_offline_minutes">
                <input v-model.number="general.client_offline_minutes" type="number" min="2" class="nm-input" />
            </Field>
            <Field label="Suppression des clients hors ligne (jours, 0 = jamais)" hint="Les clients renommés sont conservés"
                :error="general.errors.client_retention_days">
                <input v-model.number="general.client_retention_days" type="number" min="0" class="nm-input" />
            </Field>
            <div class="sm:col-span-2">
                <Toggle v-model="general.skip_preview" label="Appliquer sans prévisualisation"
                    description="Pour tous les utilisateurs et partout : ports, modification groupée, PoE, VLAN, SNMP, authentification MAC, pare-feu. Les modifications partent dès le clic sur « Appliquer », sans liste des commandes à valider. Les garde-fous (port montant…) restent actifs, et les règles du pare-feu sont toujours copiées avant application." />
            </div>
            <div class="sm:col-span-2">
                <Toggle v-model="general.skip_config_save" label="Ne pas enregistrer automatiquement la configuration"
                    description="Après une modification, les switches HP (Comware, ProCurve) et Netgear n'enregistrent plus leur configuration de démarrage (save / write memory), étape la plus lente. La fiche de l'équipement signale alors « Configuration non enregistrée » : cliquez sur « Enregistrer la config », sinon les changements sont perdus au redémarrage. Sans effet sur MikroTik, qui enregistre de lui-même." />
            </div>
            <div class="sm:col-span-2"><Button type="submit" variant="primary" :loading="general.processing">Enregistrer</Button></div>
        </form>

        <div v-else-if="tab === 'realtime'" class="space-y-6 p-5">
            <p class="max-w-3xl text-sm text-muted" title="État et vitesse des ports, trafic, PoE, table MAC, disponibilité ; traps (port connecté / déconnecté, redémarrage) traités aussitôt. La collecte complète (configuration, VLAN, voisins…) devient alors moins fréquente.">
                Sondage SNMP toutes les quelques secondes et traps des équipements configurés.
            </p>
            <form class="grid max-w-3xl gap-5 sm:grid-cols-2" @submit.prevent="saveSnmp">
                <Field label="Communauté SNMP (lecture seule)" hint="Propre à netManager ; à reconfigurer sur les équipements si elle change" :error="snmp.errors.snmp_community">
                    <div class="flex gap-2">
                        <input v-model="snmp.snmp_community" class="nm-input nm-mono" autocomplete="off" />
                        <Button type="button" size="sm" @click="generateCommunity">Générer</Button>
                    </div>
                </Field>
                <Field label="Adresse de réception des traps" hint="Adresse de ce serveur vue par les équipements (UDP 162)" :error="snmp.errors.snmp_trap_host">
                    <input v-model="snmp.snmp_trap_host" class="nm-input nm-mono" />
                </Field>
                <Field label="Intervalle de sondage SNMP (secondes)" :error="snmp.errors.snmp_poll_interval"
                    hint="10 à 300 ; 10 s par défaut. Chaque sondage enregistre un point de trafic. Réglable par équipement dans le tableau ci-dessous">
                    <input v-model.number="snmp.snmp_poll_interval" type="number" min="10" max="300" class="nm-input" />
                </Field>
                <Field label="Conservation des points bruts (heures)" :error="snmp.errors.stats_raw_hours"
                    hint="1 à 168 ; 24 h par défaut. Ensuite : moyennes et pics par 5 min (8 jours), par heure (90 jours), par jour (2 ans)">
                    <input v-model.number="snmp.stats_raw_hours" type="number" min="1" max="168" class="nm-input" />
                </Field>
                <Field label="Collecte complète des équipements suivis en SNMP (secondes)" hint="Configuration, VLAN, voisins… ; 900 s par défaut" :error="snmp.errors.poll_interval_snmp">
                    <input v-model.number="snmp.poll_interval_snmp" type="number" min="300" class="nm-input" />
                </Field>
                <Field label="Contrôle de liaison (secondes)" :error="snmp.errors.link_check_seconds"
                    hint="Durée sans aucun octet reçu (ou émis) avant de signaler un câble suspect ; 10 à 3600, 30 s par défaut. Jamais plus court que le rafraîchissement des compteurs (sondage SNMP ou collecte)">
                    <input v-model.number="snmp.link_check_seconds" type="number" min="10" max="3600" class="nm-input" />
                </Field>
                <div class="sm:col-span-2"><Button type="submit" variant="primary" :loading="snmp.processing">Enregistrer</Button></div>
            </form>

            <div class="space-y-2">
                <div class="flex flex-wrap items-center gap-2">
                    <span class="nm-label mb-0">Équipements</span>
                    <Button size="sm" variant="primary" :disabled="!pendingSnmp" :loading="snmpBusy" @click="configureAll(false)">
                        Configurer les {{ pendingSnmp }} équipement(s) non suivis
                    </Button>
                    <Button size="sm" variant="ghost" :loading="snmpBusy" @click="configureAll(true)">Tout reconfigurer</Button>
                </div>
                <table class="nm-table rounded-lg border border-line">
                    <OrderReset :sort="snmpSort" />
                    <thead><tr><SortTh :sort="snmpSort" k="name">Équipement</SortTh><SortTh :sort="snmpSort" k="plugin">Plug-in</SortTh>
                        <SortTh :sort="snmpSort" k="snmp_state">Temps réel</SortTh><SortTh :sort="snmpSort" k="poll_interval">Intervalle</SortTh>
                        <SortTh :sort="snmpSort" k="snmp_polled_at">Dernier sondage</SortTh>
                        <SortTh :sort="snmpSort" k="snmp_error">Détail</SortTh></tr></thead>
                    <tbody>
                        <tr v-for="d in snmpSort.rows.value" :key="d.id" v-bind="snmpSort.dragRow(d)" class="clickable" @click="router.visit(`/devices/${d.id}`)">
                            <td class="font-medium">{{ d.name }} <span class="nm-mono text-xs text-muted">{{ d.host }}</span></td>
                            <td>{{ d.plugin }}</td>
                            <td>
                                <Badge v-if="SNMP_STATES[d.snmp_state]" :tone="SNMP_STATES[d.snmp_state][0]">{{ SNMP_STATES[d.snmp_state][1] }}</Badge>
                                <span v-else-if="['netgear', 'snmp'].includes(d.plugin)" class="text-xs text-muted">SNMP natif, en attente</span>
                                <span v-else-if="d.configurable" class="text-xs text-muted">Non configuré</span>
                                <span v-else class="text-xs text-muted">Non pris en charge</span>
                            </td>
                            <td @click.stop>
                                <select :value="d.poll_interval ?? ''" class="nm-input h-7 w-auto py-0 text-xs" title="Intervalle de sondage SNMP de cet équipement"
                                    @change="setPollInterval(d, $event.target.value)">
                                    <option value="">Défaut ({{ props.snmp.snmp_poll_interval }} s)</option>
                                    <option v-for="s in POLL_CHOICES" :key="s" :value="s">{{ s < 60 ? `${s} s` : `${s / 60} min` }}</option>
                                </select>
                            </td>
                            <td>{{ d.snmp_polled_at ? ago(d.snmp_polled_at) : '—' }}</td>
                            <td class="max-w-80 truncate text-xs text-warn" :title="d.snmp_error">{{ d.snmp_state === 'error' ? d.snmp_error : '' }}</td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </div>

        <template v-else-if="tab === 'credentials'">
            <div class="flex justify-end p-3"><Button variant="primary" :icon="Plus" @click="openCred()">Nouvel identifiant</Button></div>
            <table v-if="credentials.length" class="nm-table">
                <OrderReset :sort="credSort" />
                <thead><tr><SortTh :sort="credSort" k="name">Nom</SortTh><SortTh :sort="credSort" k="username">Utilisateur</SortTh>
                    <SortTh :sort="credSort" k="port">Port</SortTh><SortTh :sort="credSort" k="use_tls">Chiffrement</SortTh><th /></tr></thead>
                <tbody>
                    <tr v-for="c in credSort.rows.value" :key="c.id" v-bind="credSort.dragRow(c)" class="clickable" @click="openCred(c)">
                        <td class="font-medium">{{ c.name }}</td>
                        <td>{{ c.username }}</td>
                        <td>{{ c.port || 'défaut' }}</td>
                        <td><Badge :tone="c.use_tls ? 'green' : 'gray'">{{ c.use_tls ? 'TLS' : '—' }}</Badge></td>
                        <td class="text-right" @click.stop><Button size="sm" variant="ghost" :icon="Trash2" @click="deleteCred(c)" /></td>
                    </tr>
                </tbody>
            </table>
            <EmptyState v-else :icon="KeyRound" title="Aucun identifiant" text="Les mots de passe sont chiffrés (libsodium) avec la clé du serveur." />
        </template>

        <template v-else-if="tab === 'users'">
            <div class="flex flex-wrap items-center gap-2 p-3">
                <select v-model="userGroup" class="nm-input w-auto">
                    <option value="">Tous les groupes</option>
                    <option v-for="g in groups" :key="g.id" :value="String(g.id)">{{ g.name }}</option>
                    <option value="none">Sans groupe</option>
                </select>
                <Button v-if="groups.length" size="sm" :variant="groupedUsers ? 'primary' : 'secondary'" :icon="UsersRound" @click="toggleGrouped">Regrouper par groupe</Button>
                <div class="flex-1" />
                <Button variant="primary" :icon="Plus" @click="openUser()">Nouvel utilisateur</Button>
            </div>
            <table v-if="filteredUsers.length" class="nm-table">
                <OrderReset :sort="userSort" />
                <thead><tr><SortTh :sort="userSort" k="name">Nom</SortTh><SortTh :sort="userSort" k="email">E-mail</SortTh>
                    <SortTh :sort="userSort" k="role">Rôle</SortTh><SortTh :sort="userSort" k="group">Groupe</SortTh><th /></tr></thead>
                <tbody v-for="sec in userSections" :key="sec.key">
                    <SectionRow v-if="groupedUsers" :colspan="5" :label="sec.group?.name || sec.label" :count="sec.rows.length"
                        :color="sec.group?.color || '#94a3b8'" :collapsed="userFold.isCollapsed(sec.key)"
                        @toggle="userFold.toggle(sec.key)" @toggle-all="userFold.toggleAll(userSections.map((x) => x.key))" />
                    <tr v-for="u in (groupedUsers && userFold.isCollapsed(sec.key) ? [] : sec.rows)" :key="u.id" v-bind="userSort.dragRow(u)" class="clickable" @click="openUser(u)">
                        <td class="font-medium">{{ u.name }}</td>
                        <td>{{ u.email }}</td>
                        <td><Badge :tone="u.role === 'admin' ? 'blue' : 'gray'">{{ ROLES[u.role] }}</Badge></td>
                        <td>
                            <span v-if="groupOf(u.group_id)" class="inline-flex items-center gap-1.5 text-sm">
                                <span class="size-2.5 rounded-full" :style="{ background: groupOf(u.group_id).color }" />{{ groupOf(u.group_id).name }}
                            </span>
                            <span v-else class="text-xs text-muted">—</span>
                        </td>
                        <td class="text-right" @click.stop><Button size="sm" variant="ghost" :icon="Trash2" @click="deleteUser(u)" /></td>
                    </tr>
                </tbody>
            </table>
            <EmptyState v-else :icon="Users" title="Aucun utilisateur" />
        </template>

        <template v-else-if="tab === 'groups'">
            <div class="flex flex-wrap items-center gap-2 p-3 text-xs text-muted">
                Un groupe classe les comptes netManager et les utilisateurs RADIUS, peut donner un VLAN par défaut à ses utilisateurs RADIUS,
                et peut limiter les équipements que ses comptes modifient (les administrateurs ne sont jamais limités).
                <div class="flex-1" />
                <Button variant="primary" :icon="Plus" @click="openGroup()">Nouveau groupe</Button>
            </div>
            <div v-if="groups.length" class="grid grid-cols-[repeat(auto-fill,minmax(16rem,20rem))] gap-3 px-3 pb-4">
                <div v-for="g in groups" :key="g.id" class="rounded-xl border border-line p-3" :style="{ borderTop: `4px solid ${g.color}` }">
                    <div class="flex items-center gap-2">
                        <span class="size-2.5 rounded-full" :style="{ background: g.color }" />
                        <span class="font-semibold">{{ g.name }}</span>
                        <div class="flex-1" />
                        <Button size="sm" variant="ghost" :icon="Users" title="Membres" @click="openMembers(g)" />
                        <Button size="sm" variant="ghost" :icon="Pencil" title="Modifier" @click="openGroup(g)" />
                        <Button size="sm" variant="ghost" :icon="Trash2" title="Supprimer" @click="deleteGroup(g)" />
                    </div>
                    <p v-if="g.description" class="mt-1 text-xs text-muted">{{ g.description }}</p>
                    <dl class="mt-2 space-y-1 text-xs">
                        <div class="flex gap-2"><dt class="text-muted">Membres</dt>
                            <dd><button type="button" class="text-primary hover:underline" @click="openMembers(g)">{{ g.users_count }} compte(s), {{ g.network_users_count }} utilisateur(s) et {{ g.endpoints_count }} device(s) RADIUS</button></dd></div>
                        <div class="flex gap-2"><dt class="text-muted">Par défaut</dt>
                            <dd>{{ [g.default_role && ROLES[g.default_role], g.default_vlan_vid && `VLAN ${g.default_vlan_vid}`, g.default_expiry_days && `validité ${g.default_expiry_days} j`].filter(Boolean).join(' · ') || '—' }}</dd></div>
                        <div class="flex gap-2"><dt class="shrink-0 text-muted">Équipements</dt>
                            <dd>{{ (g.devices || []).length ? g.devices.map(deviceName).join(', ') : 'tous' }}</dd></div>
                    </dl>
                </div>
            </div>
            <EmptyState v-else :icon="UsersRound" title="Aucun groupe" text="Exemples : « Équipe technique », « Profs », « Stagiaires »." />
        </template>

        <div v-else class="p-4">
            <p v-if="plugins.unreachable" class="mb-3 rounded-lg bg-warn/15 p-3 text-sm text-warn">
                Moteur Python injoignable : le catalogue des plug-ins ne peut pas être affiché.
            </p>
            <div class="grid gap-3 md:grid-cols-2">
                <div v-for="p in plugins.plugins" :key="p.name" class="rounded-lg border border-line p-4">
                    <div class="flex items-center gap-2">
                        <Puzzle class="size-4 text-primary" />
                        <span class="font-semibold">{{ p.name }}</span>
                        <Badge>v{{ p.version }}</Badge>
                    </div>
                    <p class="mt-1 text-xs text-muted">{{ p.description }}</p>
                    <div class="mt-2 flex flex-wrap gap-1"><Badge v-for="c in p.capabilities" :key="c" tone="blue">{{ c }}</Badge></div>
                </div>
            </div>
            <div v-for="(err, name) in plugins.errors" :key="name" class="mt-3 rounded-lg bg-bad/10 p-3 text-sm text-bad">{{ name }} : {{ err }}</div>
            <p class="mt-4 text-xs text-muted">Installation : déposer le dossier du plug-in (avec son manifest.yaml) dans <code class="nm-mono">engine/plugins/</code> puis redémarrer le moteur.</p>
        </div>
    </Card>

    <Modal :open="credModal" :title="credEditing ? `Identifiant « ${credEditing.name} »` : 'Nouvel identifiant'" @close="credModal = false">
        <form id="cred-form" class="grid gap-4 sm:grid-cols-2" @submit.prevent="saveCred">
            <Field label="Nom" :error="cred.errors.name" class="sm:col-span-2"><input v-model="cred.name" class="nm-input" required /></Field>
            <Field label="Utilisateur" hint="Vide pour un équipement SNMP seul (communauté dans « Mot de passe »)" :error="cred.errors.username"><input v-model="cred.username" class="nm-input" autocomplete="off" /></Field>
            <Field label="Mot de passe" :hint="credEditing ? 'Vide : inchangé' : ''"><input v-model="cred.secret" type="password" class="nm-input" autocomplete="new-password" /></Field>
            <Field label="Communauté SNMP (facultatif)" class="sm:col-span-2"
                :hint="credEditing?.has_snmp_community ? 'Définie — vide : inchangée' : 'Netgear S350 : utilisateur / mot de passe = compte SSH (configuration), communauté = lecture SNMP (temps réel)'">
                <div class="flex items-center gap-2">
                    <input v-model="cred.snmp_community" type="password" class="nm-input" autocomplete="off" :disabled="cred.clear_snmp_community" />
                    <label v-if="credEditing?.has_snmp_community" class="flex shrink-0 items-center gap-1 text-xs text-muted">
                        <input v-model="cred.clear_snmp_community" type="checkbox" class="accent-[var(--nm-primary)]" /> supprimer
                    </label>
                </div>
            </Field>
            <Field label="Port" hint="Vide : MikroTik 8728/8729, HP 22 (SSH), SNMP 161. 23 = Telnet."><input v-model.number="cred.port" type="number" class="nm-input" /></Field>
            <div class="flex items-end pb-2"><Toggle v-model="cred.use_tls" label="TLS (API-SSL MikroTik)" /></div>
        </form>
        <template #footer>
            <Button @click="credModal = false">Annuler</Button>
            <Button type="submit" form="cred-form" variant="primary" :loading="cred.processing">Enregistrer</Button>
        </template>
    </Modal>

    <Modal :open="userModal" :title="userEditing ? userEditing.email : 'Nouvel utilisateur'" @close="userModal = false">
        <form id="user-form" class="grid gap-4 sm:grid-cols-2" @submit.prevent="saveUser">
            <Field label="Nom" :error="user.errors.name"><input v-model="user.name" class="nm-input" required /></Field>
            <Field label="E-mail" :error="user.errors.email"><input v-model="user.email" type="email" class="nm-input" required /></Field>
            <Field label="Rôle" :error="user.errors.role">
                <select v-model="user.role" class="nm-input"><option v-for="(l, k) in ROLES" :key="k" :value="k">{{ l }}</option></select>
            </Field>
            <Field label="Groupe" :error="user.errors.group_id">
                <select v-model="user.group_id" class="nm-input">
                    <option :value="null">— Aucun —</option>
                    <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}</option>
                </select>
            </Field>
            <p v-if="user.role !== 'admin' && groupOf(user.group_id)?.devices?.length" class="self-end text-xs text-warn">
                Limité à : {{ groupOf(user.group_id).devices.map(deviceName).join(', ') }}
            </p>
            <div v-else />
            <Field label="Mot de passe" :error="user.errors.password" :hint="userEditing ? 'Vide : inchangé' : '8 caractères minimum'">
                <input v-model="user.password" type="password" class="nm-input" autocomplete="new-password" />
            </Field>
        </form>
        <template #footer>
            <Button @click="userModal = false">Annuler</Button>
            <Button type="submit" form="user-form" variant="primary" :loading="user.processing">Enregistrer</Button>
        </template>
    </Modal>

    <Modal :open="groupModal" :title="groupEditing ? `Groupe « ${groupEditing.name} »` : 'Nouveau groupe'" width="max-w-2xl" @close="groupModal = false">
        <form id="group-form" class="grid gap-4 sm:grid-cols-2" @submit.prevent="saveGroup">
            <Field label="Nom" :error="grp.errors.name"><input v-model="grp.name" class="nm-input" required maxlength="64" /></Field>
            <Field label="Couleur">
                <div class="flex flex-wrap gap-2">
                    <button v-for="c in GROUP_COLORS" :key="c" type="button" :class="['size-7 rounded-full ring-offset-2 ring-offset-surface', grp.color === c && 'ring-2 ring-fg']"
                        :style="{ background: c }" @click="grp.color = c" />
                </div>
            </Field>
            <Field label="Description" class="sm:col-span-2"><input v-model="grp.description" class="nm-input" maxlength="255" /></Field>
            <div class="nm-label sm:col-span-2" title="Pré-remplies à la création d'un membre du groupe (modifiables). Les membres existants ne sont jamais modifiés.">Valeurs par défaut des nouveaux membres</div>
            <Field label="VLAN (utilisateurs et devices RADIUS)" :error="grp.errors.default_vlan_vid" class="sm:col-span-2">
                <VlanSelect v-model="grp.default_vlan_vid" :vlans="vlans" />
            </Field>
            <Field label="Rôle (comptes netManager)" :error="grp.errors.default_role">
                <select v-model="grp.default_role" class="nm-input">
                    <option :value="null">— Aucun —</option>
                    <option v-for="(l, k) in ROLES" :key="k" :value="k">{{ l }}</option>
                </select>
            </Field>
            <Field label="Validité des devices RADIUS (jours)" hint="Vide : permanent" :error="grp.errors.default_expiry_days">
                <input v-model.number="grp.default_expiry_days" type="number" min="1" max="3650" class="nm-input" placeholder="—" />
            </Field>
            <div class="sm:col-span-2">
                <Toggle v-model="restrictDevices" label="Limiter les équipements modifiables" description="Les comptes non administrateurs du groupe ne pourront agir que sur les équipements cochés (consultation inchangée)" />
                <div v-if="restrictDevices" class="mt-3 flex max-h-56 flex-wrap gap-1.5 overflow-y-auto">
                    <button v-for="d in scopeDevices" :key="d.id" type="button" @click="toggleDevice(d.id)"
                        :class="['rounded-md border px-2 py-1 text-xs transition', grp.devices.includes(d.id) ? 'border-transparent text-white' : 'border-line hover:border-primary']"
                        :style="grp.devices.includes(d.id) ? { background: grp.color } : {}">
                        {{ d.name }} <span class="opacity-60">{{ d.role }}</span>
                    </button>
                </div>
                <p v-if="restrictDevices && !grp.devices.length" class="mt-2 text-xs text-warn">Aucun équipement coché : le groupe ne sera pas limité.</p>
            </div>
        </form>
        <template #footer>
            <a v-if="groupEditing" :href="`/router?tab=qos&new=group:${groupEditing.id}`" class="mr-auto self-center text-sm text-primary hover:underline"
                title="Limite de débit ou priorité partagée par les appareils du groupe, sur le routeur">Limiter / prioriser…</a>
            <Button @click="groupModal = false">Annuler</Button>
            <Button type="submit" form="group-form" variant="primary" :loading="grp.processing">Enregistrer</Button>
        </template>
    </Modal>

    <Modal :open="!!membersGroup" :title="membersGroup ? `Membres de « ${membersGroup.name} »` : ''" width="max-w-2xl" @close="membersGroup = null">
        <div v-if="membersGroup" class="space-y-3">
            <div class="flex flex-wrap gap-1 rounded-lg border border-line p-0.5 text-sm">
                <button v-for="k in MEMBER_KINDS" :key="k.key" type="button" @click="membersKind = k.key"
                    :class="['flex-1 rounded-md px-3 py-1', membersKind === k.key ? 'bg-primary text-white' : 'text-muted hover:text-fg']">
                    {{ k.label }} <span class="opacity-70">({{ members[k.key].length }})</span>
                </button>
            </div>
            <input v-model="membersSearch" class="nm-input" placeholder="Rechercher…" />
            <ul title="Cocher un élément d'un autre groupe le déplace dans celui-ci. Seule l'appartenance change : VLAN, rôle, validité… restent inchangés." class="max-h-80 divide-y divide-line overflow-y-auto rounded-lg border border-line text-sm">
                <li v-for="x in memberRows" :key="x.id">
                    <label class="flex cursor-pointer items-center gap-3 px-3 py-1.5 hover:bg-hover">
                        <input type="checkbox" class="accent-[var(--nm-primary)]" :checked="members[membersKind].includes(x.id)" @change="toggleMember(x.id)" />
                        <span class="min-w-0 flex-1 truncate">{{ x.name }} <span class="nm-mono text-xs text-muted">{{ MEMBER_KINDS.find((k) => k.key === membersKind).sub(x) }}</span></span>
                        <span v-if="x.group_id && x.group_id !== membersGroup.id && groupOf(x.group_id)" class="inline-flex items-center gap-1 text-xs text-muted">
                            <span class="size-2 rounded-full" :style="{ background: groupOf(x.group_id).color }" />{{ groupOf(x.group_id).name }}
                        </span>
                    </label>
                </li>
                <li v-if="!memberRows.length" class="px-3 py-2 text-xs text-muted">Aucun élément.</li>
            </ul>
        </div>
        <template #footer>
            <Button @click="membersGroup = null">Annuler</Button>
            <Button variant="primary" :loading="membersSaving" @click="saveMembers">Enregistrer</Button>
        </template>
    </Modal>
</template>
