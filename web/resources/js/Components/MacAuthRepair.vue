<script setup>
import { computed } from 'vue';
import { usePage } from '@inertiajs/vue3';
import { AlertTriangle, CheckCircle2, Wrench } from 'lucide-vue-next';
import Button from './ui/Button.vue';
import Modal from './ui/Modal.vue';
import ChangeList from './ChangeList.vue';
import { http } from '../lib/api';
import { useJobFlow } from '../lib/useJobFlow';

/**
 * Authentification MAC inopérante : réglages globaux manquants sur l'équipement (activation globale, domaine,
 * schéma RADIUS), signalés par le plug-in dans facts.mac_auth_issue. Bouton orange parmi ceux de la fiche,
 * explication au survol ; la prévisualisation (si elle n'est pas désactivée) s'ouvre dans une fenêtre.
 */
const props = defineProps({ device: { type: Object, required: true } });

const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const flow = useJobFlow({ successMessage: 'Authentification MAC rétablie : rebranchez les appareils (ou redémarrez leur port) pour qu\'ils rejoignent leur VLAN.' });
const tip = computed(() => `${props.device.facts.mac_auth_issue} Le switch n'envoie alors aucune requête RADIUS : les appareils restent `
    + 'dans le VLAN du port. Cause fréquente : redémarrage alors que la configuration n\'avait pas été enregistrée.');
const open = computed(() => ['preview', 'applying', 'error'].includes(flow.state.value));

function preview() {
    flow.preview((dry) => http.post(`/devices/${props.device.id}/mac-auth`, { dry_run: dry }));
}
</script>

<template>
    <Button v-if="canOperate" :icon="Wrench" :title="tip" class="!border-warn/60 !text-warn" :loading="flow.state.value === 'previewing'" @click="preview">
        Réparer l'auth. MAC
    </Button>
    <span v-else class="inline-flex items-center gap-1 text-sm text-warn" :title="tip"><AlertTriangle class="size-4" />Auth. MAC inopérante</span>

    <Modal :open="open" title="Réparer l'authentification MAC" @close="flow.reset()">
        <div class="space-y-3 text-sm">
            <div v-if="flow.state.value === 'error'" class="flex gap-2 rounded-lg bg-bad/10 p-3 text-bad"><AlertTriangle class="size-4 shrink-0" />{{ flow.error.value }}</div>
            <ChangeList v-if="flow.changes.value.length" :changes="flow.changes.value" />
            <p v-else-if="flow.state.value === 'preview'" class="flex items-center gap-2 text-ok">
                <CheckCircle2 class="size-4" /> Réglages déjà en place : relancez une synchronisation pour mettre à jour l'état.
            </p>
        </div>
        <template #footer>
            <Button @click="flow.reset()">Fermer</Button>
            <Button v-if="flow.state.value !== 'error' && flow.changes.value.length" variant="primary" :loading="flow.state.value === 'applying'" @click="flow.apply()">Appliquer</Button>
        </template>
    </Modal>
</template>
