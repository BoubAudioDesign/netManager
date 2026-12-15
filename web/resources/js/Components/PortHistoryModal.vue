<script setup>
import { computed, ref, watch } from 'vue';
import { Link } from '@inertiajs/vue3';
import { PanelRight } from 'lucide-vue-next';
import Modal from './ui/Modal.vue';
import Button from './ui/Button.vue';
import TrafficGauges from './TrafficGauges.vue';
import TrafficHistory from './TrafficHistory.vue';
import { useLive } from '../lib/traffic';
import { http } from '../lib/api';

/** Trafic d'un port ouvert depuis un widget : jauges temps réel et historique zoomable. */
// readonly : page publique (sans authentification) : ni panneau ni lien vers les pages internes ;
// clients branchés seulement si le tableau l'autorise (clients)
const props = defineProps({ interfaceId: { type: Number, default: null }, readonly: Boolean, clients: { type: Boolean, default: true } });
const emit = defineEmits(['close', 'device']);
const live = useLive(() => (props.interfaceId ? [props.interfaceId] : []));
const iface = computed(() => (props.interfaceId ? live[props.interfaceId] || null : null));
// ce qui est branché sur le port (voisin LLDP ou clients filaires), avec son IP
const attached = ref(null);
watch(() => props.interfaceId, async (id) => {
    attached.value = null;
    if (id && props.clients) attached.value = (await http.get(`/traffic/interfaces/${id}/attached`).catch(() => ({ data: null }))).data;
}, { immediate: true });
const label = (a) => (a.ip && a.ip !== a.name ? `${a.name} (${a.ip})` : a.name);
const who = computed(() => {
    const list = attached.value?.items || [];
    if (!list.length) return '';
    const more = attached.value.total - 1;
    return label(list[0]) + (more > 0 ? ` +${more}` : '');
});
const title = computed(() => (iface.value
    ? [iface.value.device, `port ${iface.value.number ?? iface.value.name}`, who.value].filter(Boolean).join(' · ')
    : 'Trafic du port'));
</script>

<template>
    <Modal :open="!!interfaceId" :title="title" width="max-w-4xl" @close="emit('close')">
        <template v-if="interfaceId">
            <p v-if="iface" class="-mt-2 mb-3 text-xs text-muted">
                {{ iface.name }}<template v-if="iface.comment"> · {{ iface.comment }}</template>
                <template v-if="attached?.total > 1"> · {{ attached.items.map(label).join(', ') }}<template v-if="attached.total > attached.items.length">…</template></template>
                <template v-if="!iface.oper_up"> · déconnecté</template>
            </p>
            <TrafficGauges :iface="iface" />
            <TrafficHistory :key="interfaceId" class="mt-3" :interface-id="interfaceId" range="24h" />
        </template>
        <template v-if="!readonly" #footer>
            <Button v-if="iface && !readonly" :icon="PanelRight" @click="emit('device', iface.device_id)">Panneau de l'équipement</Button>
            <Link v-if="iface && !readonly" :href="`/traffic?tab=ports&device=${iface.device_id}&port=${interfaceId}`" class="inline-flex h-9 items-center rounded-lg px-3.5 text-sm text-primary hover:underline">Page Trafic</Link>
        </template>
    </Modal>
</template>
