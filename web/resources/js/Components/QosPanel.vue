<script setup>
// Bande passante d'un routeur MikroTik (décision 0013) : politiques de limite / priorité sur un client, un groupe,
// un VLAN ou une interface, rendues en files simples « nm-qos-<id> ». Détails (files, marquages) dans la prévisualisation.
import { computed, onMounted, reactive, ref, watch } from 'vue';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Eye, Gauge, Pencil, Plus, Trash2 } from 'lucide-vue-next';
import Badge from './ui/Badge.vue';
import Button from './ui/Button.vue';
import EmptyState from './ui/EmptyState.vue';
import Modal from './ui/Modal.vue';
import Field from './ui/Field.vue';
import Toggle from './ui/Toggle.vue';
import ChangeList from './ChangeList.vue';
import { useJobFlow } from '../lib/useJobFlow';
import { http } from '../lib/api';
import { bps } from '../lib/format';

const props = defineProps({
    router: { type: Object, required: true },
    qos: { type: Object, default: null },
    interfaces: { type: Array, default: () => [] },
    canOperate: Boolean,
    initial: { type: String, default: null }, // « type:cible » : nouvelle politique préremplie (lien depuis un client, un VLAN…)
});
const emit = defineEmits(['editing']);

const TYPES = { client: 'Client', group: 'Groupe', vlan: 'VLAN', interface: 'Interface' };
const PRIORITY = { high: 'Haute', normal: 'Normale', low: 'Basse' };
const STATUS = {
    applied: ['green', 'Appliquée', 'File en place sur le routeur'],
    disabled: ['gray', 'Désactivée', 'File désactivée sur le routeur'],
    pending: ['gray', 'À appliquer', 'Aucune file correspondante sur le routeur'],
    drift: ['amber', 'À réappliquer', "La file du routeur ne correspond plus (adresse du client changée, file modifiée sur le routeur…)"],
    unknown: ['gray', '—', 'Routeur pas encore relu'],
};
const mbps = (v) => (v ? +(v / 1e6).toFixed(3) : '');
const limit = (v) => (v ? bps(v) : 'Sans limite');

const capacity = computed(() => props.qos?.capacity || {});
const hasCapacity = computed(() => !!props.qos?.parent);
const policies = computed(() => props.qos?.policies || []);
const opts = computed(() => props.qos?.options || { clients: [], groups: [], vlans: [] });
const wan = computed(() => props.router?.facts?.wan_interface);
const ifaceOptions = computed(() => props.interfaces.filter((i) => i.name !== wan.value).map((i) => i.name).sort());
const showOthers = ref(false);
const othersCount = computed(() => (props.qos?.other_simple?.length || 0) + (props.qos?.tree?.length || 0));

// ---- éditeur (politique, capacité, suppression)
const editor = reactive({ open: false, kind: 'policy', item: null }); // kind : policy | remove | capacity
const form = reactive({ id: null, target_type: 'client', target_ref: '', max_down: '', max_up: '', priority: 'normal', enabled: true, comment: '' });
const capForm = reactive({ down: '', up: '' });
const warning = ref(null);
const flow = useJobFlow({
    forceable: true,
    forceWarning: 'Cette limite peut couper ou brider l’accès au routeur, à Internet ou à netManager.',
    successMessage: 'Bande passante modifiée sur le routeur.',
    onApplied: () => (editor.open = false),
});
watch(() => editor.open, (o) => emit('editing', o));

function openPolicy(p = null, preset = null) {
    if (!props.canOperate) return;
    Object.assign(form, p
        ? { id: p.id, target_type: p.target_type, target_ref: p.target_ref, max_down: mbps(p.max_down), max_up: mbps(p.max_up), priority: p.priority, enabled: p.enabled, comment: p.comment || '' }
        : { id: null, target_type: preset?.type || 'client', target_ref: preset?.ref || '', max_down: '', max_up: '', priority: 'normal', enabled: true, comment: '' });
    warning.value = p?.warning || null;
    Object.assign(editor, { open: true, kind: 'policy', item: p });
    flow.reset();
}
function openRemove(p) {
    Object.assign(editor, { open: true, kind: 'remove', item: p });
    flow.reset();
}
function openCapacity() {
    Object.assign(capForm, { down: mbps(capacity.value.down || props.qos?.parent?.max_down), up: mbps(capacity.value.up || props.qos?.parent?.max_up) });
    Object.assign(editor, { open: true, kind: 'capacity', item: null });
    flow.reset();
}
onMounted(() => {
    if (!props.initial || !props.qos) return;
    const [type, ...rest] = props.initial.split(':');
    const ref_ = rest.join(':');
    const url = new URL(window.location.href); // une seule ouverture : pas de nouvelle fenêtre au rechargement
    url.searchParams.delete('new');
    window.history.replaceState(window.history.state, '', url);
    if (!TYPES[type]) return;
    const existing = policies.value.find((p) => p.target_type === type && p.target_ref === ref_);
    openPolicy(existing || null, { type, ref: ref_ });
});

