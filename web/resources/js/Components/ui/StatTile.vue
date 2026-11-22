<script setup>
import { Link } from '@inertiajs/vue3';

defineProps({
    label: { type: String, required: true },
    value: { type: [String, Number], required: true },
    hint: { type: String, default: '' },
    icon: { type: [Object, Function], default: null },
    tone: { type: String, default: 'primary' }, // primary | ok | warn | bad
    href: { type: String, default: null },
});
const tones = {
    primary: 'bg-primary-soft text-primary',
    ok: 'bg-ok/12 text-ok',
    warn: 'bg-warn/15 text-warn',
    bad: 'bg-bad/12 text-bad',
};
</script>

<template>
    <component :is="href ? Link : 'div'" :href="href" class="flex items-center gap-3 rounded-xl border border-line bg-surface p-4 transition hover:border-primary/40">
        <div v-if="icon" :class="['grid size-10 shrink-0 place-items-center rounded-lg', tones[tone]]">
            <component :is="icon" class="size-5" />
        </div>
        <div class="min-w-0">
            <div class="text-xl font-semibold tabular-nums leading-tight">{{ value }}</div>
            <div class="text-xs text-muted truncate">{{ label }}</div>
            <div v-if="hint" class="text-[11px] text-muted/80 truncate">{{ hint }}</div>
        </div>
    </component>
</template>
