<script setup>
const model = defineModel({ type: String });
defineProps({ tabs: { type: Array, required: true } }); // [{ key, label, count? }]
// Trait de base en ombre interne (et non border + -mb-px) : pas de débordement vertical, donc pas d'ascenseur parasite.
</script>

<template>
    <div class="flex gap-1 overflow-x-auto overflow-y-hidden shadow-[inset_0_-1px_0_var(--color-line)]">
        <button
            v-for="t in tabs"
            :key="t.key"
            type="button"
            :class="[
                'flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2 text-sm transition',
                model === t.key ? 'border-primary text-fg font-medium' : 'border-transparent text-muted hover:text-fg',
            ]"
            @click="model = t.key"
        >
            {{ t.label }}
            <span v-if="t.count !== undefined" class="rounded-full bg-hover px-1.5 text-[11px] text-muted">{{ t.count }}</span>
        </button>
    </div>
</template>
