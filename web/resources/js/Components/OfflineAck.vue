<script setup>
import { computed, ref, watch } from 'vue';
import { usePage } from '@inertiajs/vue3';
import { BellOff } from 'lucide-vue-next';
import { http } from '../lib/api';
import { ago } from '../lib/format';
import { toastError } from '../lib/toasts';

/**
 * Acquittement de la panne d'un équipement hors ligne (équipement temporaire débranché…) : il ne compte plus
 * comme défaut dans la synthèse. L'acquittement tombe tout seul quand l'équipement est revu en ligne.
 */
const props = defineProps({ device: { type: Object, required: true } });
const emit = defineEmits(['change']);
const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const ack = ref(props.device.offline_ack);
watch(() => props.device.offline_ack, (v) => (ack.value = v));
const busy = ref(false);
const shown = computed(() => props.device.adoption_state === 'managed' && props.device.status === 'offline' && (ack.value || canOperate.value));
const title = computed(() => (ack.value
    ? `Panne acquittée${ack.value.by ? ` par ${ack.value.by}` : ''} ${ago(ack.value.at)} : l'équipement ne compte plus comme hors ligne dans la synthèse, jusqu'à son retour en ligne.${canOperate.value ? ' Cliquer pour annuler.' : ''}`
    : "Acquitter : l'équipement ne comptera plus comme hors ligne dans la synthèse, jusqu'à son retour en ligne."));

async function toggle() {
    if (!canOperate.value || busy.value) return;
    busy.value = true;
    try {
        const url = `/devices/${props.device.id}/offline-ack`;
        ack.value = (ack.value ? await http.delete(url) : await http.post(url)).data.offline_ack;
        emit('change', ack.value);
    } catch (e) {
        toastError(e);
    } finally {
        busy.value = false;
    }
}
</script>

<template>
    <button v-if="shown" type="button" :title="title" :disabled="busy" @click.stop="toggle"
        :class="['inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] transition',
                 ack ? 'bg-surface-2 text-muted' : 'text-muted hover:bg-hover hover:text-fg',
                 !canOperate && 'cursor-default']">
        <BellOff class="size-3.5" />
        <span v-if="ack">acquitté</span>
        <span v-else class="sr-only">Acquitter</span>
    </button>
</template>
