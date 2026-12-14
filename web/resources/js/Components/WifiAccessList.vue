<script setup>
import { computed, ref, watch } from 'vue';
import { usePage } from '@inertiajs/vue3';
import { AlertTriangle, CheckCircle2, Eye, Plus, Trash2 } from 'lucide-vue-next';
import Modal from './ui/Modal.vue';
import Button from './ui/Button.vue';
import ChangeList from './ChangeList.vue';
import { http } from '../lib/api';
import { useJobFlow } from '../lib/useJobFlow';

/**
 * Liste blanche / noire d'un SSID, ou règles communes à tous les SSID d'un contrôleur (target.ssid = null).
 * La liste affichée est l'image de la liste d'accès CAPsMAN relue à la dernière collecte (le routeur fait foi).
 */
const props = defineProps({
    target: { type: Object, default: null }, // { controller: { id, name }, ssid: string | null }
    rules: { type: Array, default: () => [] }, // règles du contrôleur, dans l'ordre du routeur
    choices: { type: Array, default: () => [] }, // [{ mac, name }] proposés à l'ajout
});
const emit = defineEmits(['close']);

const page = usePage();
const canEdit = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const MAC_RE = /^[0-9A-F]{2}([:-][0-9A-F]{2}){5}$/i;
const MODES = [
    ['none', 'Aucune', 'Aucun filtrage par adresse MAC : la liste de ce SSID est retirée du routeur.'],
    ['allow', 'Liste blanche', 'Seuls les appareils listés peuvent se connecter, même sur un réseau ouvert. Les autres sont refusés.'],
    ['deny', 'Liste noire', 'Les appareils listés sont refusés ; tous les autres peuvent se connecter.'],
];

const ssid = computed(() => props.target?.ssid ?? null);
const global = computed(() => props.target && ssid.value === null);
// règles que netManager gère pour cette liste : même SSID, sans critère avancé ni blocage d'expiration
const scope = computed(() => props.rules.filter((r) => (r.ssid ?? null) === ssid.value && !r.conditions && !r.expiry));
const advanced = computed(() => props.rules.filter((r) => (r.ssid ?? null) === ssid.value && r.conditions));
const common = computed(() => (global.value ? [] : props.rules.filter((r) => r.ssid === null && r.mac && !r.conditions)));
const names = computed(() => Object.fromEntries(props.choices.map((c) => [c.mac, c.name])));

const mode = ref('none');
const entries = ref([]);
const newMac = ref('');
const newComment = ref('');
const addError = ref('');
let snapshot = '';

function load() {
    const macRules = scope.value.filter((r) => r.mac);
    if (global.value) mode.value = 'list';
    else if (scope.value.some((r) => !r.mac && r.action === 'reject') || macRules.some((r) => r.action === 'accept')) mode.value = 'allow';
    else mode.value = macRules.length ? 'deny' : 'none';
    entries.value = macRules.map((r) => ({ mac: r.mac, name: r.name, comment: r.comment || '', enabled: !r.disabled, action: r.action }));
    newMac.value = newComment.value = addError.value = '';
    snapshot = state();
}
const state = () => JSON.stringify([mode.value, entries.value.map((e) => [e.mac, e.comment, e.enabled, global.value ? e.action : null])]);
const dirty = computed(() => state() !== snapshot);

const flow = useJobFlow({ successMessage: 'Liste d\'accès wifi appliquée.', reloadOnly: ['accessRules'], onApplied: () => emit('close') });
watch(() => props.target, (t) => { if (t) { load(); flow.reset(); } }, { immediate: true });
watch([mode, entries], () => { if (flow.state.value === 'preview') flow.reset(); }, { deep: true });

function add() {
    const raw = newMac.value.trim();
    const found = props.choices.find((c) => c.mac === raw.toUpperCase() || c.name.toLowerCase() === raw.toLowerCase());
    const mac = (found?.mac || raw).toUpperCase().replaceAll('-', ':');
    if (!MAC_RE.test(mac)) { addError.value = 'Adresse MAC invalide (ex. 4C:C9:5E:33:55:94).'; return; }
    if (entries.value.some((e) => e.mac === mac)) { addError.value = 'Appareil déjà dans la liste.'; return; }
    entries.value.push({ mac, name: names.value[mac] || null, comment: newComment.value.trim(), enabled: true,
        action: global.value ? 'accept' : (mode.value === 'deny' ? 'reject' : 'accept') });
    newMac.value = newComment.value = addError.value = '';
}

function preview() {
    flow.preview((dry) => http.post('/wifi/access-list', {
        controller_device_id: props.target.controller.id, ssid: ssid.value, mode: mode.value, dry_run: dry,
        entries: entries.value.map(({ mac, comment, enabled, action }) => ({ mac, comment, enabled, action })),
    }));
}

const title = computed(() => (global.value ? `Règles communes à tous les SSID — ${props.target?.controller?.name}` : `Liste d'accès « ${ssid.value} »`));
</script>

