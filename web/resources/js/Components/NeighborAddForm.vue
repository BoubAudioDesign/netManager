<script setup>
// Ajout à l'inventaire d'un équipement vu en voisin (LLDP / CDP / MNDP) sur un port
import { reactive, ref, watch } from 'vue';
import Modal from './ui/Modal.vue';
import Button from './ui/Button.vue';
import Field from './ui/Field.vue';
import { errorMessage, http } from '../lib/api';
import { toastSuccess } from '../lib/toasts';

const props = defineProps({
    deviceId: { type: Number, required: true },
    neighbor: { type: Object, default: null }, // voisin à ajouter (null : fenêtre fermée)
    plugins: { type: Array, default: () => ['mikrotik', 'procurve', 'comware', 'netgear', 'snmp'] },
});
const emit = defineEmits(['close', 'added']);

const form = reactive({ name: '', host: '', role: 'other', plugin: null });
const error = ref('');
const busy = ref(false);

// rôle et plug-in devinés d'après l'annonce du voisin (modifiables)
function guess(n) {
    const text = `${n.platform || ''} ${n.board || ''} ${n.identity || ''}`.toLowerCase();
    const plugin = /mikrotik|routeros|\brb\d|crs\d|ccr\d|hap|cap\b|wap\b/.test(text) ? 'mikrotik'
        : /procurve|aruba|\bhp\b.*switch|\bj\d{4}a\b/.test(text) ? 'procurve'
        : /comware|h3c|hpe|3com/.test(text) ? 'comware'
        : /netgear|prosafe|\bgs\d{3}/.test(text) ? 'netgear' : null;
    const role = /\bcap\b|\bwap\b|access point|borne/.test(text) ? 'ap'
        : /crs|switch|procurve|comware|\bgs\d{3}/.test(text) ? 'switch'
        : /ccr|\brb\d|router|routeros/.test(text) ? 'router' : 'other';
    return { plugin, role };
}

watch(() => props.neighbor, (n) => {
    if (!n) return;
    error.value = '';
    Object.assign(form, { name: n.identity || n.address || n.client_ip || n.mac || '', host: n.address || n.client_ip || '', ...guess(n) });
}, { immediate: true });

async function submit() {
    busy.value = true;
    error.value = '';
    try {
        const { data } = await http.post(`/devices/${props.deviceId}/neighbors/add`, {
            interface: props.neighbor.interface, mac: props.neighbor.mac || null, ...form,
        });
        toastSuccess(data.message);
        emit('added', data.device);
        emit('close');
    } catch (e) {
        error.value = errorMessage(e);
    } finally {
        busy.value = false;
    }
}
</script>

<template>
    <Modal :open="!!neighbor" title="Ajouter à l'inventaire" @close="emit('close')">
        <form v-if="neighbor" id="neighbor-add-form" class="grid gap-4 sm:grid-cols-2" @submit.prevent="submit">
            <p class="text-sm text-muted sm:col-span-2">
                Vu sur le port <span class="nm-mono">{{ neighbor.interface }}</span>
                <template v-if="neighbor.mac"> · <span class="nm-mono">{{ neighbor.mac }}</span></template>
                <template v-if="neighbor.board"> · {{ neighbor.board }}</template>
            </p>
            <Field label="Nom"><input v-model="form.name" class="nm-input" required /></Field>
            <Field label="Adresse IP / nom d'hôte" :hint="!neighbor.address && neighbor.client_ip ? 'Adresse relevée dans la liste des clients' : ''">
                <input v-model="form.host" class="nm-input nm-mono" required />
            </Field>
            <Field label="Type">
                <select v-model="form.role" class="nm-input">
                    <option value="router">Routeur</option><option value="switch">Switch</option>
                    <option value="ap">Borne wifi</option><option value="other">Autre</option>
                </select>
            </Field>
            <Field label="Plug-in" hint="Avec un plug-in : à adopter ensuite pour le gérer">
                <select v-model="form.plugin" class="nm-input">
                    <option :value="null">— Aucun (inventaire seul) —</option>
                    <option v-for="p in plugins" :key="p" :value="p">{{ p }}</option>
                </select>
            </Field>
            <p v-if="error" class="text-sm text-bad sm:col-span-2">{{ error }}</p>
        </form>
        <template #footer>
            <Button @click="emit('close')">Annuler</Button>
            <Button type="submit" form="neighbor-add-form" variant="primary" :loading="busy">Ajouter</Button>
        </template>
    </Modal>
</template>
