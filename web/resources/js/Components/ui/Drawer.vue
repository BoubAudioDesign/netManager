<script setup>
import { onBeforeUnmount, onMounted } from 'vue';
import { X } from 'lucide-vue-next';

const props = defineProps({
    open: Boolean,
    title: { type: String, default: '' },
    subtitle: { type: String, default: '' },
    width: { type: String, default: 'max-w-xl' },
});
const emit = defineEmits(['close']);

function onKey(e) {
    if (e.key === 'Escape' && props.open) emit('close');
}
onMounted(() => window.addEventListener('keydown', onKey));
onBeforeUnmount(() => window.removeEventListener('keydown', onKey));
</script>

<template>
    <Teleport to="body">
        <Transition enter-from-class="opacity-0" leave-to-class="opacity-0" enter-active-class="transition-opacity duration-200" leave-active-class="transition-opacity duration-150">
            <div v-if="open" class="fixed inset-0 z-40 bg-black/25 dark:bg-black/50" @click="emit('close')" />
        </Transition>
        <Transition enter-from-class="translate-x-full" leave-to-class="translate-x-full" enter-active-class="transition-transform duration-250 ease-out" leave-active-class="transition-transform duration-200 ease-in">
            <aside v-if="open" :class="['fixed inset-y-0 right-0 z-50 flex w-full flex-col bg-surface border-l border-line shadow-2xl', width]">
                <header class="flex items-start gap-3 px-5 py-4 border-b border-line">
                    <div class="min-w-0 flex-1">
                        <slot name="header">
                            <h2 class="text-base font-semibold truncate">{{ title }}</h2>
                            <p v-if="subtitle" class="text-xs text-muted truncate">{{ subtitle }}</p>
                        </slot>
                    </div>
                    <button class="rounded-lg p-1.5 text-muted hover:bg-hover hover:text-fg" aria-label="Fermer" @click="emit('close')">
                        <X class="size-5" />
                    </button>
                </header>
                <div class="flex-1 overflow-y-auto"><slot /></div>
                <footer v-if="$slots.footer" class="flex items-center justify-end gap-2 px-5 py-3 border-t border-line bg-surface-2">
                    <slot name="footer" />
                </footer>
            </aside>
        </Transition>
    </Teleport>
</template>
