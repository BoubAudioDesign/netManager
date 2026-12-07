<script setup>
import { computed } from 'vue';
import { ArrowDown, ArrowUp, ArrowUpDown } from 'lucide-vue-next';

/** En-tête de colonne triable (voir lib/useSort.js). */
const props = defineProps({
    sort: { type: Object, required: true },
    k: { type: String, required: true },
    align: { type: String, default: 'left' },
});
const active = computed(() => props.sort.key.value === props.k);
const label = computed(() => (!active.value ? 'Trier' : props.sort.dir.value === 'asc' ? 'Tri croissant' : 'Tri décroissant'));
</script>

<template>
    <th :class="align === 'right' && 'text-right'" :aria-sort="active ? (sort.dir.value === 'asc' ? 'ascending' : 'descending') : 'none'">
        <button type="button" :title="label" @click="sort.toggle(k)"
            :class="['group inline-flex items-center gap-1 select-none hover:text-fg', align === 'right' && 'flex-row-reverse', active && 'text-fg']">
            <slot />
            <ArrowUp v-if="active && sort.dir.value === 'asc'" class="size-3" />
            <ArrowDown v-else-if="active" class="size-3" />
            <ArrowUpDown v-else class="size-3 opacity-0 transition group-hover:opacity-60" />
        </button>
    </th>
</template>
