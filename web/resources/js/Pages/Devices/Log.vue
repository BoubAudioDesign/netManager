<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { Head, usePage } from '@inertiajs/vue3';
import { Download, Pause, Play, Search, Trash2 } from 'lucide-vue-next';
import Button from '../../Components/ui/Button.vue';
import { errorMessage, http } from '../../lib/api';
import { initTheme } from '../../lib/theme';

/**
 * Journal de l'équipement en temps réel, dans une fenêtre à part (ouverte depuis la fiche de l'équipement).
 * Le moteur garde la connexion ouverte entre deux lectures ; la page interroge toutes les 2 s.
 */
defineOptions({ layout: false });
const props = defineProps({ device: Object });
initTheme(usePage().props.auth?.user?.theme);

const INTERVAL = 2000;
const MAX_LINES = 5000;
const entries = ref([]);
const cursor = ref(null);
const paused = ref(false);
const follow = ref(true);
const error = ref(null);
const lastOk = ref(null);
const q = ref('');
const level = ref('all'); // all | warn | error
const box = ref(null);
let timer = null;
let stopped = false;

const shown = computed(() => {
    const s = q.value.trim().toLowerCase();
    return entries.value.filter((e) =>
        (level.value === 'all' || (level.value === 'warn' ? ['warn', 'error'].includes(e.level) : e.level === 'error'))
        && (!s || `${e.time} ${e.topics} ${e.message}`.toLowerCase().includes(s)));
});
const LEVEL_CLASS = { error: 'text-bad', warn: 'text-warn', debug: 'text-muted', info: '' };

async function tick() {
    if (stopped) return;
    if (!paused.value) {
        try {
            const { data } = await http.get(`/devices/${props.device.id}/log/feed`, {
                params: cursor.value ? { cursor: cursor.value } : { limit: 300 },
            });
            if (data.entries?.length) {
                entries.value.push(...data.entries);
                if (entries.value.length > MAX_LINES) entries.value.splice(0, entries.value.length - MAX_LINES);
                if (follow.value) nextTick(() => box.value && (box.value.scrollTop = box.value.scrollHeight));
            }
            cursor.value = data.cursor ?? cursor.value;
            error.value = null;
            lastOk.value = new Date();
        } catch (e) {
            error.value = errorMessage(e);
        }
    }
    timer = setTimeout(tick, error.value ? INTERVAL * 3 : INTERVAL);
}
onMounted(tick);
onBeforeUnmount(() => {
    stopped = true;
    clearTimeout(timer);
});

function onScroll() {
    const el = box.value;
    follow.value = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
}
function download() {
    const text = entries.value.map((e) => `${e.time}\t${e.topics}\t${e.message}`).join('\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
    a.download = `journal-${props.device.name}-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.log`;
    a.click();
    URL.revokeObjectURL(a.href);
}
</script>

<template>
    <Head :title="`Journal — ${device.name}`" />
    <div class="flex h-screen flex-col bg-bg text-fg">
        <header class="flex flex-wrap items-center gap-3 border-b border-line bg-surface px-4 py-2.5">
            <div class="min-w-0">
                <div class="font-semibold">Journal en direct — {{ device.name }}</div>
                <div class="text-xs text-muted">
                    <span class="nm-mono">{{ device.host }}</span><span v-if="device.model"> · {{ device.model }}</span>
                    ·
                    <span v-if="error" class="text-bad">erreur de lecture</span>
                    <span v-else-if="paused" class="text-warn">en pause</span>
                    <span v-else class="inline-flex items-center gap-1 text-ok"><span class="size-1.5 animate-pulse rounded-full bg-ok" />en direct</span>
                    · {{ entries.length }} ligne(s)
                </div>
            </div>
            <div class="flex-1" />
            <div class="relative">
                <Search class="pointer-events-none absolute left-2.5 top-2 size-4 text-muted" />
                <input v-model="q" class="nm-input h-8 w-56 pl-8 text-sm" placeholder="Filtrer (texte, sujet)…" />
            </div>
            <select v-model="level" class="nm-input h-8 w-auto text-sm">
                <option value="all">Tous les niveaux</option>
                <option value="warn">Avertissements et erreurs</option>
                <option value="error">Erreurs</option>
            </select>
            <Button size="sm" :icon="paused ? Play : Pause" @click="paused = !paused">{{ paused ? 'Reprendre' : 'Pause' }}</Button>
            <Button size="sm" :icon="Download" :disabled="!entries.length" @click="download">Télécharger</Button>
            <Button size="sm" variant="ghost" :icon="Trash2" title="Effacer l'affichage (le journal de l'équipement n'est pas modifié)" @click="entries = []" />
        </header>
        <p v-if="error" class="border-b border-bad/30 bg-bad/10 px-4 py-2 text-sm text-bad">{{ error }} — nouvel essai automatique.</p>
        <div ref="box" class="nm-mono flex-1 overflow-y-auto px-4 py-2 text-xs leading-relaxed" @scroll="onScroll">
            <p v-if="!entries.length && !error" class="text-muted">Lecture du journal…</p>
            <div v-for="e in shown" :key="e.id" :class="['flex gap-3 whitespace-pre-wrap break-words', LEVEL_CLASS[e.level]]">
                <span class="shrink-0 tabular-nums text-muted">{{ e.time }}</span>
                <span class="w-40 shrink-0 truncate text-muted" :title="e.topics">{{ e.topics }}</span>
                <span>{{ e.message }}</span>
            </div>
        </div>
        <footer v-if="!follow" class="border-t border-line bg-surface px-4 py-1.5 text-xs text-muted">
            Défilement automatique suspendu —
            <button class="text-primary hover:underline" @click="box.scrollTop = box.scrollHeight; follow = true">revenir aux dernières lignes</button>
        </footer>
    </div>
</template>
