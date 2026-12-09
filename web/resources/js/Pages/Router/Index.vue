<script setup>
import { Head, Link } from '@inertiajs/vue3';
import { Archive, CheckCircle2, Circle, CircleDashed, Construction, Gauge, Globe, ListTree, Router, Shield } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Badge from '../../Components/ui/Badge.vue';
import StatusDot from '../../Components/ui/StatusDot.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import { useSort } from '../../lib/useSort';
import { bps, uptime } from '../../lib/format';

const props = defineProps({ router: Object, interfaces: Array });
const ifSort = useSort(() => props.interfaces.filter((x) => x.oper_up || !x.physical), 'router-interfaces');

// avancement de la configuration du routeur (done : fait, partial : en partie, todo : à venir)
const STATES = {
    done: { label: 'Disponible', tone: 'green', icon: CheckCircle2, cls: 'text-ok' },
    partial: { label: 'En partie', tone: 'amber', icon: CircleDashed, cls: 'text-warn' },
    todo: { label: 'À venir', tone: 'gray', icon: Circle, cls: 'text-muted' },
};
const roadmap = [
    {
        icon: Shield, title: 'Pare-feu', state: 'partial', href: '/firewall',
        done: ['Règles ordonnées (glisser-déposer), verrouillage', 'Zones et matrice des flux (façon UniFi)', 'Politiques Limité / services courants',
            'Groupes d\'adresses et de ports', 'Sauvegarde automatique avant application'],
        todo: ['NAT (redirections de ports, masquerade)', 'Restauration d\'une sauvegarde en un clic'],
    },
    {
        icon: Globe, title: 'Adressage IP & VLAN', state: 'partial', href: '/vlans',
        done: ['VLAN propagés sur le bridge et les ports'],
        todo: ['Adresses IP des interfaces', 'Création d\'interfaces VLAN', 'Routes statiques'],
    },
    {
        icon: Archive, title: 'Sauvegarde & export', state: 'done',
        done: ['Export de configuration (tous les modules)', 'Sauvegarde des règles du pare-feu'], todo: ['Export quotidien automatique'],
    },
    {
        icon: ListTree, title: 'DHCP & DNS', state: 'todo',
        done: ['Baux DHCP lus (clients, noms d\'hôtes)'], todo: ['Serveurs DHCP par VLAN', 'Baux statiques', 'DNS local'],
    },
    { icon: Gauge, title: 'QoS & files', state: 'todo', done: [], todo: ['Limitation de débit (simple queues, queue tree)'] },
];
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
                            <td class="nm-mono">{{ i.name }} <Badge v-if="router.facts.wan_interface === i.name" tone="blue">WAN</Badge></td>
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

        <Card>
            <template #title>
                <h2 class="flex items-center gap-2 text-sm font-semibold"><Construction class="size-4 text-warn" /> Configuration du routeur — avancement</h2>
            </template>
            <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
                <component :is="u.href ? Link : 'div'" v-for="u in roadmap" :key="u.title" :href="u.href"
                    :class="['block rounded-lg border p-4', u.state === 'todo' ? 'border-dashed border-line' : 'border-line', u.href && 'transition hover:border-primary']">
                    <div class="mb-2 flex items-center gap-2">
                        <component :is="u.icon" :class="['size-5', STATES[u.state].cls]" />
                        <span class="text-sm font-medium">{{ u.title }}</span>
                        <div class="flex-1" />
                        <Badge :tone="STATES[u.state].tone">{{ STATES[u.state].label }}</Badge>
                    </div>
                    <ul class="space-y-1 text-xs">
                        <li v-for="t in u.done" :key="t" class="flex gap-1.5"><CheckCircle2 class="mt-px size-3.5 shrink-0 text-ok" />{{ t }}</li>
                        <li v-for="t in u.todo" :key="t" class="flex gap-1.5 text-muted"><Circle class="mt-px size-3.5 shrink-0" />{{ t }}</li>
                    </ul>
                </component>
            </div>
        </Card>
    </div>
</template>
