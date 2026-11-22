<script setup>
defineProps({
    title: { type: String, default: null },
    subtitle: { type: String, default: null },
    flush: Boolean,
});
</script>

<template>
    <section class="rounded-xl border border-line bg-surface shadow-[0_1px_2px_rgba(0,0,0,0.03)]">
        <header v-if="title || $slots.actions || $slots.title" class="flex items-center gap-3 px-4 py-3 border-b border-line">
            <div class="min-w-0 flex-1">
                <slot name="title">
                    <h2 class="text-sm font-semibold truncate">{{ title }}</h2>
                </slot>
                <p v-if="subtitle" class="text-xs text-muted truncate">{{ subtitle }}</p>
            </div>
            <div class="flex items-center gap-2"><slot name="actions" /></div>
        </header>
        <div :class="flush ? '' : 'p-4'">
            <slot />
        </div>
    </section>
</template>
