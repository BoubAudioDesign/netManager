<script setup>
import { computed, inject, ref, watch } from 'vue';
import { Link } from '@inertiajs/vue3';
import { ArrowUp } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import { bps, speed } from '../../lib/format';
import { deviceInterfaces, useCatalog, useLive } from '../../lib/traffic';

/**
 * Face avant d'un switch : dans chaque prise active, deux jauges verticales (entrant, sortant) et le taux
 * d'utilisation du port (sens le plus chargé, rapporté à la vitesse négociée). Réglage : cfg.device_id.
 */
const props = defineProps({ cfg: { type: Object, default: () => ({}) } });
const deviceId = computed(() => props.cfg?.device_id || null);
const catalog = useCatalog();
const device = computed(() => catalog.value?.devices.find((d) => d.id === deviceId.value) || null);
const openPortHistory = inject('openPortHistory', () => {});

const ports = ref([]);
watch(deviceId, async (id) => {
    ports.value = id ? (await deviceInterfaces(id)).filter((i) => i.physical) : [];
}, { immediate: true });
// valeurs instantanées partagées (toutes les 5 s) ; état et vitesse aussi, pour suivre les branchements
const live = useLive(() => ports.value.map((p) => p.id));
const merged = computed(() => ports.value.map((p) => ({ ...p, ...(live[p.id] || {}) })));

// équipement hors ligne (même acquitté) : carte teintée de rouge ; état relu avec les valeurs instantanées
const offline = computed(() => (merged.value[0]?.device_status ?? device.value?.status) === 'offline');
const offlineStyle = {
    backgroundImage: 'linear-gradient(color-mix(in srgb, var(--nm-bad) 9%, transparent), color-mix(in srgb, var(--nm-bad) 9%, transparent))',
    borderColor: 'color-mix(in srgb, var(--nm-bad) 35%, var(--nm-line))',
};

const isFiber = (p) => ['sfp', 'sfp-plus'].includes(p.type);
const lastCopper = computed(() => Math.max(-1, ...merged.value.filter((p) => !isFiber(p)).map((p) => p.position ?? -1)));
const fiber = computed(() => merged.value.filter((p) => isFiber(p) && (p.position ?? Infinity) > lastCopper.value));
const copper = computed(() => merged.value.filter((p) => !fiber.value.includes(p)));
// une grille à la largeur du widget (pas de défilement) : cuivre sur 1 rangée jusqu'à 12 ports, sinon 2 (impairs en haut),
// puis un espace et les SFP ; chaque prise est carrée et son contenu suit sa taille (unités cqw)
const nRows = computed(() => (copper.value.length > 12 ? 2 : 1));
const fiberRows = computed(() => Math.min(nRows.value, fiber.value.length));
const copperCols = computed(() => Math.ceil(copper.value.length / nRows.value));
const cells = computed(() => [
    ...copper.value.map((p, i) => ({ p, row: (i % nRows.value) + 1, col: Math.floor(i / nRows.value) + 1 })),
    ...fiber.value.map((p, i) => ({ p, row: (i % fiberRows.value) + 1, col: copperCols.value + 2 + Math.floor(i / fiberRows.value) })),
]);
const gridStyle = computed(() => {
    const cols = [`repeat(${copperCols.value}, minmax(0, 1fr))`];
    if (fiber.value.length) cols.push('minmax(0, 0.5fr)', `repeat(${Math.ceil(fiber.value.length / fiberRows.value)}, minmax(0, 1fr))`);
    return { gridTemplateColumns: cols.join(' '), maxWidth: `${(copperCols.value + (fiber.value.length ? 4.5 : 0)) * 3.25}rem` };
});

const active = (p) => p.oper_up && p.admin_up !== false;
const pct = (v, p) => (p.speed_mbps && v != null ? Math.min(100, (v / (p.speed_mbps * 1e6)) * 100) : null);
function load(p) {
    const i = pct(p.rx_bps, p);
    const o = pct(p.tx_bps, p);
    return { in: i, out: o, max: i == null && o == null ? null : Math.max(i ?? 0, o ?? 0) };
}
const pctText = (v) => (v == null ? '—' : v > 0 && v < 1 ? '<1' : Math.round(v));
const barColor = (v, base) => (v >= 95 ? 'bg-load-crit' : v >= 80 ? 'bg-load-warn' : base);
const textTone = (v) => (v >= 95 ? 'text-load-crit' : v >= 80 ? 'text-load-warn' : 'text-fg');
// hauteur minimale visible dès qu'il y a du trafic
const barHeight = (v) => (v == null || v <= 0 ? '0%' : `${Math.max(4, v)}%`);

