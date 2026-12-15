<script setup>
import { computed, ref } from 'vue';
import { Palette, RotateCcw } from 'lucide-vue-next';
import Button from './ui/Button.vue';
import Modal from './ui/Modal.vue';
import { COLOR_GROUPS, chartColors, colorsVersion, setColors, themeColor } from '../lib/colors';
import { isDark } from '../lib/theme';

/** Bouton de l'en-tête : couleurs des courbes, jauges, faces avant et charge de la carte (préférence personnelle). */
const open = ref(false);
// couleurs du thème, relues quand le thème ou les choix changent
const defaults = computed(() => {
    void isDark.value;
    void colorsVersion.value;
    return Object.fromEntries(COLOR_GROUPS.flatMap((g) => g.items.map(([k]) => [k, themeColor(k)])));
});
const current = (key) => chartColors.value[key] || defaults.value[key];
const custom = computed(() => Object.keys(chartColors.value).length > 0);

function pick(key, value) {
    setColors({ ...chartColors.value, [key]: value });
}
function reset(key) {
    const { [key]: _, ...rest } = chartColors.value;
    setColors(rest);
}
</script>

<template>
    <button class="grid size-9 place-items-center rounded-lg text-muted hover:bg-hover hover:text-fg" title="Couleurs des graphiques et jauges"
        aria-label="Couleurs des graphiques et jauges" @click="open = true">
        <Palette class="size-[18px]" />
    </button>
    <Modal :open="open" title="Couleurs des graphiques et jauges" @close="open = false">
        <p class="mb-4 text-xs text-muted">
            Vos choix s'appliquent tout de suite, aux thèmes clair et sombre, et sont enregistrés dans votre profil.
            Une couleur non modifiée suit le thème.
        </p>
        <section v-for="g in COLOR_GROUPS" :key="g.title" class="mb-4 last:mb-0">
            <h3 class="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">{{ g.title }}</h3>
            <div class="divide-y divide-line rounded-lg border border-line">
                <label v-for="[key, label] in g.items" :key="key" class="flex items-center gap-3 px-3 py-1.5">
                    <input type="color" :value="current(key)" class="h-7 w-10 cursor-pointer rounded border border-line bg-transparent p-0.5"
                        @input="pick(key, $event.target.value)" />
                    <span class="flex-1 text-sm">{{ label }}</span>
                    <span class="font-mono text-[11px] text-muted">{{ current(key) }}</span>
                    <button type="button" :class="['rounded p-1 text-muted hover:bg-hover hover:text-fg', !chartColors[key] && 'invisible']"
                        title="Couleur du thème" @click.prevent="reset(key)">
                        <RotateCcw class="size-3.5" />
                    </button>
                </label>
            </div>
        </section>
        <template #footer>
            <Button v-if="custom" :icon="RotateCcw" @click="setColors({})">Tout réinitialiser</Button>
            <Button variant="primary" @click="open = false">Fermer</Button>
        </template>
    </Modal>
</template>
