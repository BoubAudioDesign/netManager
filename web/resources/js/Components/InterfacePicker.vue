<script setup>
import { computed, ref, watch } from 'vue';
import { deviceInterfaces } from '../lib/traffic';

/** Choix d'une interface : équipement, puis port / VLAN / tunnel de cet équipement. */
const props = defineProps({
    devices: { type: Array, required: true }, // [{ id, name }]
    initialDevice: { type: Number, default: null },
});
const model = defineModel({ type: Number, default: null }); // interface_id
const emit = defineEmits(['picked']); // interface choisie (objet complet)

const deviceId = ref(props.initialDevice);
const interfaces = ref([]);
const loading = ref(false);

watch(deviceId, async (id) => {
    interfaces.value = [];
    if (!id) return;
    loading.value = true;
    try {
        interfaces.value = await deviceInterfaces(id);
    } finally {
        loading.value = false;
    }
    if (!interfaces.value.some((i) => i.id === model.value)) model.value = null;
}, { immediate: true });

const groups = computed(() => [
    ['Ports', interfaces.value.filter((i) => i.physical)],
    ['Interfaces logiques (VLAN, tunnels, agrégats…)', interfaces.value.filter((i) => !i.physical)],
].filter(([, list]) => list.length));

watch(model, (id) => emit('picked', interfaces.value.find((i) => i.id === id) || null));
const label = (i) => `${i.physical ? `Port ${i.number}` : i.name}${i.physical && i.number !== i.name ? ` (${i.name})` : ''}${i.oper_up ? '' : ' — déconnecté'}${i.comment ? ` · ${i.comment}` : ''}`;
</script>

<template>
    <div class="grid gap-3 sm:grid-cols-2">
        <label class="block">
            <span class="nm-label">Équipement</span>
            <select v-model="deviceId" class="nm-input">
                <option :value="null" disabled>Choisir…</option>
                <option v-for="d in devices" :key="d.id" :value="d.id">{{ d.name }}</option>
            </select>
        </label>
        <label class="block">
            <span class="nm-label">Interface</span>
            <select v-model="model" class="nm-input" :disabled="!deviceId || loading">
                <option :value="null" disabled>{{ loading ? 'Chargement…' : 'Choisir…' }}</option>
                <optgroup v-for="[title, list] in groups" :key="title" :label="title">
                    <option v-for="i in list" :key="i.id" :value="i.id">{{ label(i) }}</option>
                </optgroup>
            </select>
        </label>
    </div>
</template>
