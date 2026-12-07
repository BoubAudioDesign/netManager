<script setup>
import { computed, ref } from 'vue';
import { Head, router, useForm, usePage } from '@inertiajs/vue3';
import { AlertTriangle, CheckCircle2, Eye, Layers, Plus, Send, Trash2 } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Button from '../../Components/ui/Button.vue';
import Modal from '../../Components/ui/Modal.vue';
import Field from '../../Components/ui/Field.vue';
import Toggle from '../../Components/ui/Toggle.vue';
import Badge from '../../Components/ui/Badge.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import { useSort } from '../../lib/useSort';
import ChangeList from '../../Components/ChangeList.vue';
import { http } from '../../lib/api';
import { useJobFlow } from '../../lib/useJobFlow';

const props = defineProps({ vlans: Array, devices: Array });
const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const vlanSort = useSort(() => props.vlans, 'vlans');
const COLORS = ['#3b82f6', '#22c55e', '#f59e0b', '#ef4444', '#a855f7', '#14b8a6', '#ec4899', '#64748b'];

const editing = ref(null);
const showForm = ref(false);
const form = useForm({ vid: null, name: '', description: '', color: COLORS[0], propagate: true });

function openForm(v = null) {
    editing.value = v;
    form.clearErrors();
    Object.assign(form, v ? { vid: v.vid, name: v.name, description: v.description || '', color: v.color || COLORS[0], propagate: v.propagate }
        : { vid: null, name: '', description: '', color: COLORS[props.vlans.length % COLORS.length], propagate: true });
    showForm.value = true;
}
function submit() {
    const opts = { preserveScroll: true, onSuccess: () => (showForm.value = false) };
    editing.value ? form.put(`/vlans/${editing.value.id}`, opts) : form.post('/vlans', opts);
}
function destroy(v) {
    if (confirm(`Supprimer le VLAN ${v.vid} de netManager ?`)) router.delete(`/vlans/${v.id}`, { preserveScroll: true });
}

// Propagation sur les trunks
const showPropagate = ref(false);
const target = ref(null);
const selectedVids = ref([]);
const flow = useJobFlow({ successMessage: 'VLAN propagés sur les trunks.' });
function openPropagate(v = null) {
    target.value = props.devices[0]?.id ?? null;
    selectedVids.value = v ? [v.vid] : props.vlans.filter((x) => x.propagate).map((x) => x.vid);
    flow.reset();
    showPropagate.value = true;
}
function preview() {
    flow.preview(() => http.post('/vlans/propagate', { device_id: target.value, vids: selectedVids.value, dry_run: true }));
}
</script>

