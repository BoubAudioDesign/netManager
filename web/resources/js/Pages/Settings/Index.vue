<script setup>
import { computed, ref } from 'vue';
import { Head, router, useForm } from '@inertiajs/vue3';
import { KeyRound, Plus, Puzzle, Trash2, Users } from 'lucide-vue-next';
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
import SortTh from '../../Components/ui/SortTh.vue';
import { useSort } from '../../lib/useSort';

const props = defineProps({
    tab: String, settings: Object, devices: Array, credentials: Array, users: Array, plugins: Object,
    snmp: Object, snmpDevices: Array,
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
const snmpSort = useSort(() => props.snmpDevices, 'settings-snmp');
const credSort = useSort(() => props.credentials, 'settings-credentials');
const userSort = useSort(() => props.users, 'settings-users');
const pendingSnmp = computed(() => props.snmpDevices.filter((d) => d.configurable && d.snmp_state !== 'ok').length);
useAutoRefresh(['snmpDevices'], { ms: 10000, paused: () => tab.value !== 'realtime' });

// --- Identifiants
const credModal = ref(false);
const credEditing = ref(null);
const cred = useForm({ name: '', username: 'admin', secret: '', port: null, use_tls: false });
function openCred(c = null) {
    credEditing.value = c;
    cred.clearErrors();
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
const user = useForm({ name: '', email: '', role: 'viewer', password: '' });
const ROLES = { viewer: 'Lecture seule', operator: 'Opérateur', admin: 'Administrateur' };
function openUser(u = null) {
    userEditing.value = u;
    user.clearErrors();
    Object.assign(user, u ? { name: u.name, email: u.email, role: u.role, password: '' } : { name: '', email: '', role: 'operator', password: '' });
    userModal.value = true;
}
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
            <Field label="Client hors ligne après (minutes)" hint="Sans être revu (wifi, table MAC, ARP active) ; au moins deux collectes"
                :error="general.errors.client_offline_minutes">
                <input v-model.number="general.client_offline_minutes" type="number" min="2" class="nm-input" />
            </Field>
            <Field label="Suppression des clients hors ligne (jours, 0 = jamais)" hint="Les clients renommés sont conservés"
                :error="general.errors.client_retention_days">
                <input v-model.number="general.client_retention_days" type="number" min="0" class="nm-input" />
            </Field>
            <div class="sm:col-span-2"><Button type="submit" variant="primary" :loading="general.processing">Enregistrer</Button></div>
        </form>

        <div v-else-if="tab === 'realtime'" class="space-y-6 p-5">
            <p class="max-w-3xl text-sm text-muted">
                Les équipements configurés sont interrogés en SNMP toutes les quelques secondes (état et vitesse des ports,
                trafic, PoE, table MAC, disponibilité). Leurs traps (port connecté / déconnecté, redémarrage) déclenchent
                une mise à jour immédiate. La collecte complète (configuration, VLAN, voisins…) devient alors moins fréquente.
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
                <Field label="Intervalle de sondage SNMP (secondes)" hint="5 à 300 ; 10 s par défaut" :error="snmp.errors.snmp_poll_interval">
                    <input v-model.number="snmp.snmp_poll_interval" type="number" min="5" max="300" class="nm-input" />
                </Field>
                <Field label="Collecte complète des équipements suivis en SNMP (secondes)" hint="Configuration, VLAN, voisins… ; 900 s par défaut" :error="snmp.errors.poll_interval_snmp">
                    <input v-model.number="snmp.poll_interval_snmp" type="number" min="300" class="nm-input" />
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
                    <thead><tr><SortTh :sort="snmpSort" k="name">Équipement</SortTh><SortTh :sort="snmpSort" k="plugin">Plug-in</SortTh>
                        <SortTh :sort="snmpSort" k="snmp_state">Temps réel</SortTh><SortTh :sort="snmpSort" k="snmp_polled_at">Dernier sondage</SortTh>
                        <SortTh :sort="snmpSort" k="snmp_error">Détail</SortTh></tr></thead>
                    <tbody>
                        <tr v-for="d in snmpSort.rows.value" :key="d.id" class="clickable" @click="router.visit(`/devices/${d.id}`)">
                            <td class="font-medium">{{ d.name }} <span class="nm-mono text-xs text-muted">{{ d.host }}</span></td>
                            <td>{{ d.plugin }}</td>
                            <td>
                                <Badge v-if="SNMP_STATES[d.snmp_state]" :tone="SNMP_STATES[d.snmp_state][0]">{{ SNMP_STATES[d.snmp_state][1] }}</Badge>
                                <span v-else-if="['netgear', 'snmp'].includes(d.plugin)" class="text-xs text-muted">SNMP natif, en attente</span>
                                <span v-else-if="d.configurable" class="text-xs text-muted">Non configuré</span>
                                <span v-else class="text-xs text-muted">Non pris en charge</span>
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
                <thead><tr><SortTh :sort="credSort" k="name">Nom</SortTh><SortTh :sort="credSort" k="username">Utilisateur</SortTh>
                    <SortTh :sort="credSort" k="port">Port</SortTh><SortTh :sort="credSort" k="use_tls">Chiffrement</SortTh><th /></tr></thead>
                <tbody>
                    <tr v-for="c in credSort.rows.value" :key="c.id" class="clickable" @click="openCred(c)">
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
            <div class="flex justify-end p-3"><Button variant="primary" :icon="Plus" @click="openUser()">Nouvel utilisateur</Button></div>
            <table v-if="users.length" class="nm-table">
                <thead><tr><SortTh :sort="userSort" k="name">Nom</SortTh><SortTh :sort="userSort" k="email">E-mail</SortTh>
                    <SortTh :sort="userSort" k="role">Rôle</SortTh><th /></tr></thead>
                <tbody>
                    <tr v-for="u in userSort.rows.value" :key="u.id" class="clickable" @click="openUser(u)">
                        <td class="font-medium">{{ u.name }}</td>
                        <td>{{ u.email }}</td>
                        <td><Badge :tone="u.role === 'admin' ? 'blue' : 'gray'">{{ ROLES[u.role] }}</Badge></td>
                        <td class="text-right" @click.stop><Button size="sm" variant="ghost" :icon="Trash2" @click="deleteUser(u)" /></td>
                    </tr>
                </tbody>
            </table>
            <EmptyState v-else :icon="Users" title="Aucun utilisateur" />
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
            <Field label="Utilisateur" :error="cred.errors.username"><input v-model="cred.username" class="nm-input" autocomplete="off" /></Field>
            <Field label="Mot de passe" :hint="credEditing ? 'Vide : inchangé' : ''"><input v-model="cred.secret" type="password" class="nm-input" autocomplete="new-password" /></Field>
            <p class="text-xs text-muted sm:col-span-2">SNMP (Netgear, générique) : mettre la communauté en lecture/écriture dans « Mot de passe » ; port vide = 161.</p>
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
            <Field label="Mot de passe" :error="user.errors.password" :hint="userEditing ? 'Vide : inchangé' : '8 caractères minimum'">
                <input v-model="user.password" type="password" class="nm-input" autocomplete="new-password" />
            </Field>
        </form>
        <template #footer>
            <Button @click="userModal = false">Annuler</Button>
            <Button type="submit" form="user-form" variant="primary" :loading="user.processing">Enregistrer</Button>
        </template>
    </Modal>
</template>
