<script setup>
import { CheckCircle2, Info, X, XCircle } from 'lucide-vue-next';
import { dismiss, toasts } from '../lib/toasts';

const icons = { success: CheckCircle2, error: XCircle, info: Info };
const colors = { success: 'text-ok', error: 'text-bad', info: 'text-primary' };
</script>

<template>
    <div class="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[calc(100%-2rem)] max-w-sm flex-col gap-2">
        <TransitionGroup enter-from-class="translate-y-2 opacity-0" leave-to-class="opacity-0" enter-active-class="transition duration-200" leave-active-class="transition duration-150">
            <div v-for="t in toasts" :key="t.id" class="pointer-events-auto flex items-start gap-2.5 rounded-xl border border-line bg-surface px-3.5 py-3 shadow-lg">
                <component :is="icons[t.tone]" :class="['mt-0.5 size-4 shrink-0', colors[t.tone]]" />
                <p class="flex-1 text-sm">{{ t.message }}</p>
                <button class="text-muted hover:text-fg" aria-label="Fermer" @click="dismiss(t.id)"><X class="size-4" /></button>
            </div>
        </TransitionGroup>
    </div>
</template>
