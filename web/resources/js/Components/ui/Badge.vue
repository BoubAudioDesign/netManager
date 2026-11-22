<script setup>
defineProps({ tone: { type: String, default: 'gray' } });
const tones = {
    gray: 'bg-hover text-muted',
    green: 'bg-ok/12 text-ok',
    amber: 'bg-warn/15 text-warn',
    red: 'bg-bad/12 text-bad',
    blue: 'bg-primary-soft text-primary',
};
</script>

<template>
    <span :class="['inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium whitespace-nowrap', tones[tone]]">
        <slot />
    </span>
</template>
