<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronUp, Loader2, X, XCircle } from 'lucide-vue-next';
import { JOB_LABELS } from '../lib/api';
import Gauge from './ui/Gauge.vue';
import { dismissJob, jobProgress, pinJob, setDetailed } from '../lib/jobProgress';

/**
 * Fenêtre de suivi des tâches longues (synchronisation, application, export, analyse…) : avancement en direct
 * écrit par le moteur, en vue synthétique (étapes) ou détaillée (lectures, commandes). Voir lib/jobProgress.
 */
const SYNTHETIC = new Set(['step', 'info', 'warn', 'error']);
const collapsed = ref({});
const now = ref(Date.now());
const clock = setInterval(() => (now.value = Date.now()), 1000);
onBeforeUnmount(() => clearInterval(clock));

const jobs = computed(() => jobProgress.jobs.slice(-3)); // 3 tâches au plus à l'écran
const hidden = computed(() => Math.max(0, jobProgress.jobs.length - 3));

function title(j) {
    const label = j.title || JOB_LABELS[j.type] || 'Tâche';
    return `${label}${j.dryRun ? ' (prévisualisation)' : ''}${j.device ? ' — ' + j.device : ''}`;
}
const visibleEvents = (j) => (jobProgress.detailed ? j.events : j.events.filter((e) => SYNTHETIC.has(e.level)));
function elapsed(j) {
    const s = Math.max(0, Math.round(((j.finishedAt || now.value) - j.startedAt) / 1000));
    return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, '0')} s`;
}
function time(e) {
    const d = new Date(String(e.created_at).replace(' ', 'T') + (String(e.created_at).endsWith('Z') ? '' : 'Z'));
    return isNaN(d) ? '' : d.toLocaleTimeString('fr-FR');
}
const LEVEL_CLASS = { step: 'font-medium text-fg', info: 'text-fg', detail: 'text-muted', warn: 'text-warn', error: 'text-bad' };

// défilement automatique vers la dernière ligne, sauf si l'utilisateur est remonté dans le journal
const boxes = {};
const follow = ref({});
function onScroll(j, el) {
    follow.value[j.id] = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
    if (!follow.value[j.id]) pinJob(j);
}
watch(() => jobProgress.jobs.map((j) => j.events.length).join() + jobProgress.detailed, async () => {
    await nextTick();
    for (const j of jobProgress.jobs) {
        const el = boxes[j.id];
        if (el && follow.value[j.id] !== false) el.scrollTop = el.scrollHeight;
    }
});
</script>

<template>
    <div class="pointer-events-none fixed bottom-4 left-1/2 z-[55] flex w-[calc(100%-2rem)] max-w-2xl -translate-x-1/2 flex-col gap-2">
        <p v-if="hidden" class="pointer-events-auto self-center rounded-full bg-surface-2 px-3 py-1 text-xs text-muted shadow">
            + {{ hidden }} autre(s) tâche(s) en cours
        </p>
        <TransitionGroup enter-from-class="translate-y-2 opacity-0" leave-to-class="opacity-0" enter-active-class="transition duration-200" leave-active-class="transition duration-150">
            <section v-for="j in jobs" :key="j.id" class="pointer-events-auto overflow-hidden rounded-xl border border-line bg-surface shadow-xl"
                role="status" aria-live="polite" @pointerdown="pinJob(j)">
                <header class="flex items-center gap-2.5 border-b border-line px-3.5 py-2.5">
                    <Loader2 v-if="j.status === 'queued' || j.status === 'running'" class="size-4 shrink-0 animate-spin text-primary" />
                    <CheckCircle2 v-else-if="j.status === 'done'" class="size-4 shrink-0 text-ok" />
                    <XCircle v-else class="size-4 shrink-0 text-bad" />
                    <div class="min-w-0 flex-1">
                        <div class="truncate text-sm font-medium">{{ title(j) }}</div>
                        <div class="text-xs text-muted">
                            {{ { queued: 'En file d\'attente', running: 'En cours', done: 'Terminé', failed: 'En échec' }[j.status] || j.status }}
                            · {{ elapsed(j) }}
                        </div>
                    </div>
                    <div class="flex rounded-md border border-line p-0.5 text-xs">
                        <button :class="['rounded px-2 py-0.5', !jobProgress.detailed ? 'bg-primary-soft text-primary' : 'text-muted hover:text-fg']" @click="setDetailed(false)">Synthèse</button>
                        <button :class="['rounded px-2 py-0.5', jobProgress.detailed ? 'bg-primary-soft text-primary' : 'text-muted hover:text-fg']" @click="setDetailed(true)">Détaillé</button>
                    </div>
                    <button class="text-muted hover:text-fg" :title="collapsed[j.id] ? 'Afficher le journal' : 'Masquer le journal'" @click="collapsed[j.id] = !collapsed[j.id]">
                        <component :is="collapsed[j.id] ? ChevronUp : ChevronDown" class="size-4" />
                    </button>
                    <button class="text-muted hover:text-fg" :title="j.finishedAt ? 'Fermer' : 'Masquer (la tâche continue)'" aria-label="Fermer" @click="dismissJob(j)">
                        <X class="size-4" />
                    </button>
                </header>
                <Gauge v-if="j.progress && (j.status === 'running' || j.status === 'queued')" :progress="j.progress" class="border-b border-line px-3.5 py-2" />
                <div v-if="!collapsed[j.id]" :ref="(el) => (boxes[j.id] = el)" class="nm-mono max-h-64 overflow-y-auto px-3.5 py-2 text-xs leading-relaxed"
                    @scroll="(e) => onScroll(j, e.target)">
                    <p v-if="!visibleEvents(j).length" class="text-muted">
                        {{ j.status === 'queued' ? 'En attente du moteur (une autre tâche est peut-être en cours sur cet équipement)…' : 'Démarrage…' }}
                    </p>
                    <div v-for="e in visibleEvents(j)" :key="e.id" :class="['flex gap-2 whitespace-pre-wrap break-words', LEVEL_CLASS[e.level]]">
                        <span class="shrink-0 text-muted/70 tabular-nums">{{ time(e) }}</span>
                        <AlertTriangle v-if="e.level === 'warn'" class="mt-0.5 size-3 shrink-0" />
                        <span :class="e.level === 'detail' && 'pl-3'">{{ e.message }}</span>
                    </div>
                </div>
                <p v-if="j.status === 'failed' && j.error" class="flex gap-2 border-t border-line bg-bad/10 px-3.5 py-2 text-xs text-bad">
                    <XCircle class="mt-0.5 size-3.5 shrink-0" />{{ j.error }}
                </p>
            </section>
        </TransitionGroup>
    </div>
</template>