function tooltip(p) {
    if (!active(p)) return `${p.name} · ${p.admin_up === false ? 'désactivé' : 'déconnecté'}${p.vlan ? ` · VLAN ${p.vlan}${p.vlan_name ? ` ${p.vlan_name}` : ''}` : ''}`;
    const l = load(p);
    return [
        `${p.name} · ${speed(p.speed_mbps)}${p.vlan ? ` · VLAN ${p.vlan}${p.vlan_name ? ` ${p.vlan_name}` : ''}` : ''}`,
        `entrant ${bps(p.rx_bps)}${l.in != null ? ` (${l.in.toFixed(1)} %)` : ''}`,
        `sortant ${bps(p.tx_bps)}${l.out != null ? ` (${l.out.toFixed(1)} %)` : ''}`,
        p.neighbor_name ? `→ ${p.neighbor_name}` : p.comment,
    ].filter(Boolean).join(' · ');
}
</script>

<template>
    <Card class="h-full" :style="offline ? offlineStyle : undefined" :title="device ? device.name : 'Switch'"
        :subtitle="offline ? 'Hors ligne' : ports.length ? `${merged.filter(active).length} port(s) actif(s) sur ${ports.length}` : ''">
        <template v-if="deviceId" #actions>
            <span class="flex items-center gap-1 text-[11px] text-muted"><i class="h-2.5 w-1.5 rounded-sm bg-traffic-in" /> Entrant</span>
            <span class="flex items-center gap-1 text-[11px] text-muted"><i class="h-2.5 w-1.5 rounded-sm bg-traffic-out" /> Sortant</span>
            <Link :href="`/traffic?tab=ports&device=${deviceId}`" class="ml-2 text-xs text-primary hover:underline">Détail</Link>
        </template>
        <template v-if="deviceId && ports.length">
            <div class="rounded-xl border border-line bg-surface-2 p-2">
                <div class="mx-auto grid gap-1" :style="gridStyle">
                    <button v-for="c in cells" :key="c.p.id" type="button" :title="tooltip(c.p)"
                        :style="{ gridRow: c.row, gridColumn: c.col, ...(c.p.admin_up !== false && c.p.vlan_color ? { borderColor: c.p.vlan_color } : {}) }"
                        :class="['@container relative flex aspect-square min-w-0 flex-col items-center border p-[6%] transition hover:border-primary',
                                 isFiber(c.p) ? 'rounded-none' : 'rounded-md',
                                 active(c.p) ? 'border-line bg-surface' : c.p.admin_up === false ? 'border-dashed border-muted/50 bg-transparent' : 'border-transparent bg-[var(--nm-port-off)]']"
                        @click="openPortHistory(c.p.id)">
                        <span class="text-[clamp(6px,24cqw,11px)] font-semibold leading-none tabular-nums text-muted">{{ c.p.number ?? c.p.name }}</span>
                        <template v-if="active(c.p)">
                            <span class="my-[6%] flex min-h-0 w-full flex-1 items-end justify-center gap-[6cqw]">
                                <span class="relative h-full w-[18cqw] overflow-hidden rounded-sm bg-surface-2">
                                    <span :class="['absolute inset-x-0 bottom-0 rounded-sm transition-[height] duration-700', barColor(load(c.p).in, 'bg-traffic-in')]"
                                        :style="{ height: barHeight(load(c.p).in) }" />
                                </span>
                                <span class="relative h-full w-[18cqw] overflow-hidden rounded-sm bg-surface-2">
                                    <span :class="['absolute inset-x-0 bottom-0 rounded-sm transition-[height] duration-700', barColor(load(c.p).out, 'bg-traffic-out')]"
                                        :style="{ height: barHeight(load(c.p).out) }" />
                                </span>
                            </span>
                            <span :class="['text-[clamp(6px,24cqw,11px)] font-semibold leading-none tabular-nums', textTone(load(c.p).max)]">
                                {{ pctText(load(c.p).max) }}<template v-if="load(c.p).max != null">%</template>
                            </span>
                        </template>
                        <ArrowUp v-if="c.p.is_uplink" class="absolute left-0.5 top-0.5 size-[22cqw] max-h-3 max-w-3 text-primary" />
                    </button>
                </div>
            </div>
        </template>
        <EmptyState v-else-if="!deviceId" title="Aucun équipement choisi" text="Personnaliser → roue dentée du widget pour choisir le switch." />
        <div v-else class="py-8 text-center text-xs text-muted">Chargement…</div>
    </Card>
</template>