<template>
    <Modal :open="!!target" :title="title" width="max-w-3xl" @close="emit('close')">
        <fieldset :disabled="!canEdit || flow.state.value === 'applying'" class="space-y-4">
            <template v-if="!global">
                <div class="inline-flex rounded-lg border border-line p-0.5 text-sm">
                    <button v-for="m in MODES" :key="m[0]" type="button"
                        :class="['rounded-md px-3 py-1', mode === m[0] ? 'bg-primary text-white' : 'text-muted hover:text-fg']" @click="mode = m[0]">{{ m[1] }}</button>
                </div>
                <p class="text-sm text-muted">{{ MODES.find((m) => m[0] === mode)[2] }}</p>
            </template>
            <p v-else class="text-sm text-muted">
                Appareils autorisés ou refusés sur tous les SSID du contrôleur. Une autorisation commune laisse passer l'appareil
                y compris sur les SSID en liste blanche.
            </p>

            <template v-if="mode !== 'none'">
                <div class="overflow-x-auto rounded-lg border border-line">
                    <table class="nm-table">
                        <thead><tr><th>Appareil</th><th>MAC</th><th>Commentaire</th><th v-if="global">Action</th><th>Active</th><th /></tr></thead>
                        <tbody>
                            <tr v-for="(e, i) in entries" :key="e.mac" :class="!e.enabled && 'opacity-55'">
                                <td>{{ e.name || names[e.mac] || '—' }}</td>
                                <td class="nm-mono text-xs">{{ e.mac }}</td>
                                <td><input v-model="e.comment" class="nm-input py-1 text-sm" maxlength="120" /></td>
                                <td v-if="global">
                                    <select v-model="e.action" class="nm-input py-1 text-sm"><option value="accept">Autoriser</option><option value="reject">Refuser</option></select>
                                </td>
                                <td><input v-model="e.enabled" type="checkbox" class="size-4" :title="e.enabled ? 'Règle active' : 'Règle désactivée (conservée)'" /></td>
                                <td class="text-right"><Button v-if="canEdit" size="sm" variant="ghost" :icon="Trash2" title="Retirer de la liste" @click="entries.splice(i, 1)" /></td>
                            </tr>
                            <tr v-if="!entries.length"><td :colspan="global ? 6 : 5" class="text-center text-sm text-muted">
                                {{ mode === 'allow' ? 'Liste vide : plus aucun appareil ne pourra se connecter à ce SSID.' : 'Aucun appareil dans la liste.' }}
                            </td></tr>
                        </tbody>
                    </table>
                </div>
                <form v-if="canEdit" class="flex flex-wrap items-start gap-2" @submit.prevent="add">
                    <div class="min-w-64 flex-1">
                        <input v-model="newMac" list="wifi-acl-choices" class="nm-input" placeholder="Adresse MAC ou appareil connu" @input="addError = ''" />
                        <datalist id="wifi-acl-choices">
                            <option v-for="c in choices" :key="c.mac" :value="c.mac">{{ c.name }}</option>
                        </datalist>
                        <span v-if="addError" class="mt-1 block text-xs text-bad">{{ addError }}</span>
                    </div>
                    <input v-model="newComment" class="nm-input w-56" placeholder="Commentaire (facultatif)" maxlength="120" />
                    <Button type="submit" :icon="Plus">Ajouter</Button>
                </form>
            </template>

            <div v-if="common.length && mode === 'allow'" class="text-xs text-muted">
                <span class="font-medium">Règles communes à tous les SSID</span> (s'appliquent aussi ici) :
                {{ common.map((r) => `${r.name || r.mac} (${r.action === 'reject' ? 'refusé' : 'autorisé'})`).join(', ') }}
            </div>
            <p v-if="advanced.length" class="text-xs text-muted">
                {{ advanced.length }} règle(s) avec critères avancés (interface, horaire, signal) : conservées telles quelles, à modifier sur le routeur.
            </p>
        </fieldset>

        <div v-if="canEdit" class="mt-4 space-y-3">
            <div v-if="flow.state.value === 'error'" class="flex gap-2 rounded-lg bg-bad/10 p-3 text-sm text-bad"><AlertTriangle class="size-4 shrink-0" />{{ flow.error.value }}</div>
            <ChangeList v-if="flow.state.value === 'preview' && flow.changes.value.length" :changes="flow.changes.value" />
            <p v-if="flow.state.value === 'preview' && !flow.changes.value.length" class="flex items-center gap-2 text-sm text-ok"><CheckCircle2 class="size-4" /> Rien à modifier : le routeur est déjà à jour.</p>
        </div>
        <template #footer>
            <Button @click="emit('close')">{{ canEdit ? 'Annuler' : 'Fermer' }}</Button>
            <template v-if="canEdit">
                <Button v-if="flow.state.value !== 'preview'" variant="primary" :icon="Eye" :disabled="!dirty"
                    :loading="flow.state.value === 'previewing'" @click="preview">{{ flow.label.value }}</Button>
                <Button v-else variant="primary" :disabled="!flow.changes.value.length" :loading="flow.state.value === 'applying'" @click="flow.apply()">Appliquer</Button>
            </template>
        </template>
    </Modal>
</template>
