<script setup>
defineProps({
    label: { type: String, default: '' },
    error: { type: String, default: '' },
    hint: { type: String, default: '' },
});
</script>

<template>
    <label class="block">
        <span v-if="label" class="nm-label">{{ label }}</span>
        <slot />
        <span v-if="error" class="mt-1 block text-xs text-bad">{{ error }}</span>
        <span v-else-if="hint" class="mt-1 block text-xs text-muted">{{ hint }}</span>
    </label>
</template>
