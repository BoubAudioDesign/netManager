<script setup>
import { computed } from 'vue';
import { Monitor, Moon, Sun } from 'lucide-vue-next';
import { cycleTheme, themePref } from '../lib/theme';

const icon = computed(() => ({ light: Sun, dark: Moon, system: Monitor })[themePref.value]);
const label = computed(() => ({ light: 'Thème clair', dark: 'Thème sombre', system: 'Thème du système' })[themePref.value]);
</script>

<template>
    <button class="grid size-9 place-items-center rounded-lg text-muted hover:bg-hover hover:text-fg" :title="label + ' (cliquer pour changer)'" :aria-label="label" @click="cycleTheme">
        <component :is="icon" class="size-[18px]" />
    </button>
</template>
