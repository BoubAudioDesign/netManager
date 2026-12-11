<script setup>
import { watch } from 'vue';
import { useForm } from '@inertiajs/vue3';
import Modal from './ui/Modal.vue';
import Button from './ui/Button.vue';
import Field from './ui/Field.vue';
import Toggle from './ui/Toggle.vue';

const props = defineProps({
    open: Boolean,
    device: { type: Object, default: null },
    credentials: { type: Array, required: true },
    plugins: { type: Array, required: true },
});
const emit = defineEmits(['close']);

const blank = { name: '', host: '', plugin: 'mikrotik', driver: '', role: 'router', credential_id: null, is_seed: false, isolated: false };
const form = useForm({ ...blank });

watch(() => props.open, (open) => {
    if (!open) return;
    form.clearErrors();
    Object.assign(form, props.device
        ? { name: props.device.name, host: props.device.host, plugin: props.device.plugin, driver: props.device.driver || '',
            role: props.device.role, credential_id: props.device.credential_id, is_seed: props.device.is_seed,
            isolated: !!props.device.isolated }
        : blank);
});

function submit() {
    const opts = { preserveScroll: true, onSuccess: () => emit('close') };
    props.device ? form.put(`/devices/${props.device.id}`, opts) : form.post('/devices', opts);
}
</script>

<template>
    <Modal :open="open" :title="device ? 'Modifier l\'équipement' : 'Ajouter un équipement'" @close="emit('close')">
        <form id="device-form" class="grid gap-4 sm:grid-cols-2" @submit.prevent="submit">
            <Field label="Nom" :error="form.errors.name"><input v-model="form.name" class="nm-input" required /></Field>
            <Field label="Adresse IP / nom d'hôte" :error="form.errors.host"><input v-model="form.host" class="nm-input nm-mono" required /></Field>
            <Field label="Type" :error="form.errors.role">
                <select v-model="form.role" class="nm-input">
                    <option value="router">Routeur</option><option value="switch">Switch</option>
                    <option value="ap">Borne wifi</option><option value="other">Autre</option>
                </select>
            </Field>
            <Field label="Plug-in" :error="form.errors.plugin">
                <select v-model="form.plugin" class="nm-input">
                    <option :value="null">— Aucun —</option>
                    <option v-for="p in plugins" :key="p" :value="p">{{ p }}</option>
                </select>
            </Field>
            <Field label="Identifiant de connexion" :error="form.errors.credential_id" hint="Vide : identifiant par défaut (Paramètres)">
                <select v-model="form.credential_id" class="nm-input">
                    <option :value="null">Par défaut</option>
                    <option v-for="c in credentials" :key="c.id" :value="c.id">{{ c.name }}</option>
                </select>
            </Field>
            <Field v-if="form.plugin === 'mikrotik'" label="Pilote switching" hint="Automatique : détecté selon le modèle">
                <select v-model="form.driver" class="nm-input">
                    <option value="">Automatique</option>
                    <option value="bridge">Bridge VLAN filtering</option>
                    <option value="crs1xx">Puce switch CRS1xx/2xx</option>
                </select>
            </Field>
            <div class="sm:col-span-2">
                <Toggle v-model="form.is_seed" label="Routeur principal" description="Point de départ de la découverte et source du trafic Internet" />
            </div>
            <div v-if="form.role === 'router' && !form.is_seed" class="sm:col-span-2">
                <Toggle v-model="form.isolated" label="Isoler ce routeur (NAT)"
                        description="Le routeur reste géré, mais ce qui est derrière lui (clients, VLAN, couche 3, wifi, voisins côté réseau local) n'est pas intégré au reste du réseau. À l'activation, ce qui en avait été enregistré est retiré." />
                <p v-if="device?.nat_hint" class="mt-1 text-xs" :class="form.isolated ? 'text-muted' : 'text-warn'">
                    {{ device.nat_hint }}{{ form.isolated ? '' : ' : isolation conseillée si son réseau local est distinct.' }}
                </p>
            </div>
        </form>
        <template #footer>
            <Button @click="emit('close')">Annuler</Button>
            <Button type="submit" form="device-form" variant="primary" :loading="form.processing">Enregistrer</Button>
        </template>
    </Modal>
</template>