// la priorité n'agit qu'avec une capacité (file parente) et sur des adresses (pas sur une interface)
const priorityAllowed = computed(() => hasCapacity.value && form.target_type !== 'interface');
watch(priorityAllowed, (ok) => { if (!ok) form.priority = 'normal'; });
watch(() => form.target_type, (t, old) => { if (old && editor.open && !form.id) form.target_ref = ''; });

const title = computed(() => {
    if (editor.kind === 'capacity') return 'Capacité de la liaison Internet';
    if (editor.kind === 'remove') return editor.item?.label ? `Supprimer la politique « ${editor.item.label} »` : `Supprimer la file nm-qos-${editor.item?.id}`;
    return form.id ? `Politique « ${editor.item?.label} »` : 'Nouvelle politique de bande passante';
});
function preview() {
    const base = `/router/${props.router.id}/qos`;
    if (editor.kind === 'capacity') {
        flow.preview((dry) => http.post(`${base}/capacity`, { ...capForm, dry_run: dry }));
    } else if (editor.kind === 'remove') {
        flow.preview((dry) => http.post(`${base}/policies/${editor.item.id}/remove`, { dry_run: dry }));
    } else {
        flow.preview(async (dry, forced) => {
            const res = await http.post(`${base}/policies`, { ...form, dry_run: dry, force: forced });
            warning.value = res.data.warning || null;
            return res;
        });
    }
}
watch([form, capForm], () => { if (['preview', 'error'].includes(flow.state.value)) flow.reset(); });
</script>

