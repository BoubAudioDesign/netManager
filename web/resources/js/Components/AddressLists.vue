<script setup>
// Onglet « Listes d'adresses » de la page Pare-feu : listes du routeur gérées par netManager (toutes leurs entrées
// statiques, appliquées avec le pare-feu) et listes lues sur le routeur (lecture seule, à reprendre).
import { computed, ref, watch } from 'vue';
import { router, useForm } from '@inertiajs/vue3';
import { ChevronDown, ChevronRight, Import, ListPlus, Pencil, Plus, Trash2, Unlink } from 'lucide-vue-next';
import Button from './ui/Button.vue';
import Badge from './ui/Badge.vue';
import Modal from './ui/Modal.vue';
import Field from './ui/Field.vue';
import EmptyState from './ui/EmptyState.vue';
import { ago } from '../lib/format';

const props = defineProps({
    device: Object, lists: { type: Array, default: () => [] }, snapshot: Object, usage: { type: Object, default: () => ({}) },
    canOperate: Boolean, focus: String,
});
const emit = defineEmits(['read', 'editing']);

const onRouter = computed(() => props.snapshot?.data?.address_list_entries || {});
const managedNames = computed(() => new Set(props.lists.map((l) => l.name)));
const routerOnly = computed(() => Object.keys(onRouter.value).filter((n) => !managedNames.value.has(n)).sort());
const norm = (a) => String(a || '').trim().replace(/\/32$/, '').toLowerCase();
const sig = (entries) => entries.map((e) => `${norm(e.address)}|${e.comment || ''}|${e.enabled === false || e.disabled ? 0 : 1}`).sort().join(';');
// liste gérée différente de la dernière lecture du routeur (entrées statiques)
function differs(l) {
    const r = onRouter.value[l.name];
    if (!r) return true;
    return sig(l.entries) !== sig(r.entries.filter((e) => !e.dynamic));
}

const open = ref(new Set(props.focus ? [props.focus] : []));
watch(() => props.focus, (n) => n && (open.value = new Set([...open.value, n])));
function toggle(name) {
    const s = new Set(open.value);
    s.has(name) ? s.delete(name) : s.add(name);
    open.value = s;
}

// ---- formulaire
const modal = ref(false);
watch(modal, (v) => emit('editing', v));
const editing = ref(null);
const form = useForm({ name: '', description: '', entries: [] });
const bulk = ref('');
function edit(l = null) {
    editing.value = l;
    form.clearErrors();
    Object.assign(form, l ? { name: l.name, description: l.description || '', entries: l.entries.map((e) => ({ ...e })) }
        : { name: '', description: '', entries: [] });
    bulk.value = '';
    modal.value = true;
}
function addBulk() {
    // une adresse par ligne, commentaire facultatif après un espace ; doublons ignorés
    const have = new Set(form.entries.map((e) => norm(e.address)));
    for (const line of bulk.value.split(/\r?\n/)) {
        const [address, ...rest] = line.trim().split(/[\s,;]+/);
        if (!address || have.has(norm(address))) continue;
        have.add(norm(address));
        form.entries.push({ address, comment: rest.join(' '), enabled: true });
    }
    bulk.value = '';
}
function save() {
    if (bulk.value.trim()) addBulk();
    const opts = { preserveScroll: true, onSuccess: () => (modal.value = false) };
    editing.value ? form.put(`/firewall/address-lists/${editing.value.id}`, opts) : form.post(`/firewall/${props.device.id}/address-lists`, opts);
}
const entryError = (i) => form.errors[`entries.${i}.address`];
function release(l) {
    if (confirm(`Ne plus gérer la liste « ${l.name} » ? Elle reste telle quelle sur le routeur.`)) {
        router.delete(`/firewall/address-lists/${l.id}`, { preserveScroll: true });
    }
}
const adopt = (name) => router.post(`/firewall/${props.device.id}/address-lists/adopt`, { name }, { preserveScroll: true });
</script>

