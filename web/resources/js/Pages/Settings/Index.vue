<script setup>
import { ref } from 'vue';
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

const props = defineProps({ tab: String, settings: Object, devices: Array, credentials: Array, users: Array, plugins: Object });
const tab = ref(props.tab || 'general');

// --- Général
const general = useForm({ ...props.settings });
const saveGeneral = () => general.put('/settings', { preserveScroll: true });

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
            <div class="sm:col-span-2"><Button type="submit" variant="primary" :loading="general.processing">Enregistrer</Button></div>
        </form>

        <template v-else-if="tab === 'credentials'">
            <div class="flex justify-end p-3"><Button variant="primary" :icon="Plus" @click="openCred()">Nouvel identifiant</Button></div>
            <table v-if="credentials.length" class="nm-table">
                <thead><tr><th>Nom</th><th>Utilisateur</th><th>Port</th><th>Chiffrement</th><th /></tr></thead>
                <tbody>
                    <tr v-for="c in credentials" :key="c.id" class="clickable" @click="openCred(c)">
                        <td class="font-medium">{{ c.name }}</td>
                        <td>{{ c.username }}</td>
                        <td>{{ c.port || (c.use_tls ? '8729' : '8728') + ' (défaut API)' }}</td>
                        <td><Badge :tone="c.use_tls ? 'green' : 'gray'">{{ c.use_tls ? 'TLS' : 'Aucun' }}</Badge></td>
                        <td class="text-right" @click.stop><Button size="sm" variant="ghost" :icon="Trash2" @click="deleteCred(c)" /></td>
                    </tr>
                </tbody>
            </table>
            <EmptyState v-else :icon="KeyRound" title="Aucun identifiant" text="Les mots de passe sont chiffrés (libsodium) avec la clé du serveur." />
        </template>

        <template v-else-if="tab === 'users'">
            <div class="flex justify-end p-3"><Button variant="primary" :icon="Plus" @click="openUser()">Nouvel utilisateur</Button></div>
            <table v-if="users.length" class="nm-table">
                <thead><tr><th>Nom</th><th>E-mail</th><th>Rôle</th><th /></tr></thead>
                <tbody>
                    <tr v-for="u in users" :key="u.id" class="clickable" @click="openUser(u)">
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
            <Field label="Port" hint="Vide : 8728 (API) ou 8729 (API-SSL)"><input v-model.number="cred.port" type="number" class="nm-input" /></Field>
            <div class="flex items-end pb-2"><Toggle v-model="cred.use_tls" label="Chiffrement TLS (API-SSL)" /></div>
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