<template>
    <EmptyState v-if="!qos" :icon="Gauge" title="Bande passante non lue"
        text="Les files du routeur sont lues à chaque collecte (routeur MikroTik). Relisez le routeur." />
    <template v-else>
        <div class="flex flex-wrap items-center gap-3 p-3">
            <button type="button" :class="['flex items-center gap-2 rounded-lg border border-border px-3 py-1.5 text-sm', canOperate && 'hover:border-primary']"
                :title="hasCapacity ? 'Capacité de la liaison Internet : partagée entre les politiques, la priorité s’applique dans cette limite'
                    : 'Sans capacité, les limites s’appliquent mais la priorité n’agit pas'" @click="canOperate && openCapacity()">
                <Gauge class="size-4 text-muted" /> Capacité Internet :
                <b v-if="hasCapacity">↓ {{ bps(qos.parent.max_down) }} · ↑ {{ bps(qos.parent.max_up) }}</b>
                <span v-else class="text-muted">non définie</span>
            </button>
            <span v-if="qos.fasttrack?.rules && !qos.fasttrack.excludes_marked" class="text-xs text-warn"
                title="Le fasttrack contourne les files : il sera restreint aux connexions non marquées à la première application">
                <AlertTriangle class="inline size-3.5" /> fasttrack actif</span>
            <div class="flex-1" />
            <Button v-if="canOperate" :icon="Plus" @click="openPolicy()">Nouvelle politique</Button>
        </div>
        <div class="overflow-x-auto">
            <table v-if="policies.length || qos.orphans?.length" class="nm-table">
                <thead><tr>
                    <th>Cible</th><th>Limite ↓</th><th>Limite ↑</th><th>Priorité</th><th :title="qos.live ? 'Débit de la file, relevé en SNMP toutes les 10 s environ' : 'Débit au dernier relevé du routeur (collecte) : SNMP du routeur non disponible'">Débit en cours</th><th>État</th><th v-if="canOperate" />
                </tr></thead>
                <tbody>
                    <tr v-for="p in policies" :key="p.id" :class="[!p.enabled && 'opacity-55', canOperate && 'cursor-pointer']" @click="openPolicy(p)">
                        <td>
                            <span class="text-xs text-muted">{{ TYPES[p.target_type] }}</span>
                            <span class="ml-1.5 font-medium">{{ p.comment || p.label }}</span>
                            <AlertTriangle v-if="p.warning" class="ml-1 inline size-3.5 text-warn" :title="p.warning" />
                            <div class="nm-mono text-xs text-muted" :title="p.targets.join(', ')">{{ p.targets.slice(0, 3).join(', ') }}{{ p.targets.length > 3 ? ` +${p.targets.length - 3}` : '' }}</div>
                        </td>
                        <td>{{ limit(p.max_down) }}</td>
                        <td>{{ limit(p.max_up) }}</td>
                        <td><Badge :tone="p.priority === 'high' ? 'blue' : 'gray'">{{ PRIORITY[p.priority] }}</Badge></td>
                        <td class="whitespace-nowrap text-xs">
                            <template v-if="p.rate_down !== null"><span class="text-traffic-out">↓ {{ bps(p.rate_down) }}</span> · <span class="text-traffic-in">↑ {{ bps(p.rate_up) }}</span></template>
                            <span v-else class="text-muted">—</span>
                        </td>
                        <td><Badge :tone="STATUS[p.status][0]" :title="STATUS[p.status][2]">{{ STATUS[p.status][1] }}</Badge></td>
                        <td v-if="canOperate" class="whitespace-nowrap text-right">
                            <button type="button" class="rounded p-1 text-muted hover:bg-hover hover:text-primary" title="Modifier" @click.stop="openPolicy(p)"><Pencil class="size-4" /></button>
                            <button type="button" class="rounded p-1 text-muted hover:bg-hover hover:text-bad" title="Supprimer" @click.stop="openRemove(p)"><Trash2 class="size-4" /></button>
                        </td>
                    </tr>
                    <tr v-for="id in qos.orphans" :key="`o${id}`" class="opacity-70">
                        <td colspan="5"><span class="nm-mono">nm-qos-{{ id }}</span> <span class="text-xs text-muted">file créée par netManager, sans politique</span></td>
                        <td><Badge tone="amber">Orpheline</Badge></td>
                        <td v-if="canOperate" class="text-right">
                            <button type="button" class="rounded p-1 text-muted hover:bg-hover hover:text-bad" title="Retirer la file du routeur" @click="openRemove({ id })"><Trash2 class="size-4" /></button>
                        </td>
                    </tr>
                </tbody>
            </table>
            <EmptyState v-else :icon="Gauge" title="Aucune politique"
                text="Limitez ou priorisez un client, un groupe, un VLAN ou une interface." />
        </div>
        <!-- files du routeur hors netManager : lecture seule, repliées -->
        <div v-if="othersCount" class="border-t border-border px-3 py-2">
            <button type="button" class="flex items-center gap-1 text-xs text-muted hover:text-fg" @click="showOthers = !showOthers">
                <component :is="showOthers ? ChevronDown : ChevronRight" class="size-3.5" /> Autres files du routeur ({{ othersCount }}, non gérées par netManager)
            </button>
            <table v-if="showOthers" class="nm-table mt-2 text-xs">
                <thead><tr><th>Nom</th><th>Type</th><th>Cible / marque</th><th>Limite</th><th>Priorité</th><th>Débit</th></tr></thead>
                <tbody>
                    <tr v-for="q in qos.other_simple" :key="`s${q.name}`" :class="q.disabled && 'opacity-55'">
                        <td>{{ q.name }}</td><td class="text-muted">simple</td><td class="nm-mono">{{ q.targets.join(', ') }}</td>
                        <td>↓ {{ limit(q.max_down) }} · ↑ {{ limit(q.max_up) }}</td><td>{{ q.priority }}</td>
                        <td>↓ {{ bps(q.rate_down) }} · ↑ {{ bps(q.rate_up) }}</td>
                    </tr>
                    <tr v-for="q in qos.tree" :key="`t${q.name}`" :class="(q.disabled || q.invalid) && 'opacity-55'">
                        <td>{{ q.name }}</td><td class="text-muted">arbre · {{ q.parent }}</td><td class="nm-mono">{{ q.packet_mark || '—' }}</td>
                        <td>{{ limit(q.max_limit) }}</td><td>{{ q.priority }}</td><td>{{ bps(q.rate) }}</td>
                    </tr>
                </tbody>
            </table>
        </div>
    </template>

    <Modal :open="editor.open" :title="title" width="max-w-xl" @close="editor.open = false">
        <div class="space-y-4">
            <template v-if="editor.kind === 'remove'">
                <p class="text-sm">La file <b class="nm-mono">nm-qos-{{ editor.item?.id }}</b> sera retirée du routeur : la cible ne sera plus limitée ni priorisée.</p>
            </template>
            <template v-else-if="editor.kind === 'capacity'">
                <p class="text-sm text-muted">Débit réel de la liaison Internet (un peu en dessous de l’abonnement). Nécessaire pour que la priorité agisse :
                    le routeur garde alors la main sur la file d’attente. Laisser vide pour retirer.</p>
                <div class="grid gap-3 sm:grid-cols-2">
                    <Field label="Descendant ↓ (Mbit/s)"><input v-model="capForm.down" type="number" min="0" step="any" class="nm-input" /></Field>
                    <Field label="Montant ↑ (Mbit/s)"><input v-model="capForm.up" type="number" min="0" step="any" class="nm-input" /></Field>
                </div>
            </template>
            <template v-else>
                <div class="grid gap-3 sm:grid-cols-[10rem_1fr]">
                    <Field label="Cible">
                        <select v-model="form.target_type" class="nm-input" :disabled="!!form.id">
                            <option v-for="(l, k) in TYPES" :key="k" :value="k">{{ l }}</option>
                        </select>
                    </Field>
                    <Field label="&nbsp;">
                        <select v-model="form.target_ref" class="nm-input" :disabled="!!form.id">
                            <option value="" disabled>Choisir…</option>
                            <template v-if="form.target_type === 'client'">
                                <option v-for="c in opts.clients" :key="c.mac" :value="c.mac">{{ c.name || c.mac }} — {{ c.ip }}{{ c.online ? '' : ' (hors ligne)' }}</option>
                            </template>
                            <template v-else-if="form.target_type === 'group'">
                                <option v-for="g in opts.groups" :key="g.id" :value="String(g.id)">{{ g.name }}</option>
                            </template>
                            <template v-else-if="form.target_type === 'vlan'">
                                <option v-for="v in opts.vlans" :key="v.id" :value="String(v.id)">{{ v.label }}</option>
                            </template>
                            <template v-else>
                                <option v-for="n in ifaceOptions" :key="n" :value="n">{{ n }}</option>
                            </template>
                        </select>
                    </Field>
                </div>
                <div class="grid gap-3 sm:grid-cols-2">
                    <Field label="Limite descendante ↓ (Mbit/s)" hint="Vide : sans limite">
                        <input v-model="form.max_down" type="number" min="0" step="any" class="nm-input" placeholder="Sans limite" />
                    </Field>
                    <Field label="Limite montante ↑ (Mbit/s)" hint="Vide : sans limite">
                        <input v-model="form.max_up" type="number" min="0" step="any" class="nm-input" placeholder="Sans limite" />
                    </Field>
                </div>
                <Field label="Priorité" :hint="priorityAllowed ? 'Haute : servie en premier quand la liaison est saturée'
                    : form.target_type === 'interface' ? 'Non disponible sur une interface' : 'Définir d’abord la capacité Internet'">
                    <div class="flex gap-2">
                        <button v-for="(l, k) in PRIORITY" :key="k" type="button" :disabled="!priorityAllowed && k !== 'normal'"
                            :class="['rounded-lg border px-3 py-1.5 text-sm disabled:opacity-40', form.priority === k ? 'border-primary bg-primary-soft text-primary' : 'border-border hover:border-primary']"
                            @click="form.priority = k">{{ l }}</button>
                    </div>
                </Field>
                <Field label="Nom affiché" hint="Facultatif"><input v-model="form.comment" class="nm-input" maxlength="120" /></Field>
                <Toggle v-model="form.enabled" label="Politique active" />
                <p v-if="warning" class="flex gap-2 text-xs text-warn"><AlertTriangle class="size-4 shrink-0" />{{ warning }}</p>
            </template>
            <div v-if="flow.state.value === 'error'" class="flex gap-2 rounded-lg bg-bad/10 p-3 text-sm text-bad"><AlertTriangle class="size-4 shrink-0" />{{ flow.error.value }}</div>
            <ChangeList v-if="flow.state.value === 'preview' && flow.changes.value.length" :changes="flow.changes.value" />
            <p v-if="flow.state.value === 'preview' && !flow.changes.value.length" class="flex items-center gap-2 text-sm text-ok"><CheckCircle2 class="size-4" /> Rien à modifier sur le routeur.</p>
        </div>
        <template #footer>
            <Button @click="editor.open = false">Fermer</Button>
            <Button v-if="flow.state.value !== 'preview'" variant="primary" :icon="editor.kind === 'remove' ? Trash2 : Eye"
                :disabled="editor.kind === 'policy' && !form.target_ref"
                :loading="['previewing', 'applying'].includes(flow.state.value)" @click="preview">{{ flow.label.value }}</Button>
            <Button v-else variant="primary" :disabled="!flow.changes.value.length" :loading="flow.state.value === 'applying'" @click="flow.apply()">Appliquer</Button>
        </template>
    </Modal>
</template>
