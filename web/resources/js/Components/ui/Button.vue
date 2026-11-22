<script setup>
import { computed } from 'vue';
import { Loader2 } from 'lucide-vue-next';

const props = defineProps({
    variant: { type: String, default: 'secondary' }, // primary | secondary | ghost | danger
    size: { type: String, default: 'md' }, // sm | md
    loading: Boolean,
    disabled: Boolean,
    type: { type: String, default: 'button' },
    icon: { type: [Object, Function], default: null },
});

const classes = computed(() => [
    'inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition select-none whitespace-nowrap',
    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 disabled:opacity-50 disabled:pointer-events-none',
    props.size === 'sm' ? 'h-7 px-2.5 text-xs' : 'h-9 px-3.5 text-sm',
    {
        primary: 'bg-primary text-white hover:brightness-110 shadow-sm',
        secondary: 'bg-surface text-fg border border-line hover:bg-hover',
        ghost: 'text-muted hover:text-fg hover:bg-hover',
        danger: 'bg-bad text-white hover:brightness-110',
    }[props.variant],
]);
</script>

<template>
    <button :type="type" :class="classes" :disabled="disabled || loading">
        <Loader2 v-if="loading" class="size-4 animate-spin" />
        <component :is="icon" v-else-if="icon" class="size-4" />
        <slot />
    </button>
</template>
