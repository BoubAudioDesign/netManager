<script setup>
import { RotateCcw } from 'lucide-vue-next';

/** Légende d'un tableau à ordre manuel (voir lib/useSort.js, option reorder) : retour à l'ordre d'origine.
 * À placer dans la balise <table>. */
defineProps({ sort: { type: Object, required: true } });
</script>

<template>
    <caption v-if="sort.manual.value && !sort.key.value" class="caption-top px-4 py-1 text-right">
        <button type="button" class="inline-flex items-center gap-1 text-xs text-muted hover:text-fg"
            title="Oublier l'ordre choisi par glisser-déplacer" @click="sort.resetOrder()">
            <RotateCcw class="size-3" /> Ordre personnalisé · rétablir l'ordre d'origine
        </button>
    </caption>
</template>
