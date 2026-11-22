<script setup>
import Badge from './ui/Badge.vue';

defineProps({ status: { type: String, required: true } });
const map = {
    queued: ['gray', 'En file'],
    running: ['blue', 'En cours'],
    done: ['green', 'Terminé'],
    failed: ['red', 'Échec'],
};
</script>

<template>
    <Badge :tone="(map[status] || map.queued)[0]">{{ (map[status] || [null, status])[1] }}</Badge>
</template>
