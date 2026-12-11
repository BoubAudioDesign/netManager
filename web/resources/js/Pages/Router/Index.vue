<script setup>
import { Head, Link } from '@inertiajs/vue3';
import { Router } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Badge from '../../Components/ui/Badge.vue';
import StatusDot from '../../Components/ui/StatusDot.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import { useSort } from '../../lib/useSort';
import { bps, portNum, portTitle, uptime } from '../../lib/format';

const props = defineProps({ router: Object, interfaces: Array });
const ifSort = useSort(() => props.interfaces.filter((x) => x.oper_up || !x.physical), 'router-interfaces');
</script>

<template>
    <Head title="Routeur" />
    <div class="space-y-5">
        <Card v-if="router">
            <div class="flex flex-wrap items-center gap-4">
                <span class="grid size-12 place-items-center rounded-lg bg-primary-soft text-primary"><Router class="size-6" /></span>
                <div class="flex-1">
                    <Link :href="`/devices/${router.id}`" class="text-lg font-semibold hover:text-primary">{{ router.name }}</Link>
                    <div class="flex flex-wrap items-center gap-x-4 text-sm text-muted">
                        <StatusDot :status="router.status" label />
                        <span>{{ router.model }}</span><span>RouterOS {{ router.os_version }}</span><span>Uptime {{ uptime(router.uptime_seconds) }}</span>
                        <span v-if="router.facts.wan_interface">WAN : <b class="text-fg">{{ router.facts.wan_interface }}</b></span>
                    </div>
                </div>
            </div>
            <div class="mt-4 overflow-x-auto">
                <table class="nm-table">
                    <thead><tr><SortTh :sort="ifSort" k="name">Interface</SortTh><SortTh :sort="ifSort" k="type">Type</SortTh>
                        <SortTh :sort="ifSort" k="oper_up">État</SortTh><SortTh :sort="ifSort" k="rx_bps" align="right">↓</SortTh>
                        <SortTh :sort="ifSort" k="tx_bps" align="right">↑</SortTh></tr></thead>
                    <tbody>
                        <tr v-for="i in ifSort.rows.value" :key="i.id">
                            <td class="nm-mono" :title="portTitle(i)">{{ i.physical ? portNum(i) : i.name }} <Badge v-if="router.facts.wan_interface === i.name" tone="blue">WAN</Badge></td>
                            <td>{{ i.type }}</td>
                            <td><Badge :tone="i.oper_up ? 'green' : 'gray'">{{ i.oper_up ? 'Actif' : 'Inactif' }}</Badge></td>
                            <td class="text-right tabular-nums">{{ bps(i.rx_bps) }}</td>
                            <td class="text-right tabular-nums">{{ bps(i.tx_bps) }}</td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </Card>
        <Card v-else><EmptyState :icon="Router" title="Aucun routeur" text="Ajoutez le routeur principal dans Équipements." /></Card>
    </div>
</template>
