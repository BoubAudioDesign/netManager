<script setup>
/**
 * Jauge d'avancement d'une tâche (net_jobs.progress : { label, done, total, percent, text }).
 * Sans pourcentage (durée inconnue : installation, redémarrage), barre animée.
 */
defineProps({ progress: { type: Object, required: true } });
</script>

<template>
    <div class="space-y-1">
        <div class="flex items-baseline justify-between gap-3 text-xs">
            <span class="font-medium">{{ progress.label }}</span>
            <span class="tabular-nums text-muted">
                <template v-if="progress.percent != null">{{ progress.percent.toFixed(0) }} %</template>
                <template v-if="progress.text"> · {{ progress.text }}</template>
            </span>
        </div>
        <div class="h-2 overflow-hidden rounded-full bg-surface-2">
            <div v-if="progress.percent != null" class="h-full rounded-full bg-primary transition-[width] duration-700"
                :style="{ width: `${Math.min(100, progress.percent)}%` }" />
            <div v-else class="nm-gauge-busy h-full w-1/3 rounded-full bg-primary/70" />
        </div>
    </div>
</template>

<style scoped>
.nm-gauge-busy {
    animation: nm-gauge 1.6s ease-in-out infinite;
}
@keyframes nm-gauge {
    0% { transform: translateX(-100%); }
    100% { transform: translateX(300%); }
}
</style>
