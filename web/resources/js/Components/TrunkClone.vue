<script setup>
import { computed, onMounted, ref } from 'vue';
import { Copy } from 'lucide-vue-next';
import { http } from '../lib/api';

/**
 * Cloner la configuration d'un trunk (VLAN natif et VLAN taggés) depuis un autre port, de n'importe quel
 * équipement géré. Émet « pick » avec { pvid, tagged_vlans, source, missing } : le formulaire est rempli,
 * puis prévisualisé et appliqué comme une saisie normale.
 */
const props = defineProps({
    device: { type: Object, required: true }, // équipement cible
    exclude: { type: Array, default: () => [] }, // ports cibles (ids), absents de la liste
    vlans: { type: Array, default: () => [] }, // VLAN proposés sur l'équipement cible
});
const emit = defineEmits(['pick']);

const trunks = ref(null);
const choice = ref('');
onMounted(async () => {
    try {
        trunks.value = (await http.get('/interfaces/trunks')).data;
    } catch {
        trunks.value = [];
    }
});

const groups = computed(() => {
    const out = [];
    for (const t of (trunks.value || []).filter((x) => !props.exclude.includes(x.id))) {
        let g = out.find((x) => x.device === t.device);
        if (!g) out.push((g = { device: t.device, own: t.device_id === props.device.id, items: [] }));
        g.items.push(t);
    }
    // l'équipement du port d'abord
    return out.sort((a, b) => Number(b.own) - Number(a.own));
});

/**
 * Adapte la liste des VLAN à l'équipement cible. Comware (« permit ») : le PVID autorisé figure dans la liste
 * et passe non taggé. Ailleurs, le natif est non taggé et ne figure pas parmi les VLAN taggés.
 */
function adapt(t) {
    const targetPermit = !!props.device.facts?.trunk_permit_list;
    let tagged = [...(t.tagged_vlans || [])];
    if (targetPermit && !t.permit && t.pvid && !tagged.includes(t.pvid)) tagged.push(t.pvid);
    if (!targetPermit && t.permit && t.pvid) tagged = tagged.filter((v) => v !== t.pvid);
    return tagged.sort((a, b) => a - b);
}

function pick() {
    const t = (trunks.value || []).find((x) => x.id === Number(choice.value));
    choice.value = '';
    if (!t) return;
    const tagged = adapt(t);
    const known = new Set(props.vlans.map((v) => v.vid));
    emit('pick', {
        pvid: t.pvid || 1,
        tagged_vlans: tagged,
        source: `${t.device} port ${t.number}`,
        missing: props.vlans.length ? [t.pvid, ...tagged].filter((v, i, a) => v && !known.has(v) && a.indexOf(v) === i) : [],
    });
}
</script>

<template>
    <label class="flex items-center gap-2 text-sm">
        <Copy class="size-4 shrink-0 text-muted" />
        <select v-model="choice" class="nm-input" :disabled="!trunks?.length" @change="pick">
            <option value="">{{ trunks === null ? 'Chargement des trunks…' : trunks.length ? 'Cloner la configuration d\'un trunk…' : 'Aucun trunk à cloner' }}</option>
            <optgroup v-for="g in groups" :key="g.device" :label="g.device">
                <option v-for="t in g.items" :key="t.id" :value="t.id" :title="t.name">
                    Port {{ t.number }}{{ t.neighbor ? ` → ${t.neighbor}` : '' }} · natif {{ t.pvid ?? '—' }} · {{ t.tagged_vlans.join(', ') || 'aucun VLAN taggé' }}
                </option>
            </optgroup>
        </select>
    </label>
</template>
