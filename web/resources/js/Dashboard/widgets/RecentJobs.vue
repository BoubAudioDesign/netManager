<script setup>
import { Link } from '@inertiajs/vue3';
import Card from '../../Components/ui/Card.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import JobStatus from '../../Components/JobStatus.vue';
import { ago } from '../../lib/format';
import { JOB_LABELS } from '../../lib/api';

defineProps({ jobs: Array });
</script>

<template>
    <Card class="h-full" title="Activité récente" flush>
        <template #actions><Link href="/journal" class="text-xs text-primary hover:underline">Journal</Link></template>
        <ul v-if="jobs.length" class="divide-y divide-line">
            <li v-for="j in jobs" :key="j.id" class="flex items-center gap-3 px-4 py-2.5 text-sm">
                <JobStatus :status="j.status" />
                <div class="min-w-0 flex-1">
                    <div class="truncate">
                        {{ JOB_LABELS[j.type] || j.type }}<span v-if="j.dry_run" class="text-muted"> (aperçu)</span>
                        <span v-if="j.device" class="text-muted"> · {{ j.device }}</span>
                    </div>
                    <div v-if="j.error" class="truncate text-xs text-bad">{{ j.error }}</div>
                </div>
                <span class="text-xs text-muted whitespace-nowrap">{{ ago(j.created_at) }}</span>
            </li>
        </ul>
        <EmptyState v-else title="Aucune activité" />
    </Card>
</template>
