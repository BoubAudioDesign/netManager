<script setup>
import { computed, reactive, watch } from 'vue';
import { usePage } from '@inertiajs/vue3';
import { AlertTriangle, ArrowUp, CheckCircle2, Eye, RotateCw, Zap } from 'lucide-vue-next';
import Button from './ui/Button.vue';
import Field from './ui/Field.vue';
import Toggle from './ui/Toggle.vue';
import Badge from './ui/Badge.vue';
import ChangeList from './ChangeList.vue';
import { bps, speed } from '../lib/format';
import { http } from '../lib/api';
import { runJob, useJobFlow } from '../lib/useJobFlow';

const props = defineProps({
    device: { type: Object, required: true },
    port: { type: Object, required: true },
    vlans: { type: Array, required: true },
});
const emit = defineEmits(['applied']);

const page = usePage();
const canEdit = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const vlanCapable = computed(() => ['access', 'trunk'].includes(props.port.mode));

const form = reactive({});
function load() {
    Object.assign(form, {
        admin_up: props.port.admin_up,
        mode: vlanCapable.value ? props.port.mode : null,
        pvid: props.port.pvid || 1,
        tagged_vlans: [...(props.port.tagged_vlans || [])],
        poe_mode: props.port.poe_mode,
        force: false,
    });
}
load();

const flow = useJobFlow({ successMessage: `Port ${props.port.name} mis à jour.`, onApplied: () => emit('applied') });
watch(() => props.port, () => { load(); flow.reset(); });
watch(form, () => { if (flow.state.value === 'preview') flow.reset(); }, { deep: true });

const dirty = computed(() =>
    form.admin_up !== props.port.admin_up ||
    (props.port.poe_supported && form.poe_mode !== props.port.poe_mode) ||
    (vlanCapable.value && (form.mode !== props.port.mode || Number(form.pvid) !== Number(props.port.pvid) ||
        (form.mode === 'trunk' && [...form.tagged_vlans].sort().join() !== [...props.port.tagged_vlans].sort().join()))),
);

function toggleVlan(vid) {
    const i = form.tagged_vlans.indexOf(vid);
    i >= 0 ? form.tagged_vlans.splice(i, 1) : form.tagged_vlans.push(vid);
}

function preview() {
    flow.preview(() => http.put(`/devices/${props.device.id}/interfaces/${props.port.id}`, { ...form, dry_run: true }));
}

const cycling = reactive({ on: false });
function poeCycle() {
    if (!confirm(`Couper puis rétablir l'alimentation PoE du port ${props.port.name} ?`)) return;
    cycling.on = true;
    runJob(() => http.post(`/devices/${props.device.id}/interfaces/${props.port.id}/poe-cycle`), {
        success: 'Cycle PoE effectué.',
        pending: () => (cycling.on = false),
        reload: false,
    });
}
</script>

