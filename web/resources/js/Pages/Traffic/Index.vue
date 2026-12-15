<script setup>
import { computed, ref, watch } from 'vue';
import { Head, Link, router, useForm, usePage } from '@inertiajs/vue3';
import { Activity, Clock, Pencil, Plus, Trash2, X } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Button from '../../Components/ui/Button.vue';
import Badge from '../../Components/ui/Badge.vue';
import Modal from '../../Components/ui/Modal.vue';
import Field from '../../Components/ui/Field.vue';
import Tabs from '../../Components/ui/Tabs.vue';
import Toggle from '../../Components/ui/Toggle.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import TrafficGauges from '../../Components/TrafficGauges.vue';
import TrafficHistory from '../../Components/TrafficHistory.vue';
import InterfacePicker from '../../Components/InterfacePicker.vue';
import { bps, speed } from '../../lib/format';
import { deviceInterfaces, directionLabels, KIND_LABELS, reloadCatalog, useLive } from '../../lib/traffic';
import { useSort } from '../../lib/useSort';

const props = defineProps({ links: Array, devices: Array, suggestions: Array, kinds: Object, rawHours: Number });
const page = usePage();
const canEdit = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const query = new URLSearchParams(window.location.search);

const tab = ref(query.get('tab') === 'ports' ? 'ports' : 'links');
const tabs = computed(() => [{ key: 'links', label: 'Liaisons', count: props.links.length }, { key: 'ports', label: 'Ports' }]);
const realtime = computed(() => Object.fromEntries(props.devices.map((d) => [d.id, d.realtime])));
const KIND_TONES = { trunk: 'blue', internet: 'green', vpn: 'amber', other: 'gray' };

// ── liaisons ──────────────────────────────────────────────────────────────────
const live = useLive(() => [...props.links.map((l) => l.interface_id), portsDevice.value ? ports.value.map((p) => p.id) : []].flat());
const selectedId = ref(Number(query.get('link')) || null);
const selected = computed(() => props.links.find((l) => l.id === selectedId.value) || null);
const ifaceOf = (l) => live[l.interface_id] || l.interface;

function select(l) {
    selectedId.value = selectedId.value === l.id ? null : l.id;
}

const editing = ref(null); // null | 'new' | lien
const form = useForm({ name: '', kind: 'trunk', interface_id: null, invert: false, capacity_in_mbps: null, capacity_out_mbps: null });
const formDevice = ref(null);

function openForm(link = null, suggestion = null) {
    form.clearErrors();
    const src = link || suggestion || {};
    form.defaults({
        name: src.name || '', kind: src.kind || 'trunk', interface_id: src.interface_id || null, invert: !!link?.invert,
        capacity_in_mbps: link?.capacity_in_mbps ?? null, capacity_out_mbps: link?.capacity_out_mbps ?? null,
    });
    form.reset();
    formDevice.value = link?.interface?.device_id ?? (suggestion ? props.devices.find((d) => d.name === suggestion.device)?.id : null) ?? null;
    editing.value = link || 'new';
}

function onPicked(iface) {
    if (iface && !form.name) form.name = iface.comment || `${iface.device} · ${iface.physical ? `port ${iface.number}` : iface.name}`;
}

function submit() {
    const opts = { preserveScroll: true, onSuccess: () => { editing.value = null; reloadCatalog(); } };
    editing.value === 'new' ? form.post('/traffic/links', opts) : form.put(`/traffic/links/${editing.value.id}`, opts);
}

function remove(link) {
    router.delete(`/traffic/links/${link.id}`, {
        preserveScroll: true,
        onBefore: () => window.confirm(`Ne plus suivre la liaison « ${link.name} » ? L'historique de l'interface est conservé.`),
        onSuccess: () => { if (selectedId.value === link.id) selectedId.value = null; reloadCatalog(); },
    });
}

