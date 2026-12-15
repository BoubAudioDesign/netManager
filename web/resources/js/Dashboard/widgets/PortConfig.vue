<script setup>
import InterfacePicker from '../../Components/InterfacePicker.vue';
import { useCatalog, live } from '../../lib/traffic';

/** Réglage du widget « Port » : équipement puis interface. */
const cfg = defineModel({ type: Object, required: true });
const catalog = useCatalog();
</script>

<template>
    <InterfacePicker v-if="catalog" :model-value="cfg.interface_id ?? null" :devices="catalog.devices"
        :initial-device="live[cfg.interface_id]?.device_id ?? null"
        @update:model-value="(id) => (cfg = { ...cfg, interface_id: id })" />
    <p v-else class="text-sm text-muted">Chargement…</p>
</template>
