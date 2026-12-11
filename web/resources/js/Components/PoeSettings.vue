<script setup>
import { computed, reactive, watch } from 'vue';
import { usePage } from '@inertiajs/vue3';
import { AlertTriangle, CheckCircle2, Eye, Power, PowerOff, Zap } from 'lucide-vue-next';
import Button from './ui/Button.vue';
import Field from './ui/Field.vue';
import Toggle from './ui/Toggle.vue';
import ChangeList from './ChangeList.vue';
import { http } from '../lib/api';
import { useJobFlow } from '../lib/useJobFlow';

/** Options PoE globales : formulaire généré à partir de la description fournie par le plug-in. */
const props = defineProps({
    device: { type: Object, required: true },
    interfaces: { type: Array, required: true },
});

const page = usePage();
const canEdit = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const poe = computed(() => props.device.facts?.poe || {});
const ports = computed(() => props.interfaces.filter((i) => i.poe_supported));
const usedW = computed(() => poe.value.used_w ?? ports.value.reduce((s, i) => s + (i.poe_power_w || 0), 0));
const powered = computed(() => ports.value.filter((i) => (i.poe_power_w || 0) > 0).length);

const form = reactive({ settings: {}, enable_all: false, disable_all: false });
let snapshot = '';
function load() {
    form.settings = { ...(poe.value.global || {}) };
    form.enable_all = false;
    form.disable_all = false;
    snapshot = JSON.stringify(form);
}
load();

const flow = useJobFlow({ successMessage: 'Configuration PoE appliquée.' });
// rafraîchissement automatique : le formulaire suit l'équipement tant qu'il n'a pas été modifié
watch(() => props.device, (d, old) => {
    if (d.id !== old?.id) { load(); flow.reset(); return; }
    if (JSON.stringify(form) === snapshot && flow.state.value === 'idle') load();
});
watch(form, () => { if (flow.state.value === 'preview') flow.reset(); }, { deep: true });

const changed = computed(() => {
    const g = poe.value.global || {};
    const settings = Object.fromEntries(Object.entries(form.settings).filter(([k, v]) => v !== g[k]));
    return { settings, dirty: Object.keys(settings).length > 0 || form.enable_all || form.disable_all };
});

function setAll(on) {
    form.enable_all = on;
    form.disable_all = !on;
}

function preview() {
    flow.preview((dry) => http.put(`/devices/${props.device.id}/poe`, {
        settings: changed.value.settings, enable_all: form.enable_all, disable_all: form.disable_all, dry_run: dry,
    }));
}
</script>

<template>
    <div class="space-y-6 p-4">
        <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div :class="['rounded-lg border p-3', poe.enabled_ports === 0 ? 'border-warn/60' : 'border-line']"
                :title="poe.enabled_ports === 0 ? 'Le PoE n\'est activé sur aucun port : sur ce modèle il s\'active port par port. Utilisez « Activer sur tous les ports » ou la fiche de chaque port.' : null">
                <div class="nm-label">Ports PoE actifs <Zap v-if="poe.enabled_ports === 0" class="inline size-3.5 text-warn" /></div>
                <div class="text-lg font-semibold tabular-nums">{{ poe.enabled_ports ?? ports.filter((p) => p.poe_mode !== 'off').length }} / {{ poe.ports ?? ports.length }}</div>
            </div>
            <div class="rounded-lg border border-line p-3">
                <div class="nm-label">Appareils alimentés</div>
                <div class="text-lg font-semibold tabular-nums">{{ powered }}</div>
            </div>
            <div class="rounded-lg border border-line p-3">
                <div class="nm-label">Consommation</div>
                <div class="text-lg font-semibold tabular-nums">{{ (usedW || 0).toFixed(1) }} W</div>
            </div>
            <div class="rounded-lg border border-line p-3">
                <div class="nm-label">Budget PoE</div>
                <div class="text-lg font-semibold tabular-nums">{{ poe.budget_w ? poe.budget_w + ' W' : '—' }}</div>
            </div>
        </div>

        <fieldset :disabled="!canEdit" class="grid gap-5 lg:grid-cols-2">
            <template v-for="opt in poe.options || []" :key="opt.key">
                <Field v-if="opt.type === 'int'" :label="opt.label" :hint="opt.hint">
                    <input v-model.number="form.settings[opt.key]" type="number" :min="opt.min" :max="opt.max" class="nm-input w-32" />
                </Field>
                <Toggle v-else v-model="form.settings[opt.key]" :label="opt.label" :description="opt.hint" />
            </template>
        </fieldset>

        <div v-if="canEdit" class="flex flex-wrap items-center gap-2 border-t border-line pt-4">
            <span class="nm-label mb-0 mr-2">Tous les ports PoE :</span>
            <Button size="sm" :icon="Power" :variant="form.enable_all ? 'primary' : 'secondary'" @click="setAll(true)">Activer</Button>
            <Button size="sm" :icon="PowerOff" :variant="form.disable_all ? 'danger' : 'secondary'" @click="setAll(false)">Désactiver</Button>
            <Button v-if="form.enable_all || form.disable_all" size="sm" variant="ghost" @click="form.enable_all = form.disable_all = false">Annuler</Button>
            <span v-if="form.disable_all" class="text-xs text-bad">Coupe l'alimentation de tous les appareils PoE (bornes, téléphones, caméras…)</span>
        </div>

        <div v-if="canEdit" class="space-y-3">
            <div v-if="flow.state.value === 'error'" class="flex gap-2 rounded-lg bg-bad/10 p-3 text-sm text-bad"><AlertTriangle class="size-4 shrink-0" />{{ flow.error.value }}</div>
            <ChangeList v-if="flow.state.value === 'preview' && flow.changes.value.length" :changes="flow.changes.value" />
            <p v-if="flow.state.value === 'preview' && !flow.changes.value.length" class="flex items-center gap-2 text-sm text-ok"><CheckCircle2 class="size-4" /> Rien à modifier.</p>
            <div class="flex justify-end gap-2">
                <Button v-if="flow.state.value !== 'preview'" variant="primary" :icon="Eye" :disabled="!changed.dirty"
                    :loading="flow.state.value === 'previewing'" @click="preview">{{ flow.label.value }}</Button>
                <template v-else>
                    <Button @click="flow.reset()">Modifier</Button>
                    <Button variant="primary" :disabled="!flow.changes.value.length" :loading="flow.state.value === 'applying'" @click="flow.apply()">Appliquer</Button>
                </template>
            </div>
        </div>
    </div>
</template>
