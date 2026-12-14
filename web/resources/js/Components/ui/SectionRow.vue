<script setup>
import { ChevronRight } from 'lucide-vue-next';

/**
 * En-tête de section d'un tableau regroupé (à placer en tête de chaque <tbody>) : clic pour replier / déplier,
 * Alt + clic pour replier / déplier toutes les sections. Voir lib/useCollapse.
 */
defineProps({
    colspan: { type: Number, required: true },
    label: { type: String, required: true },
    count: { type: Number, default: null },
    color: { type: String, default: null },
    collapsed: Boolean,
});
const emit = defineEmits(['toggle', 'toggle-all']);
</script>

<template>
    <tr class="clickable select-none" :aria-expanded="!collapsed" title="Replier / déplier (Alt + clic : toutes les sections)"
        @click="(e) => (e.altKey ? emit('toggle-all') : emit('toggle'))">
        <td :colspan="colspan" class="bg-surface-2 py-1.5 text-xs font-semibold">
            <span class="inline-flex items-center gap-1.5">
                <ChevronRight :class="['size-3.5 text-muted transition-transform', !collapsed && 'rotate-90']" />
                <slot name="icon"><span v-if="color" class="size-2.5 rounded-full" :style="{ background: color }" /></slot>
                {{ label }}
                <span v-if="count !== null" class="font-normal text-muted">({{ count }})</span>
            </span>
            <span v-if="$slots.actions" class="float-right font-normal" @click.stop><slot name="actions" /></span>
        </td>
    </tr>
</template>
