<script setup>
const model = defineModel({ type: Boolean, default: false });
defineProps({ label: { type: String, default: '' }, disabled: Boolean, description: { type: String, default: '' } });
</script>

<template>
    <label :class="['flex items-center gap-3 select-none', disabled ? 'opacity-50' : 'cursor-pointer']">
        <button
            type="button"
            role="switch"
            :aria-checked="model"
            :disabled="disabled"
            :class="['relative inline-flex h-5 w-9 shrink-0 rounded-full transition-colors', model ? 'bg-primary' : 'bg-line']"
            @click="model = !model"
        >
            <span :class="['absolute top-0.5 size-4 rounded-full bg-white shadow transition-transform', model ? 'translate-x-4.5' : 'translate-x-0.5']" />
        </button>
        <span v-if="label || description" class="min-w-0">
            <span class="block text-sm">{{ label }}</span>
            <span v-if="description" class="block text-xs text-muted">{{ description }}</span>
        </span>
    </label>
</template>
