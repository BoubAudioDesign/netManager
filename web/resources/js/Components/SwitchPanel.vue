<script setup>
import { computed } from 'vue';
import { AlertTriangle, ArrowUp, Globe, Loader2, Zap } from 'lucide-vue-next';
import { portNum, speed } from '../lib/format';
import { isAsleep, linkIssueInfo } from '../lib/linkIssue';
import { internetInfo } from '../lib/internet';

/** Vue « face avant » : ports colorés selon l'état et la vitesse, comme sur l'équipement. */
const props = defineProps({
    interfaces: { type: Array, required: true },
    selected: { type: String, default: null },
    // ports en cours de modification : nom → queued | running
    busy: { type: Object, default: () => ({}) },
    compact: Boolean,
});
const emit = defineEmits(['select']);

const physical = computed(() => props.interfaces.filter((i) => i.physical));
const hasInternet = computed(() => physical.value.some((p) => p.internet));
const isFiber = (p) => ['sfp', 'sfp-plus'].includes(p.type);
// Bloc séparé : uniquement les cages SFP situées après les ports cuivre (fin de façade). Un port « combo »
// (cuivre / SFP, ex. 21-24 d'une 2510G) avec un module inséré garde sa place parmi les ports cuivre.
const lastCopper = computed(() => Math.max(-1, ...physical.value.filter((p) => !isFiber(p)).map((p) => p.position ?? -1)));
const fiber = computed(() => physical.value.filter((p) => isFiber(p) && (p.position ?? Infinity) > lastCopper.value));
const copper = computed(() => physical.value.filter((p) => !fiber.value.includes(p)));

function rows(list) {
    if (list.length <= 12) return [list];
    return [list.filter((_, i) => i % 2 === 0), list.filter((_, i) => i % 2 === 1)];
}

function color(p) {
    if (!p.admin_up) return 'bg-transparent border-dashed border-muted/50 text-muted';
    if (!p.oper_up) return 'bg-[var(--nm-port-off)] border-transparent text-muted';
    const s = p.speed_mbps || 0;
    if (s >= 10000) return 'bg-[var(--nm-port-10g)] border-transparent text-white';
    if (s >= 1000) return 'bg-[var(--nm-port-1g)] border-transparent text-white';
    return 'bg-[var(--nm-port-100)] border-transparent text-white';
}

// bordure à la couleur du VLAN auquel le port est raccordé (calculé par le serveur : PortVlan)
const vlanBorder = (p) => (p.admin_up && p.vlan_color ? { borderColor: p.vlan_color, borderWidth: '1px' } : undefined);

function tooltip(p) {
    const parts = [p.name, p.oper_up ? speed(p.speed_mbps) : p.admin_up ? 'Déconnecté' : 'Désactivé'];
    if (p.mode === 'trunk') parts.push(`Trunk ${p.tagged_vlans.join(', ')}`);
    else if (p.mac_auth && p.active_vlans?.length) parts.push(`VLAN ${p.active_vlans.join(', ')} (auth. MAC, défaut ${p.pvid})`);
    else if (p.pvid) parts.push(`VLAN ${p.pvid}${p.vlan_name ? ` ${p.vlan_name}` : ''}${p.mac_auth ? ' (auth. MAC, défaut)' : ''}`);
    if (p.internet) parts.push(internetInfo(p.internet));
    if (p.poe_power_w) parts.push(`PoE ${p.poe_power_w} W`);
    if (p.neighbor_name) parts.push(`→ ${p.neighbor_name}`);
    if (p.endpoint_names?.length) parts.push(p.endpoint_names.join(', '));
    if (p.oper_up && p.physical && !p.is_uplink && p.connected) {
        parts.push(p.connected.total ? p.connected.items.slice(0, 3).map((c) => c.mac).join(', ') + (p.connected.total > 3 ? ` +${p.connected.total - 3}` : '') : 'aucune MAC apprise');
    }
    if (p.link_issue) parts.push(`⚠ ${linkIssueInfo(p)?.short} : ${linkIssueInfo(p)?.text}`);
    if (p.comment) parts.push(p.comment);
    if (props.busy?.[p.name]) parts.push(props.busy[p.name] === 'running' ? 'Mise à jour en cours…' : 'Mise à jour en attente…');
    return parts.join(' · ');
}
</script>

