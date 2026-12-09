<script setup>
// Choix d'un VLAN dans la liste de netManager, avec création / modification sur place (sans quitter le formulaire).
import { computed, nextTick, ref } from 'vue';
import { router } from '@inertiajs/vue3';
import { Check, Pencil, Plus, X } from 'lucide-vue-next';
import Button from './ui/Button.vue';

const model = defineModel({ type: [Number, null], default: null });
const props = defineProps({
    vlans: { type: Array, default: () => [] }, // [{ id, vid, name }]
    placeholder: { type: String, default: '— Aucun —' },
    editable: { type: Boolean, default: true },
});

const current = computed(() => props.vlans.find((v) => v.vid === model.value));
const mode = ref(null); // null | 'create' | 'edit'
const draft = ref({ vid: null, name: '' });
const errors = ref({});
const saving = ref(false);
const vidInput = ref(null);

function start(kind) {
    mode.value = kind;
    errors.value = {};
    draft.value = kind === 'edit' && current.value ? { vid: current.value.vid, name: current.value.name } : { vid: null, name: '' };
    nextTick(() => vidInput.value?.focus());
}
function save() {
    saving.value = true;
    const vid = Number(draft.value.vid);
    const opts = {
        preserveScroll: true,
        preserveState: true,
        onSuccess: () => { model.value = vid; mode.value = null; },
        onError: (e) => (errors.value = e),
        onFinish: () => (saving.value = false),
    };
    const data = { vid, name: draft.value.name };
    if (mode.value === 'edit' && current.value?.id) router.put(`/vlans/${current.value.id}`, { ...current.value, ...data }, opts);
    else router.post('/vlans', { ...data, propagate: false }, opts);
}
</script>

<template>
    <div class="space-y-2">
        <div class="flex gap-1.5">
            <select v-model="model" class="nm-input" :disabled="!!mode">
                <option :value="null">{{ placeholder }}</option>
                <option v-for="v in vlans" :key="v.vid" :value="v.vid">{{ v.vid }} — {{ v.name }}</option>
            </select>
            <template v-if="editable && !mode">
                <Button v-if="current" type="button" size="sm" variant="ghost" :icon="Pencil" title="Modifier ce VLAN" @click="start('edit')" />
                <Button type="button" size="sm" variant="ghost" :icon="Plus" title="Nouveau VLAN" @click="start('create')" />
            </template>
        </div>
        <div v-if="mode" class="flex flex-wrap items-start gap-1.5 rounded-lg border border-line bg-surface-2 p-2" @keydown.enter.prevent="save">
            <div>
                <input ref="vidInput" v-model.number="draft.vid" type="number" min="1" max="4094" class="nm-input w-24" placeholder="N°" />
                <p v-if="errors.vid" class="mt-1 text-xs text-bad">{{ errors.vid }}</p>
            </div>
            <div class="min-w-32 flex-1">
                <input v-model="draft.name" class="nm-input" maxlength="64" placeholder="Nom du VLAN" />
                <p v-if="errors.name" class="mt-1 text-xs text-bad">{{ errors.name }}</p>
            </div>
            <Button type="button" size="sm" variant="primary" :icon="Check" :loading="saving" :disabled="!draft.vid || !draft.name" @click="save">
                {{ mode === 'edit' ? 'Enregistrer' : 'Créer' }}
            </Button>
            <Button type="button" size="sm" variant="ghost" :icon="X" title="Annuler" @click="mode = null" />
            <p class="w-full text-xs text-muted">
                {{ mode === 'edit' ? 'Modifie le VLAN dans netManager.' : 'Crée le VLAN dans netManager.' }}
                Le déploiement sur les équipements se fait depuis la page VLAN (« Propager »).
            </p>
        </div>
    </div>
</template>
