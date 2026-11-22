<script setup>
defineProps({
    icon: { type: [Object, Function], default: null },
    title: { type: String, required: true },
    text: { type: String, default: '' },
});
</script>

<template>
    <div class="flex flex-col items-center justify-center gap-2 px-6 py-12 text-center">
        <div v-if="icon" class="grid size-12 place-items-center rounded-full bg-hover text-muted">
            <component :is="icon" class="size-6" />
        </div>
        <h3 class="text-sm font-semibold">{{ title }}</h3>
        <p v-if="text" class="max-w-sm text-xs text-muted">{{ text }}</p>
        <div v-if="$slots.default" class="mt-2"><slot /></div>
    </div>
</template>