// ── ports ─────────────────────────────────────────────────────────────────────
const portsDevice = ref(Number(query.get('device')) || null);
const ports = ref([]);
const connectedOnly = ref(true);
const portId = ref(Number(query.get('port')) || null);
watch(portsDevice, async (id) => {
    ports.value = id ? await deviceInterfaces(id) : [];
    if (!ports.value.some((p) => p.id === portId.value)) portId.value = null;
}, { immediate: true });
const portRows = computed(() => ports.value
    .map((p) => ({ ...p, ...(live[p.id] ? { rx_bps: live[p.id].rx_bps, tx_bps: live[p.id].tx_bps, oper_up: live[p.id].oper_up } : {}) }))
    .filter((p) => !connectedOnly.value || p.oper_up));
const portSort = useSort(() => portRows.value, 'traffic-ports');
const port = computed(() => portRows.value.find((p) => p.id === portId.value) || ports.value.find((p) => p.id === portId.value) || null);
const portTitle = (p) => (p.physical ? `Port ${p.number}` : p.name);

// lien profond (rechargement de la page, lien depuis le panneau d'un port)
watch([tab, selectedId, portsDevice, portId], () => {
    const q = new URLSearchParams();
    if (tab.value === 'ports') {
        q.set('tab', 'ports');
        if (portsDevice.value) q.set('device', portsDevice.value);
        if (portId.value) q.set('port', portId.value);
    } else if (selectedId.value) q.set('link', selectedId.value);
    window.history.replaceState(window.history.state, '', `/traffic${q.toString() ? `?${q}` : ''}`);
});
</script>