<template>
    <div class="space-y-5 p-4">
        <div class="flex flex-wrap items-center gap-2 text-xs text-muted">
            Listes d'adresses du routeur utilisées par les règles de NAT et de filtrage (ex. serveurs autorisés). Une liste gérée l'est entièrement ; appliquée avec le pare-feu.
            <div class="flex-1" />
            <Button v-if="canOperate" variant="primary" size="sm" :icon="Plus" @click="edit()">Nouvelle liste</Button>
        </div>

        <div v-if="lists.length" class="divide-y divide-line rounded-lg border border-line">
            <div v-for="l in lists" :key="l.id">
                <div class="flex flex-wrap items-center gap-2 px-3 py-2 text-sm">
                    <button type="button" class="flex items-center gap-1.5 font-medium hover:text-primary" @click="toggle(l.name)">
                        <component :is="open.has(l.name) ? ChevronDown : ChevronRight" class="size-4 text-muted" />
                        <span class="nm-mono">{{ l.name }}</span>
                    </button>
                    <span class="text-xs text-muted">{{ l.entries.length }} adresse{{ l.entries.length > 1 ? 's' : '' }}</span>
                    <span v-if="l.description" class="text-xs text-muted">· {{ l.description }}</span>
                    <Badge v-if="usage[l.name]" tone="blue" title="Règles netManager (NAT et filtrage) qui utilisent la liste">{{ usage[l.name] }} règle{{ usage[l.name] > 1 ? 's' : '' }}</Badge>
                    <span v-if="snapshot && differs(l)" class="size-2 rounded-full bg-warn" title="Différente de la dernière lecture du routeur : à appliquer" />
                    <div class="flex-1" />
                    <template v-if="canOperate">
                        <Button size="sm" variant="ghost" :icon="Pencil" title="Modifier" @click="edit(l)" />
                        <Button size="sm" variant="ghost" :icon="Unlink" title="Ne plus gérer (inchangée sur le routeur)" @click="release(l)" />
                    </template>
                </div>
                <ul v-if="open.has(l.name)" class="mx-3 mb-3 divide-y divide-line rounded-md bg-surface-2 text-xs">
                    <li v-for="e in l.entries" :key="e.address" :class="['flex items-center gap-3 px-3 py-1', e.enabled === false && 'opacity-50']">
                        <span class="nm-mono w-48">{{ e.address }}</span><span class="text-muted">{{ e.comment }}</span>
                        <span v-if="e.enabled === false" class="ml-auto text-muted">désactivée</span>
                    </li>
                    <li v-if="!l.entries.length" class="px-3 py-1 text-muted">Liste vide.</li>
                    <li v-if="onRouter[l.name]?.dynamic" class="px-3 py-1 text-muted">+ {{ onRouter[l.name].dynamic }} entrée(s) dynamique(s) sur le routeur (non gérées)</li>
                </ul>
            </div>
        </div>
        <EmptyState v-else :icon="ListPlus" title="Aucune liste gérée" text="Créez une liste, ou reprenez une liste existante du routeur (ci-dessous)." />

        <div>
            <div class="mb-2 flex flex-wrap items-center gap-2 text-xs text-muted">
                <span class="font-medium text-fg">Autres listes du routeur</span>
                <span><template v-if="snapshot">lues {{ ago(snapshot.read_at) }} · </template>lecture seule</span>
                <button v-if="canOperate" type="button" class="text-primary hover:underline" @click="emit('read')">Relire</button>
            </div>
            <p v-if="!snapshot?.data?.address_list_entries" class="text-xs text-muted">« Lire le routeur » affiche les listes d'adresses en place.</p>
            <p v-else-if="!routerOnly.length" class="text-xs text-muted">Aucune autre liste.</p>
            <div v-else class="divide-y divide-line rounded-lg border border-line">
                <div v-for="n in routerOnly" :key="n">
                    <div class="flex flex-wrap items-center gap-2 px-3 py-2 text-sm">
                        <button type="button" class="flex items-center gap-1.5 hover:text-primary" @click="toggle(n)">
                            <component :is="open.has(n) ? ChevronDown : ChevronRight" class="size-4 text-muted" />
                            <span class="nm-mono">{{ n }}</span>
                        </button>
                        <span class="text-xs text-muted">{{ onRouter[n].total }} entrée(s)<template v-if="onRouter[n].dynamic">, dont {{ onRouter[n].dynamic }} dynamique(s)</template></span>
                        <Badge v-if="n.startsWith('nm-')" tone="gray">groupe netManager</Badge>
                        <div class="flex-1" />
                        <Button v-if="canOperate && !n.startsWith('nm-')" size="sm" variant="ghost" :icon="Import"
                            title="Reprendre : ses entrées statiques sont gérées par netManager (rien ne change sur le routeur)" @click="adopt(n)">Reprendre</Button>
                    </div>
                    <ul v-if="open.has(n)" class="mx-3 mb-3 divide-y divide-line rounded-md bg-surface-2 text-xs">
                        <li v-for="e in onRouter[n].entries" :key="e.id" :class="['flex items-center gap-3 px-3 py-1', e.disabled && 'opacity-50']">
                            <span class="nm-mono w-48">{{ e.address }}</span><span class="text-muted">{{ e.comment }}</span>
                            <span v-if="e.dynamic" class="ml-auto text-muted">dynamique{{ e.timeout ? ` · expire dans ${e.timeout}` : '' }}</span>
                        </li>
                        <li v-if="onRouter[n].total > onRouter[n].entries.length" class="px-3 py-1 text-muted">… {{ onRouter[n].total - onRouter[n].entries.length }} de plus</li>
                    </ul>
                </div>
            </div>
        </div>
    </div>

    <Modal :open="modal" :title="editing ? `Liste « ${editing.name} »` : 'Nouvelle liste d\'adresses'" width="max-w-2xl" @close="modal = false">
        <form id="al-form" class="space-y-4" @submit.prevent="save">
            <div class="grid gap-4 sm:grid-cols-2">
                <Field label="Nom" hint="Nom de la liste sur le routeur (fixe une fois créée)" :error="form.errors.name">
                    <input v-model="form.name" class="nm-input nm-mono" :disabled="!!editing" required maxlength="64" placeholder="ProxmoxSRV" />
                </Field>
                <Field label="Description" :error="form.errors.description"><input v-model="form.description" class="nm-input" maxlength="255" /></Field>
            </div>
            <div>
                <div class="nm-label">Adresses</div>
                <div class="max-h-72 space-y-1.5 overflow-y-auto">
                    <div v-for="(e, i) in form.entries" :key="i" class="flex items-start gap-2">
                        <div class="w-52 shrink-0">
                            <input v-model="e.address" class="nm-input nm-mono" placeholder="192.168.10.5" required />
                            <p v-if="entryError(i)" class="mt-0.5 text-xs text-bad">{{ entryError(i) }}</p>
                        </div>
                        <input v-model="e.comment" class="nm-input" placeholder="Commentaire" maxlength="120" />
                        <label class="flex shrink-0 items-center gap-1 pt-2 text-xs text-muted" title="Entrée active"><input v-model="e.enabled" type="checkbox" class="accent-[var(--nm-primary)]" /> active</label>
                        <Button size="sm" variant="ghost" :icon="Trash2" title="Retirer" @click="form.entries.splice(i, 1)" />
                    </div>
                    <p v-if="!form.entries.length" class="text-xs text-muted">Aucune adresse.</p>
                </div>
            </div>
            <Field label="Ajouter des adresses" hint="Une par ligne : IP, réseau (CIDR), plage ou nom DNS, suivi d'un commentaire facultatif">
                <div class="flex items-start gap-2">
                    <textarea v-model="bulk" rows="3" class="nm-input nm-mono" placeholder="51.159.20.83 Proxmox 1&#10;10.0.0.0/24" />
                    <Button size="sm" :icon="Plus" :disabled="!bulk.trim()" @click="addBulk">Ajouter</Button>
                </div>
            </Field>
            <p v-if="form.errors.entries" class="text-xs text-bad">{{ form.errors.entries }}</p>
        </form>
        <template #footer>
            <Button @click="modal = false">Annuler</Button>
            <Button type="submit" form="al-form" variant="primary" :loading="form.processing">Enregistrer</Button>
        </template>
    </Modal>
</template>
