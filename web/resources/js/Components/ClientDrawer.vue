<script setup>
import { ref, watch } from 'vue';
import { Laptop } from 'lucide-vue-next';
import Drawer from './ui/Drawer.vue';
import ClientDetail from './ClientDetail.vue';

/** Panneau latéral de la fiche détail d'un client ; clientKey : identifiant ou adresse MAC (null : fermé). */
const props = defineProps({ clientKey: { type: [Number, String], default: null } });
const emit = defineEmits(['close']);
const info = ref(null);
watch(() => props.clientKey, () => (info.value = null));

const title = (d) => d?.client?.alias || d?.client?.known?.name || d?.client?.hostname || d?.endpoint?.name || 'Device inconnu';
</script>

<template>
    <Drawer :open="clientKey !== null && clientKey !== undefined" width="max-w-xl" @close="emit('close')">
        <template #header>
            <div class="flex items-center gap-3">
                <span class="grid size-9 shrink-0 place-items-center rounded-lg bg-hover"
                    :style="info?.client?.known?.color ? { color: info.client.known.color } : null"><Laptop class="size-5" /></span>
                <div class="min-w-0">
                    <h2 class="truncate text-base font-semibold">{{ info ? title(info) : 'Client' }}</h2>
                    <p class="truncate text-xs text-muted">{{ info ? [info.client?.ip, info.mac].filter(Boolean).join(' · ') : '' }}</p>
                </div>
            </div>
        </template>
        <div class="p-5">
            <ClientDetail v-if="clientKey !== null && clientKey !== undefined" :client-key="clientKey" @loaded="(d) => (info = d)" />
        </div>
        <template v-if="$slots.footer" #footer><slot name="footer" :info="info" /></template>
    </Drawer>
</template>
