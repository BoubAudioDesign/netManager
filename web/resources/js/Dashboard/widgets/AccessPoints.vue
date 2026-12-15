<script setup>
import { inject } from 'vue';
import { Link } from '@inertiajs/vue3';
import { Wifi } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import StatusDot from '../../Components/ui/StatusDot.vue';

defineProps({ aps: Array });
const openDevice = inject('openDevice');
</script>

<template>
    <Card class="h-full" title="Bornes wifi" flush>
        <template #actions><Link href="/wifi" class="text-xs text-primary hover:underline">Gérer</Link></template>
        <ul v-if="aps.length" class="divide-y divide-line">
            <li v-for="ap in aps" :key="ap.id" class="flex cursor-pointer items-center gap-3 px-4 py-2.5 hover:bg-hover" @click="openDevice(ap.id)">
                <StatusDot :status="ap.status" :adoption="ap.adoption_state" />
                <div class="min-w-0 flex-1">
                    <div class="truncate text-sm">{{ ap.name }}</div>
                    <div class="text-xs text-muted">{{ ap.model }}</div>
                </div>
                <span class="text-xs text-muted">{{ ap.clients_count }} client(s)</span>
            </li>
        </ul>
        <EmptyState v-else :icon="Wifi" title="Aucune borne" text="Les bornes sont découvertes via CAPsMAN et les voisins du routeur." />
    </Card>
</template>
