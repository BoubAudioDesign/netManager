<script setup>
import { ref } from 'vue';
import { ChevronDown, Terminal } from 'lucide-vue-next';

defineProps({ changes: { type: Array, required: true } });
const showCommands = ref(false);
</script>

<template>
    <div class="rounded-lg border border-line">
        <div class="flex items-center justify-between border-b border-line bg-surface-2 px-3 py-2 text-xs">
            <span class="font-medium">{{ changes.length }} modification(s) prévue(s)</span>
            <button type="button" class="flex items-center gap-1 text-muted hover:text-fg" @click="showCommands = !showCommands">
                <Terminal class="size-3.5" /> Commandes
                <ChevronDown :class="['size-3.5 transition', showCommands && 'rotate-180']" />
            </button>
        </div>
        <ol class="divide-y divide-line">
            <li v-for="(c, i) in changes" :key="i" class="px-3 py-2">
                <div class="flex gap-2 text-sm">
                    <span class="text-muted tabular-nums">{{ i + 1 }}.</span>
                    <span>{{ c.description }}</span>
                </div>
                <code v-if="showCommands" class="nm-mono mt-1 block break-all text-muted">{{ c.command }}</code>
            </li>
        </ol>
    </div>
</template>
