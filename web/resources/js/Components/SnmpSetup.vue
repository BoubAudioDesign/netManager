<script setup>
import { computed } from 'vue';
import { usePage } from '@inertiajs/vue3';
import { Activity, AlertTriangle, CheckCircle2, Eye } from 'lucide-vue-next';
import Button from './ui/Button.vue';
import Badge from './ui/Badge.vue';
import ChangeList from './ChangeList.vue';
import { ago } from '../lib/format';
import { http } from '../lib/api';
import { useJobFlow } from '../lib/useJobFlow';

/** Supervision temps réel d'un équipement : état du sondage SNMP et configuration de l'agent / des traps. */
const props = defineProps({ device: { type: Object, required: true } });

const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const configurable = computed(() => !!props.device.facts?.snmp_configurable);
const native = computed(() => ['netgear', 'snmp'].includes(props.device.plugin));
const flow = useJobFlow({ successMessage: 'Supervision SNMP configurée : sondage en temps réel actif.' });

const STATES = {
    ok: ['green', 'Temps réel actif'],
    configured: ['blue', 'Configuré, premier sondage en cours'],
    error: ['amber', 'Sondage SNMP en erreur'],
};
const state = computed(() => STATES[props.device.snmp_state] || ['gray', native.value ? 'En attente du premier sondage' : 'Non configuré']);

function preview() {
    flow.preview(() => http.post(`/devices/${props.device.id}/snmp`, { dry_run: true }));
}
</script>

<template>
    <div class="space-y-3">
        <div class="flex flex-wrap items-center gap-2">
            <Activity class="size-4 text-muted" />
            <span class="font-medium">Supervision temps réel (SNMP)</span>
            <Badge :tone="state[0]">{{ state[1] }}</Badge>
            <span v-if="device.snmp_polled_at" class="text-xs text-muted">dernier sondage {{ ago(device.snmp_polled_at) }}</span>
        </div>
        <p class="text-xs text-muted">
            État des ports, vitesse, trafic, PoE et table MAC relus toutes les quelques secondes en SNMP ; les traps
            (port connecté / déconnecté, redémarrage) déclenchent une mise à jour immédiate. La configuration reste lue
            par la collecte complète, moins fréquente.
        </p>
        <p v-if="device.snmp_state === 'error' && device.snmp_error" class="rounded-lg bg-warn/10 px-3 py-2 text-xs text-warn">{{ device.snmp_error }}</p>

        <template v-if="configurable && canOperate">
            <div v-if="flow.state.value === 'error'" class="flex gap-2 rounded-lg bg-bad/10 p-3 text-sm text-bad"><AlertTriangle class="size-4 shrink-0" />{{ flow.error.value }}</div>
            <ChangeList v-if="flow.state.value === 'preview' && flow.changes.value.length" :changes="flow.changes.value" />
            <p v-if="flow.state.value === 'preview' && !flow.changes.value.length" class="flex items-center gap-2 text-sm text-ok">
                <CheckCircle2 class="size-4" /> L'équipement est déjà configuré : il ne reste qu'à activer le sondage.
            </p>
            <div class="flex gap-2">
                <Button v-if="flow.state.value !== 'preview'" size="sm" :variant="device.snmp_state === 'ok' ? 'secondary' : 'primary'" :icon="Eye"
                    :loading="flow.state.value === 'previewing'" @click="preview">
                    {{ device.snmp_state ? 'Vérifier / reconfigurer' : 'Activer le temps réel' }}
                </Button>
                <template v-else>
                    <Button size="sm" @click="flow.reset()">Annuler</Button>
                    <Button size="sm" variant="primary" :loading="flow.state.value === 'applying'" @click="flow.apply()">
                        {{ flow.changes.value.length ? 'Appliquer' : 'Activer le sondage' }}
                    </Button>
                </template>
            </div>
        </template>
        <p v-else-if="!configurable && !native" class="text-xs text-muted">Configuration SNMP automatique non disponible pour ce plug-in.</p>
    </div>
</template>
