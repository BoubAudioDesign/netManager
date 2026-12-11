<script setup>
import { computed, ref, watch } from 'vue';
import { useForm, usePage } from '@inertiajs/vue3';
import Modal from './ui/Modal.vue';
import Button from './ui/Button.vue';
import Field from './ui/Field.vue';
import Toggle from './ui/Toggle.vue';
import VlanSelect from './VlanSelect.vue';
import { isoToLocal, localToIso } from '../lib/format';

/**
 * Formulaire d'un device d'Authentification réseau (création ou modification), partagé par la page Authentification réseau
 * et la fiche détail d'un client. preset : valeurs proposées pour un nouveau device (vérifiables avant enregistrement).
 */
const props = defineProps({
    open: Boolean,
    endpoint: { type: Object, default: null },
    preset: { type: Object, default: () => ({}) },
    users: { type: Array, default: () => [] },
    groups: { type: Array, default: () => [] },
    vlans: { type: Array, default: () => [] },
    known: { type: Array, default: () => [] },
    // origine des valeurs pré-remplies, affichée sous le champ (ex. { name: 'nom DHCP', vlan_vid: 'VLAN actuel' })
    sources: { type: Object, default: () => ({}) },
});
const emit = defineEmits(['close', 'saved']);

const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const ep = useForm({ name: '', mac: '', network_user_id: null, group_id: null, vlan_vid: null, enabled: true, expires_at: '', description: '' });
const vlanTouched = ref(false);
const groupOf = (id) => props.groups.find((g) => g.id === id);
const userVlan = computed(() => props.users.find((u) => u.id === ep.network_user_id)?.default_vlan_vid);

watch(() => props.open, (open) => {
    if (!open) return;
    const e = props.endpoint;
    ep.clearErrors();
    vlanTouched.value = false;
    Object.assign(ep, e
        ? { name: e.name, mac: e.mac, network_user_id: e.network_user_id ?? null, group_id: e.group_id ?? null, vlan_vid: e.vlan_vid ?? null,
            enabled: e.enabled ?? true, expires_at: isoToLocal(e.expires_at), description: e.description || '' }
        : { name: '', mac: '', network_user_id: null, group_id: null, vlan_vid: null, enabled: true, expires_at: '', description: '', ...props.preset });
    if (!e && ep.group_id) prefillFromGroup(ep.group_id);
}, { immediate: true });

// nouveau device : VLAN et validité pré-remplis d'après le groupe choisi (un device existant n'est jamais modifié)
function prefillFromGroup(groupId) {
    const g = groupOf(groupId);
    if (!g || props.endpoint) return;
    if (g.default_vlan_vid && !vlanTouched.value) ep.vlan_vid = g.default_vlan_vid;
    if (g.default_expiry_days) ep.expires_at = isoToLocal(new Date(Date.now() + g.default_expiry_days * 86400000).toISOString());
}
function pickKnown() {
    const k = props.known.find((c) => c.mac.toUpperCase() === ep.mac.toUpperCase());
    if (k && !ep.name) ep.name = k.hostname || k.ip || '';
}
function save() {
    ep.transform((d) => ({ ...d, expires_at: localToIso(d.expires_at) }));
    const opts = { preserveScroll: true, preserveState: true, onSuccess: () => { emit('saved'); emit('close'); } };
    props.endpoint ? ep.put(`/access/endpoints/${props.endpoint.id}`, opts) : ep.post('/access/endpoints', opts);
}
const hint = (key, fallback = '') => (!props.endpoint && props.sources[key] && ep[key] === props.preset[key] ? `Proposé : ${props.sources[key]}` : fallback);
</script>

<template>
    <Modal :open="open" :title="endpoint ? endpoint.name : 'Autoriser un device'" @close="emit('close')">
        <form id="ep-form" class="grid gap-4 sm:grid-cols-2" @submit.prevent="save">
            <Field label="Adresse MAC" :error="ep.errors.mac" :hint="hint('mac', 'Tous formats acceptés (00:11:22…, 0011.2233…, 001122…)')">
                <input v-model="ep.mac" list="known-macs" class="nm-input nm-mono" required @change="pickKnown" />
                <datalist v-if="known.length" id="known-macs">
                    <option v-for="k in known" :key="k.mac" :value="k.mac">{{ k.hostname || k.ip }}</option>
                </datalist>
            </Field>
            <Field label="Nom" :error="ep.errors.name" :hint="hint('name')"><input v-model="ep.name" class="nm-input" required /></Field>
            <Field label="Utilisateur">
                <select v-model="ep.network_user_id" class="nm-input">
                    <option :value="null">— Aucun —</option>
                    <option v-for="u in users" :key="u.id" :value="u.id">{{ u.name }}</option>
                </select>
            </Field>
            <Field v-if="groups.length" label="Groupe" :hint="!endpoint && groupOf(ep.group_id) ? 'VLAN et validité pré-remplis d\'après le groupe' : ''">
                <select v-model="ep.group_id" class="nm-input" @change="prefillFromGroup(ep.group_id)">
                    <option :value="null">— Aucun —</option>
                    <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}</option>
                </select>
            </Field>
            <Field label="VLAN attribué" :error="ep.errors.vlan_vid"
                :hint="hint('vlan_vid', !ep.vlan_vid && userVlan ? `Vide : VLAN ${userVlan} de l'utilisateur` : 'Vide : VLAN du port')">
                <VlanSelect v-model="ep.vlan_vid" :vlans="vlans" :editable="canOperate" @update:model-value="vlanTouched = true"
                    :placeholder="userVlan ? `Celui de l'utilisateur (${userVlan})` : 'Aucun (VLAN du port)'" />
            </Field>
            <Field label="Expiration" hint="Vide : permanent"><input v-model="ep.expires_at" type="datetime-local" class="nm-input" /></Field>
            <Field label="Description" class="sm:col-span-2" :hint="hint('description')"><input v-model="ep.description" class="nm-input" /></Field>
            <div class="sm:col-span-2"><Toggle v-model="ep.enabled" label="Autorisé" description="Désactiver pour bloquer temporairement le device" /></div>
        </form>
        <template #footer>
            <Button @click="emit('close')">Annuler</Button>
            <Button type="submit" form="ep-form" variant="primary" :loading="ep.processing">Enregistrer</Button>
        </template>
    </Modal>
</template>