<template>
    <Head title="VLAN" />
    <Card title="VLAN" subtitle="Définition centralisée, propagée sur les ports trunk des équipements" flush>
        <template v-if="canOperate" #actions>
            <Button :icon="Send" :disabled="!devices.length" @click="openPropagate()">Propager</Button>
            <Button variant="primary" :icon="Plus" @click="openForm()">Nouveau VLAN</Button>
        </template>
        <div class="overflow-x-auto">
            <table v-if="vlans.length" class="nm-table">
                <thead><tr><SortTh :sort="vlanSort" k="vid">VID</SortTh><SortTh :sort="vlanSort" k="name">Nom</SortTh>
                    <SortTh :sort="vlanSort" k="description">Description</SortTh><SortTh :sort="vlanSort" k="access_ports">Ports d'accès</SortTh>
                    <SortTh :sort="vlanSort" k="trunk_ports">Trunks</SortTh><SortTh :sort="vlanSort" k="devices">Équipements</SortTh>
                    <SortTh :sort="vlanSort" k="propagate">Propagation</SortTh><th /></tr></thead>
                <tbody>
                    <tr v-for="v in vlanSort.rows.value" :key="v.id" :class="canOperate && 'clickable'" @click="canOperate && openForm(v)">
                        <td><span class="inline-flex items-center gap-2 font-semibold tabular-nums"><i class="size-2.5 rounded-full" :style="{ background: v.color || '#64748b' }" />{{ v.vid }}</span></td>
                        <td class="font-medium">{{ v.name }}</td>
                        <td class="text-muted">{{ v.description || '—' }}</td>
                        <td class="tabular-nums">{{ v.access_ports }}</td>
                        <td class="tabular-nums">{{ v.trunk_ports }}</td>
                        <td class="tabular-nums">{{ v.devices }}</td>
                        <td><Badge :tone="v.propagate ? 'blue' : 'gray'">{{ v.propagate ? 'Auto' : 'Manuelle' }}</Badge></td>
                        <td class="text-right" @click.stop>
                            <div v-if="canOperate" class="flex justify-end gap-1">
                                <Button size="sm" variant="ghost" :icon="Send" title="Propager" @click="openPropagate(v)" />
                                <Button size="sm" variant="ghost" :icon="Trash2" title="Supprimer" @click="destroy(v)" />
                            </div>
                        </td>
                    </tr>
                </tbody>
            </table>
            <EmptyState v-else :icon="Layers" title="Aucun VLAN" text="Les VLAN existants sont importés lors de la synchronisation des équipements." />
        </div>
    </Card>

    <Modal :open="showForm" :title="editing ? `VLAN ${editing.vid}` : 'Nouveau VLAN'" @close="showForm = false">
        <form id="vlan-form" class="grid gap-4 sm:grid-cols-2" @submit.prevent="submit">
            <Field label="VID (1-4094)" :error="form.errors.vid"><input v-model.number="form.vid" type="number" min="1" max="4094" class="nm-input" required /></Field>
            <Field label="Nom" :error="form.errors.name"><input v-model="form.name" class="nm-input" required /></Field>
            <Field label="Description" class="sm:col-span-2"><input v-model="form.description" class="nm-input" /></Field>
            <div class="sm:col-span-2">
                <span class="nm-label">Couleur</span>
                <div class="flex gap-2">
                    <button v-for="c in COLORS" :key="c" type="button" :class="['size-7 rounded-full ring-offset-2 ring-offset-surface', form.color === c && 'ring-2 ring-primary']" :style="{ background: c }" @click="form.color = c" />
                </div>
            </div>
            <div class="sm:col-span-2"><Toggle v-model="form.propagate" label="Propagation automatique" description="Inclus par défaut lors de la propagation sur les trunks" /></div>
        </form>
        <template #footer>
            <Button @click="showForm = false">Annuler</Button>
            <Button type="submit" form="vlan-form" variant="primary" :loading="form.processing">Enregistrer</Button>
        </template>
    </Modal>

    <Modal :open="showPropagate" title="Propager des VLAN sur les trunks" width="max-w-2xl" @close="showPropagate = false">
        <div class="space-y-4">
            <Field label="Équipement">
                <select v-model="target" class="nm-input" @change="flow.reset()">
                    <option v-for="d in devices" :key="d.id" :value="d.id">{{ d.name }} ({{ d.model || d.role }})</option>
                </select>
            </Field>
            <div>
                <span class="nm-label">VLAN à propager</span>
                <div class="flex flex-wrap gap-1.5">
                    <label v-for="v in vlans" :key="v.vid" :class="['flex cursor-pointer items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs', selectedVids.includes(v.vid) ? 'border-primary bg-primary-soft text-primary' : 'border-line text-muted']">
                        <input v-model="selectedVids" type="checkbox" :value="v.vid" class="hidden" @change="flow.reset()" />{{ v.vid }} · {{ v.name }}
                    </label>
                </div>
            </div>
            <p class="text-xs text-muted">Les VLAN sont créés s'ils n'existent pas et ajoutés en taggé sur tous les ports trunk actuels de l'équipement.</p>
            <div v-if="flow.state.value === 'error'" class="flex gap-2 rounded-lg bg-bad/10 p-3 text-sm text-bad"><AlertTriangle class="size-4 shrink-0" />{{ flow.error.value }}</div>
            <ChangeList v-if="flow.state.value === 'preview' && flow.changes.value.length" :changes="flow.changes.value" />
            <p v-if="flow.state.value === 'preview' && !flow.changes.value.length" class="flex items-center gap-2 text-sm text-ok"><CheckCircle2 class="size-4" /> Déjà à jour sur cet équipement.</p>
        </div>
        <template #footer>
            <Button @click="showPropagate = false">Fermer</Button>
            <Button v-if="flow.state.value !== 'preview'" variant="primary" :icon="Eye" :disabled="!target || !selectedVids.length" :loading="flow.state.value === 'previewing'" @click="preview">Prévisualiser</Button>
            <Button v-else variant="primary" :disabled="!flow.changes.value.length" :loading="flow.state.value === 'applying'" @click="flow.apply()">Appliquer</Button>
        </template>
    </Modal>
</template>