<template>
    <Head title="Trafic" />
    <div class="space-y-4">
        <Card flush>
            <div class="flex items-center gap-2 px-4 pt-2">
                <Tabs v-model="tab" :tabs="tabs" class="flex-1" />
                <Button v-if="canEdit && tab === 'links'" size="sm" variant="primary" :icon="Plus" @click="openForm()">Ajouter une liaison</Button>
            </div>

            <!-- Liaisons -->
            <div v-if="tab === 'links'" class="space-y-4 p-4">
                <div v-if="selected" class="rounded-xl border border-primary/40 p-4">
                    <div class="mb-3 flex items-start gap-3">
                        <div class="min-w-0 flex-1">
                            <div class="flex items-center gap-2">
                                <h2 class="truncate text-base font-semibold">{{ selected.name }}</h2>
                                <Badge :tone="KIND_TONES[selected.kind]">{{ KIND_LABELS[selected.kind] }}</Badge>
                            </div>
                            <p v-if="selected.interface" class="text-xs text-muted">
                                <Link :href="`/devices/${selected.interface.device_id}`" class="hover:underline">{{ selected.interface.device }}</Link>
                                · {{ selected.interface.name }}<template v-if="selected.invert"> · sens inversés</template>
                            </p>
                        </div>
                        <Button size="sm" variant="ghost" :icon="X" title="Fermer" @click="selectedId = null" />
                    </div>
                    <div class="grid gap-4 lg:grid-cols-[auto_1fr]">
                        <TrafficGauges :iface="ifaceOf(selected)" :invert="selected.invert" :labels="directionLabels(selected.kind)"
                            :capacity-in="selected.capacity_in_mbps" :capacity-out="selected.capacity_out_mbps" class="self-center" />
                        <TrafficHistory :interface-id="selected.interface_id" :invert="selected.invert" :labels="directionLabels(selected.kind)" height="h-72" />
                    </div>
                </div>

                <div v-if="links.length" class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                    <div v-for="l in links" :key="l.id"
                        :class="['cursor-pointer rounded-xl border bg-surface p-3 transition hover:border-primary/40', selectedId === l.id ? 'border-primary' : 'border-line']"
                        @click="select(l)">
                        <div class="flex items-start gap-2">
                            <div class="min-w-0 flex-1">
                                <div class="flex items-center gap-1.5">
                                    <span class="truncate text-sm font-medium">{{ l.name }}</span>
                                    <Badge :tone="KIND_TONES[l.kind]">{{ KIND_LABELS[l.kind] }}</Badge>
                                    <Clock v-if="l.interface && !realtime[l.interface.device_id]" class="size-3.5 shrink-0 text-muted"
                                        title="Équipement sans sondage SNMP : débit mesuré à chaque collecte (moins souvent)" />
                                </div>
                                <div class="truncate text-xs text-muted">
                                    {{ l.interface ? `${l.interface.device} · ${l.interface.name}` : 'Interface supprimée' }}
                                    <template v-if="l.interface && !ifaceOf(l).oper_up"> · <span class="text-warn">déconnectée</span></template>
                                </div>
                            </div>
                            <div v-if="canEdit" class="flex" @click.stop>
                                <Button size="sm" variant="ghost" :icon="Pencil" title="Modifier" @click="openForm(l)" />
                                <Button size="sm" variant="ghost" :icon="Trash2" title="Ne plus suivre" @click="remove(l)" />
                            </div>
                        </div>
                        <TrafficGauges class="mt-2" size="sm" :iface="ifaceOf(l)" :invert="l.invert" :labels="directionLabels(l.kind)"
                            :capacity-in="l.capacity_in_mbps" :capacity-out="l.capacity_out_mbps" />
                    </div>
                </div>
                <EmptyState v-else :icon="Activity" title="Aucune liaison suivie"
                    :text="canEdit ? 'Ajoutez l\'accès Internet, les tunnels VPN ou les liens entre switches pour suivre leur débit.' : 'Aucune liaison n\'a encore été définie.'">
                    <Button v-if="canEdit" variant="primary" :icon="Plus" @click="openForm()">Ajouter une liaison</Button>
                </EmptyState>
            </div>

            <!-- Ports -->
            <div v-else class="space-y-4 p-4">
                <div class="flex flex-wrap items-center gap-3">
                    <select v-model="portsDevice" class="nm-input w-auto">
                        <option :value="null" disabled>Choisir un équipement…</option>
                        <option v-for="d in devices" :key="d.id" :value="d.id">{{ d.name }}</option>
                    </select>
                    <label class="flex items-center gap-2 text-sm"><Toggle v-model="connectedOnly" /> Connectées seulement</label>
                    <span v-if="portsDevice && !realtime[portsDevice]" class="flex items-center gap-1 text-xs text-muted">
                        <Clock class="size-3.5" /> Sans sondage SNMP : débits mesurés à chaque collecte
                    </span>
                </div>

                <div v-if="port" class="rounded-xl border border-primary/40 p-4">
                    <div class="mb-3 flex items-start gap-3">
                        <div class="min-w-0 flex-1">
                            <h2 class="text-base font-semibold">{{ portTitle(port) }} <span class="text-sm font-normal text-muted">· {{ port.device }}</span></h2>
                            <p class="text-xs text-muted">
                                {{ port.name }}<template v-if="port.comment"> · {{ port.comment }}</template>
                                <template v-if="port.neighbor_name"> · raccordé à {{ port.neighbor_name }}</template>
                                · {{ port.oper_up ? speed(port.speed_mbps) : 'déconnecté' }}
                            </p>
                        </div>
                        <Button size="sm" variant="ghost" :icon="X" title="Fermer" @click="portId = null" />
                    </div>
                    <div class="grid gap-4 lg:grid-cols-[auto_1fr]">
                        <TrafficGauges :iface="live[port.id] || port" class="self-center" />
                        <TrafficHistory :interface-id="port.id" height="h-72" />
                    </div>
                </div>

                <table v-if="portsDevice && portSort.rows.value.length" class="nm-table rounded-lg border border-line">
                    <thead><tr>
                        <SortTh :sort="portSort" k="number">Interface</SortTh><SortTh :sort="portSort" k="comment">Description</SortTh>
                        <SortTh :sort="portSort" k="speed_mbps">Vitesse</SortTh>
                        <SortTh :sort="portSort" k="rx_bps" align="right">Entrant</SortTh><SortTh :sort="portSort" k="tx_bps" align="right">Sortant</SortTh>
                    </tr></thead>
                    <tbody>
                        <tr v-for="p in portSort.rows.value" :key="p.id" :class="['clickable', portId === p.id && 'bg-primary-soft']" @click="portId = p.id">
                            <td class="nm-mono" :title="p.name">{{ p.physical ? p.number : p.name }}</td>
                            <td class="max-w-64 truncate text-muted">{{ p.comment || p.neighbor_name || '' }}</td>
                            <td>{{ p.oper_up ? speed(p.speed_mbps) : '—' }}</td>
                            <td class="text-right tabular-nums">{{ bps(p.rx_bps) }}</td>
                            <td class="text-right tabular-nums">{{ bps(p.tx_bps) }}</td>
                        </tr>
                    </tbody>
                </table>
                <EmptyState v-else-if="portsDevice" title="Aucune interface" :text="connectedOnly ? 'Aucune interface connectée sur cet équipement.' : ''" />
            </div>
        </Card>
        <p class="text-xs text-muted">
            Historique : points de chaque sondage pendant {{ rawHours }} h, puis moyennes et pics par tranches de 5 min (8 jours),
            d'une heure (90 jours) et d'un jour (2 ans).
        </p>
    </div>

    <Modal :open="!!editing" :title="editing === 'new' ? 'Ajouter une liaison' : 'Modifier la liaison'" width="max-w-2xl" @close="editing = null">
        <form id="link-form" class="space-y-4" @submit.prevent="submit">
            <div v-if="editing === 'new' && suggestions.length" class="space-y-1.5">
                <div class="nm-label">Suggestions</div>
                <div class="flex max-h-32 flex-wrap gap-1.5 overflow-y-auto">
                    <button v-for="s in suggestions" :key="`${s.kind}-${s.interface_id}`" type="button"
                        class="rounded-full border border-line px-2.5 py-1 text-xs hover:border-primary hover:text-primary"
                        :title="`${s.device} · ${s.interface}`" @click="openForm(null, s)">
                        <span class="text-muted">{{ KIND_LABELS[s.kind] }} ·</span> {{ s.name }}
                    </button>
                </div>
            </div>
            <InterfacePicker :key="`${editing?.id ?? 'new'}-${formDevice}`" v-model="form.interface_id" :devices="devices" :initial-device="formDevice" @picked="onPicked" />
            <p v-if="form.errors.interface_id" class="text-xs text-bad">{{ form.errors.interface_id }}</p>
            <div class="grid gap-3 sm:grid-cols-2">
                <Field label="Nom" :error="form.errors.name"><input v-model="form.name" class="nm-input" maxlength="64" required /></Field>
                <Field label="Type" :error="form.errors.kind">
                    <select v-model="form.kind" class="nm-input">
                        <option v-for="(label, k) in kinds" :key="k" :value="k">{{ label }}</option>
                    </select>
                </Field>
                <Field :label="`Capacité ${directionLabels(form.kind)[0].toLowerCase()} (Mbit/s)`" :error="form.errors.capacity_in_mbps"
                    hint="Maximum de la jauge ; vide = vitesse du port">
                    <input v-model.number="form.capacity_in_mbps" type="number" min="1" class="nm-input" />
                </Field>
                <Field :label="`Capacité ${directionLabels(form.kind)[1].toLowerCase()} (Mbit/s)`" :error="form.errors.capacity_out_mbps"
                    hint="Ex. débit montant d'un abonnement Internet">
                    <input v-model.number="form.capacity_out_mbps" type="number" min="1" class="nm-input" />
                </Field>
            </div>
            <label class="flex items-start gap-2 text-sm">
                <Toggle v-model="form.invert" class="mt-0.5" />
                <span>Inverser les sens <span class="block text-xs text-muted">
                    Par défaut, « {{ directionLabels(form.kind)[0].toLowerCase() }} » est ce que l'interface reçoit. À inverser si elle est mesurée
                    à l'autre extrémité de la liaison (ex. port du switch qui alimente le routeur).</span></span>
            </label>
        </form>
        <template #footer>
            <Button variant="ghost" @click="editing = null">Annuler</Button>
            <Button type="submit" form="link-form" variant="primary" :loading="form.processing" :disabled="!form.interface_id">Enregistrer</Button>
        </template>
    </Modal>
</template>