<template>
    <div class="overflow-x-auto">
        <div class="inline-flex items-center gap-4 rounded-xl border border-line bg-surface-2 p-3">
            <div v-for="(group, gi) in [copper, fiber].filter((g) => g.length)" :key="gi" class="relative flex flex-col gap-1.5">
                <span v-if="group === fiber && !compact" class="absolute -top-3 left-0 right-0 text-center text-[8px] font-semibold uppercase leading-none tracking-wider text-muted">SFP</span>
                <div v-for="(row, ri) in rows(group)" :key="ri" class="flex gap-1.5">
                    <button
                        v-for="p in row"
                        :key="p.name"
                        type="button"
                        :title="tooltip(p)"
                        :style="vlanBorder(p)"
                        :class="[
                            'relative grid place-items-center border-2 text-[10px] font-semibold tabular-nums transition',
                            compact ? 'h-7 w-8' : 'h-9 w-10',
                            isFiber(p) ? 'rounded-none' : 'rounded-md',
                            color(p),
                            selected === p.name ? 'ring-2 ring-primary ring-offset-2 ring-offset-surface-2' : 'hover:brightness-110',
                            busy?.[p.name] && selected !== p.name ? 'ring-2 ring-warn ring-offset-1 ring-offset-surface-2 animate-pulse' : '',
                        ]"
                        @click="emit('select', p)"
                    >
                        <span v-if="isFiber(p)" class="pointer-events-none absolute inset-1 border border-current opacity-40" />
                        {{ portNum(p) }}
                        <span v-if="isFiber(p) && !fiber.includes(p)" class="absolute -bottom-1.5 rounded bg-surface px-0.5 text-[7px] leading-tight text-muted"
                            title="Port combo : module SFP inséré">SFP</span>
                        <Zap v-if="p.poe_power_w > 0" class="absolute -right-1 -top-1 size-3.5 rounded-full bg-surface p-0.5 text-warn" />
                        <Loader2 v-if="busy?.[p.name]" :class="['absolute -bottom-1.5 -right-1.5 size-4 rounded-full bg-surface p-0.5 text-warn', busy[p.name] === 'running' && 'animate-spin']" />
                        <!-- liaison Internet : globe et mode (A : détection automatique, M : manuelle) -->
                        <span v-if="p.internet" :class="['absolute -left-1.5 -top-1.5 flex items-center rounded-full bg-surface px-0.5 text-[7px] font-bold leading-[10px]',
                            p.internet.mode === 'auto' ? 'text-warn' : 'text-primary']"><Globe class="size-2.5" />{{ p.internet.mode === 'auto' ? 'A' : 'M' }}</span>
                        <ArrowUp v-else-if="p.is_uplink" class="absolute -left-1 -top-1 size-3.5 rounded-full bg-surface p-0.5 text-primary" />
                        <AlertTriangle v-if="p.link_issue" :class="['absolute -bottom-1.5 -left-1.5 size-4 rounded-full bg-surface p-0.5', isAsleep(p) ? 'text-warn' : 'text-bad']" />
                    </button>
                </div>
            </div>
        </div>
        <div v-if="!compact" class="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted">
            <span class="flex items-center gap-1"><i class="size-2.5 rounded-sm bg-[var(--nm-port-10g)]" /> 10 G</span>
            <span class="flex items-center gap-1"><i class="size-2.5 rounded-sm bg-[var(--nm-port-1g)]" /> 1 G</span>
            <span class="flex items-center gap-1"><i class="size-2.5 rounded-sm bg-[var(--nm-port-100)]" /> 10/100</span>
            <span class="flex items-center gap-1"><i class="size-2.5 rounded-sm bg-[var(--nm-port-off)]" /> Déconnecté</span>
            <span class="flex items-center gap-1"><i class="size-2.5 rounded-sm border border-dashed border-muted" /> Désactivé</span>
            <span class="flex items-center gap-1"><i class="grid size-2.5 place-items-center border border-muted"><i class="size-1.5 border border-muted/60" /></i> SFP</span>
            <span class="flex items-center gap-1"><Zap class="size-3 text-warn" /> PoE</span>
            <span class="flex items-center gap-1"><ArrowUp class="size-3 text-primary" /> Montant</span>
            <template v-if="hasInternet">
                <span class="flex items-center gap-0.5 text-primary"><Globe class="size-3" /><b class="text-[9px]">M</b><span class="ml-0.5 text-muted">Internet (manuel)</span></span>
                <span class="flex items-center gap-0.5 text-warn"><Globe class="size-3" /><b class="text-[9px]">A</b><span class="ml-0.5 text-muted">Internet (détection auto.)</span></span>
            </template>
        </div>
    </div>
</template>
