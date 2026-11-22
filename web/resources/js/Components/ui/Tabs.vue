<script setup>
const model = defineModel({ type: String });
defineProps({ tabs: { type: Array, required: true } }); // [{ key, label, count? }]
</script>

<template>
    <div class="flex gap-1 overflow-x-auto border-b border-line">
        <button
            v-for="t in tabs"
            :key="t.key"
            type="button"
            :class="[
                '-mb-px flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2 text-sm transition',
                model === t.key ? 'border-primary text-fg font-medium' : 'border-transparent text-muted hover:text-fg',
            ]"
            @click="model = t.key"
        >
            {{ t.label }}
            <span v-if="t.count !== undefined" class="rounded-full bg-hover px-1.5 text-[11px] text-muted">{{ t.count }}</span>
        </button>
    </div>
</template>
