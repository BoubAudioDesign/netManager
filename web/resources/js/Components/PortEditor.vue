<script setup>
import { computed, reactive, watch } from 'vue';
import { usePage } from '@inertiajs/vue3';
import { AlertTriangle, ArrowUp, CheckCircle2, Eye, Loader2, RotateCw, Zap } from 'lucide-vue-next';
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
    busy: { type: String, default: null }, // modification en attente / en cours sur ce port
});
const emit = defineEmits(['applied']);

const page = usePage();
const canEdit = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const vlanCapable = computed(() => ['access', 'trunk'].includes(props.port.mode));

const form = reactive({});
let snapshot = '';
function load() {
    Object.assign(form, {
        description: props.port.comment || '',
        admin_up: props.port.admin_up,
        mac_auth: !!props.port.mac_auth,
        mac_auth_multi_vlan: !!props.port.mac_auth_multi_vlan,
        mode: vlanCapable.value ? props.port.mode : null,
        pvid: props.port.pvid || 1,
        tagged_vlans: [...(props.port.tagged_vlans || [])],
        poe_mode: props.port.poe_mode,
        poe_priority: props.port.poe_priority,
        poe_max_w: props.port.poe_max_w,
        force: false,
    });
    snapshot = JSON.stringify(form);
}
load();

const flow = useJobFlow({ successMessage: `Port ${props.port.name} mis à jour.`, onApplied: () => emit('applied') });
// rafraîchissement automatique : le formulaire suit l'équipement tant qu'il n'a pas été modifié
watch(() => props.port, (port, old) => {
    if (port.id !== old?.id) { load(); flow.reset(); return; }
    if (JSON.stringify(form) === snapshot && flow.state.value === 'idle') load();
});
watch(form, () => { if (flow.state.value === 'preview') flow.reset(); }, { deep: true });

const macAuthCapable = computed(() => props.port.physical && !!props.device.facts?.mac_auth_supported);
const multiVlanCapable = computed(() => macAuthCapable.value && !!props.device.facts?.mac_auth_multi_vlan_supported);
watch(() => form.mac_auth, (on) => { if (!on) form.mac_auth_multi_vlan = false; });
const poeOptions = computed(() => props.device.facts?.poe?.port_options || []);
const poeMaxRange = computed(() => props.device.facts?.poe?.max_power_range_w || [1, 30]);

const dirty = computed(() =>
    form.description.trim() !== (props.port.comment || '').trim() ||
    form.admin_up !== props.port.admin_up ||
    (macAuthCapable.value && form.mac_auth !== !!props.port.mac_auth) ||
    (multiVlanCapable.value && form.mac_auth_multi_vlan !== !!props.port.mac_auth_multi_vlan) ||
    (props.port.poe_supported && (form.poe_mode !== props.port.poe_mode || form.poe_priority !== props.port.poe_priority ||
        (form.poe_max_w ?? null) !== (props.port.poe_max_w ?? null))) ||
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
        <p v-if="busy" class="flex items-center gap-2 rounded-lg bg-warn/10 p-3 text-sm text-warn">
            <Loader2 :class="['size-4 shrink-0', busy === 'running' && 'animate-spin']" />
            {{ busy === 'running' ? 'Mise à jour du port en cours sur l’équipement…' : 'Mise à jour du port en attente…' }}
        </p>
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
        <div v-if="port.mac_auth" class="text-sm text-muted">
            Authentification MAC{{ port.mac_auth_multi_vlan ? ' multi-VLAN' : '' }} ·
            <template v-if="port.active_vlans?.length">VLAN actif <b class="text-fg">{{ port.active_vlans.join(', ') }}</b> (VLAN par défaut du port : {{ port.pvid }})</template>
            <template v-else>aucun device authentifié, VLAN par défaut {{ port.pvid }}</template>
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
            <Field label="Nom du port" hint="Enregistré sur l'équipement (description du port) et repris dans netManager ; vide : supprimé">
                <input v-model="form.description" class="nm-input" maxlength="64" :placeholder="port.name" />
            </Field>
            <Toggle v-model="form.admin_up" label="Port activé" description="Ouvrir ou fermer le port" />
            <Toggle v-if="macAuthCapable" v-model="form.mac_auth" label="Authentification MAC (RADIUS)"
                description="Seuls les devices autorisés (Accès réseau) passent, dans le VLAN qui leur est attribué" />
            <div v-if="multiVlanCapable && form.mac_auth" class="ml-6 border-l border-line pl-4">
                <Toggle v-model="form.mac_auth_multi_vlan" label="Multi-VLAN"
                    description="Plusieurs devices sur ce port (derrière un petit switch), chacun dans son propre VLAN. Sinon, tous doivent avoir le même VLAN." />
            </div>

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
                <div v-if="poeOptions.length" class="grid gap-3 sm:grid-cols-2">
                    <Field v-if="poeOptions.includes('priority')" label="Priorité" hint="Budget dépassé : les ports critiques sont coupés en dernier">
                        <select v-model="form.poe_priority" class="nm-input">
                            <option value="low">Basse</option>
                            <option value="high">Haute</option>
                            <option value="critical">Critique</option>
                        </select>
                    </Field>
                    <Field v-if="poeOptions.includes('max_power')" label="Puissance maximale (W)" :hint="`Vide : selon la classe de l'appareil (max ${poeMaxRange[1]} W)`">
                        <input v-model.number="form.poe_max_w" type="number" step="0.1" :min="poeMaxRange[0]" :max="poeMaxRange[1]" class="nm-input"
                            @input="form.poe_max_w = form.poe_max_w === '' ? null : form.poe_max_w" />
                    </Field>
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
