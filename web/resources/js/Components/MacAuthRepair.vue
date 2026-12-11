<script setup>
import { computed } from 'vue';
import { usePage } from '@inertiajs/vue3';
import { AlertTriangle, CheckCircle2, Eye } from 'lucide-vue-next';
import Button from './ui/Button.vue';
import ChangeList from './ChangeList.vue';
import { http } from '../lib/api';
import { useJobFlow } from '../lib/useJobFlow';

/**
 * Authentification MAC inopérante : réglages globaux manquants sur l'équipement (activation globale, domaine,
 * schéma RADIUS), signalés par le plug-in dans facts.mac_auth_issue. Prévisualisation puis application.
 */
const props = defineProps({ device: { type: Object, required: true } });

const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const flow = useJobFlow({ successMessage: 'Authentification MAC rétablie : rebranchez les appareils (ou redémarrez leur port) pour qu\'ils rejoignent leur VLAN.' });

function preview() {
    flow.preview(() => http.post(`/devices/${props.device.id}/mac-auth`, { dry_run: true }));
}
</script>

<template>
    <div class="space-y-2 rounded-lg bg-warn/10 p-3 text-sm">
        <div class="flex gap-2 text-warn"><AlertTriangle class="mt-0.5 size-4 shrink-0" /><span>{{ device.facts.mac_auth_issue }}</span></div>
        <p class="text-xs text-muted">
            Le switch n'envoie alors aucune requête RADIUS : les appareils restent dans le VLAN du port. Cause fréquente :
            redémarrage alors que la configuration n'avait pas été enregistrée.
        </p>
        <template v-if="canOperate">
            <div v-if="flow.state.value === 'error'" class="flex gap-2 rounded-lg bg-bad/10 p-3 text-bad"><AlertTriangle class="size-4 shrink-0" />{{ flow.error.value }}</div>
            <ChangeList v-if="flow.state.value === 'preview' && flow.changes.value.length" :changes="flow.changes.value" />
            <p v-if="flow.state.value === 'preview' && !flow.changes.value.length" class="flex items-center gap-2 text-ok">
                <CheckCircle2 class="size-4" /> Réglages déjà en place : relancez une synchronisation pour mettre à jour l'état.
            </p>
            <div class="flex gap-2">
                <Button v-if="flow.state.value !== 'preview'" size="sm" variant="primary" :icon="Eye"
                    :loading="flow.state.value === 'previewing'" @click="preview">Réparer…</Button>
                <template v-else>
                    <Button size="sm" @click="flow.reset()">Annuler</Button>
                    <Button v-if="flow.changes.value.length" size="sm" variant="primary" :loading="flow.state.value === 'applying'" @click="flow.apply()">Appliquer</Button>
                </template>
            </div>
        </template>
    </div>
</template>
