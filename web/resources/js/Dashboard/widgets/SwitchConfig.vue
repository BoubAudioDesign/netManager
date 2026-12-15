<script setup>
import { computed } from 'vue';
import { useCatalog } from '../../lib/traffic';

/** Réglage du widget « Switch » : équipement affiché. */
const cfg = defineModel({ type: Object, required: true });
const catalog = useCatalog();
const ROLES = { switch: 'Switches', router: 'Routeurs', ap: 'Bornes' };
const groups = computed(() => Object.entries(ROLES)
    .map(([role, label]) => [label, (catalog.value?.devices || []).filter((d) => d.role === role)])
    .filter(([, list]) => list.length));
</script>

<template>
    <label v-if="catalog" class="block">
        <span class="nm-label">Équipement</span>
        <select :value="cfg.device_id ?? null" class="nm-input" @change="cfg = { ...cfg, device_id: Number($event.target.value) }">
            <option :value="null" disabled>Choisir…</option>
            <optgroup v-for="[label, list] in groups" :key="label" :label="label">
                <option v-for="d in list" :key="d.id" :value="d.id">{{ d.name }}</option>
            </optgroup>
        </select>
    </label>
    <p v-else class="text-sm text-muted">Chargement…</p>
</template>
