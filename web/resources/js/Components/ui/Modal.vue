<script setup>
import { X } from 'lucide-vue-next';

import { useEscape } from '../../lib/escape';

const props = defineProps({
    open: Boolean,
    title: { type: String, default: '' },
    width: { type: String, default: 'max-w-lg' },
});
const emit = defineEmits(['close']);
useEscape(() => props.open, () => emit('close'));
</script>

<template>
    <Teleport to="body">
        <Transition enter-from-class="opacity-0" leave-to-class="opacity-0" enter-active-class="transition duration-150" leave-active-class="transition duration-100">
            <div v-if="open" class="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/30 dark:bg-black/60 p-4 pt-[8vh]" @mousedown.self="emit('close')">
                <div :class="['w-full rounded-xl border border-line bg-surface shadow-2xl', width]">
                    <header class="flex items-center px-5 py-3.5 border-b border-line">
                        <h2 class="flex-1 text-base font-semibold">{{ title }}</h2>
                        <button class="rounded-lg p-1 text-muted hover:bg-hover hover:text-fg" aria-label="Fermer" @click="emit('close')">
                            <X class="size-5" />
                        </button>
                    </header>
                    <div class="p-5"><slot /></div>
                    <footer v-if="$slots.footer" class="flex justify-end gap-2 px-5 py-3 border-t border-line bg-surface-2 rounded-b-xl">
                        <slot name="footer" />
                    </footer>
                </div>
            </div>
        </Transition>
    </Teleport>
</template>
