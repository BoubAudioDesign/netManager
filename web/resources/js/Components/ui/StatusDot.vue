<script setup>
import { computed } from 'vue';

const props = defineProps({
    status: { type: String, default: 'unknown' },
    adoption: { type: String, default: 'managed' },
    label: Boolean,
});

const info = computed(() => {
    if (props.adoption === 'pending') return { c: 'bg-primary', t: 'En attente', pulse: true };
    if (props.adoption === 'adopting') return { c: 'bg-primary', t: 'Adoption…', pulse: true };
    return (
        {
            online: { c: 'bg-ok', t: 'En ligne' },
            offline: { c: 'bg-bad', t: 'Hors ligne' },
        }[props.status] || { c: 'bg-muted/60', t: 'Inconnu' }
    );
});
</script>

<template>
    <span class="inline-flex items-center gap-1.5">
        <span class="relative flex size-2">
            <span v-if="info.pulse" :class="['absolute inline-flex size-full rounded-full opacity-60 animate-ping', info.c]" />
            <span :class="['relative inline-flex size-2 rounded-full', info.c]" />
        </span>
        <span v-if="label" class="text-xs text-muted">{{ info.t }}</span>
    </span>
</template>