<template>
    <div class="space-y-5">
        <!-- Résumé -->
        <div class="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            <div>
                <div class="nm-label">État</div>
                <Badge :tone="!port.admin_up ? 'gray' : port.oper_up ? 'green' : 'amber'">
                    {{ !port.admin_up ? 'Désactivé' : port.oper_up ? 'Connecté' : 'Déconnecté' }}
                </Badge>
            </div>
            <div><div class="nm-label">Vitesse</div>{{ port.oper_up ? speed(port.speed_mbps) : '—' }}</div>
            <div><div class="nm-label">Réception</div>{{ bps(port.rx_bps) }}</div>
            <div><div class="nm-label">Émission</div>{{ bps(port.tx_bps) }}</div>
        </div>
        <div v-if="port.neighbor_name || port.comment" class="text-sm text-muted">
            <span v-if="port.neighbor_name">Raccordé à <b class="text-fg">{{ port.neighbor_name }}</b></span>
            <span v-if="port.comment"> · {{ port.comment }}</span>
        </div>
        <div v-if="port.is_uplink" class="flex items-start gap-2 rounded-lg bg-primary-soft p-3 text-xs text-primary">
            <ArrowUp class="mt-0.5 size-4 shrink-0" />
            Port montant / trunk : la désactivation ou la modification des VLAN demandent une confirmation renforcée.
        </div>

        <fieldset :disabled="!canEdit" class="space-y-5">
            <Toggle v-model="form.admin_up" label="Port activé" description="Ouvrir ou fermer le port" />

            <div v-if="vlanCapable" class="space-y-3">
                <div class="nm-label">Mode VLAN</div>
                <div class="inline-flex rounded-lg border border-line p-0.5">
                    <button v-for="m in [['access', 'Accès'], ['trunk', 'Trunk']]" :key="m[0]" type="button"
                        :class="['rounded-md px-3 py-1 text-sm', form.mode === m[0] ? 'bg-primary text-white' : 'text-muted hover:text-fg']"
                        @click="form.mode = m[0]">{{ m[1] }}</button>
                </div>
                <Field :label="form.mode === 'trunk' ? 'VLAN natif (non taggé)' : 'VLAN'">
                    <select v-model.number="form.pvid" class="nm-input">
                        <option v-for="v in vlans" :key="v.vid" :value="v.vid">{{ v.vid }} — {{ v.name }}</option>
                    </select>
                </Field>
                <div v-if="form.mode === 'trunk'">
                    <div class="nm-label">VLAN taggés</div>
                    <div class="flex flex-wrap gap-1.5">
                        <button v-for="v in vlans" :key="v.vid" type="button"
                            :class="['rounded-full border px-2.5 py-1 text-xs transition', form.tagged_vlans.includes(v.vid) ? 'border-primary bg-primary-soft text-primary' : 'border-line text-muted hover:text-fg']"
                            @click="toggleVlan(v.vid)">{{ v.vid }} · {{ v.name }}</button>
                    </div>
                </div>
            </div>
            <p v-else class="text-xs text-muted">Port routé (hors bridge) : configuration VLAN non applicable ici.</p>

            <div v-if="port.poe_supported" class="space-y-2">
                <div class="nm-label flex items-center gap-1"><Zap class="size-3.5 text-warn" /> PoE
                    <span v-if="port.poe_power_w" class="ml-1 text-fg">{{ port.poe_power_w }} W</span>
                    <span v-if="port.poe_status" class="ml-1">({{ port.poe_status }})</span>
                </div>
                <div class="flex flex-wrap items-center gap-2">
                    <select v-model="form.poe_mode" class="nm-input w-auto">
                        <option value="auto-on">Automatique</option>
                        <option value="forced-on">Forcé</option>
                        <option value="off">Désactivé</option>
                    </select>
                    <Button size="sm" :icon="RotateCw" :loading="cycling.on" @click="poeCycle">Redémarrer l'appareil</Button>
                </div>
            </div>
        </fieldset>

        <!-- Prévisualisation / application -->
        <div v-if="canEdit" class="space-y-3 border-t border-line pt-4">
            <div v-if="flow.state.value === 'error'" class="space-y-2 rounded-lg bg-bad/10 p-3 text-sm text-bad">
                <div class="flex gap-2"><AlertTriangle class="mt-0.5 size-4 shrink-0" />{{ flow.error.value }}</div>
                <label v-if="flow.needsForce.value" class="flex items-center gap-2 text-fg">
                    <input v-model="form.force" type="checkbox" class="accent-[var(--nm-primary)]" />
                    Je confirme la modification de ce port montant
                </label>
            </div>
            <ChangeList v-if="flow.state.value === 'preview' && flow.changes.value.length" :changes="flow.changes.value" />
            <p v-if="flow.state.value === 'preview' && !flow.changes.value.length" class="flex items-center gap-2 text-sm text-ok">
                <CheckCircle2 class="size-4" /> L'équipement est déjà dans cet état.
            </p>
            <div class="flex justify-end gap-2">
                <Button v-if="flow.state.value !== 'preview'" variant="primary" :icon="Eye" :disabled="!dirty"
                    :loading="flow.state.value === 'previewing'" @click="preview">Prévisualiser</Button>
                <template v-else>
                    <Button @click="flow.reset()">Modifier</Button>
                    <Button variant="primary" :disabled="!flow.changes.value.length" :loading="flow.state.value === 'applying'" @click="flow.apply()">
                        Appliquer
                    </Button>
                </template>
            </div>
        </div>
    </div>
</template>
