<script setup>
// Onglet « NAT » de la page Pare-feu : règles de NAT netManager (redirections de port, NAT source), appliquées avec
// le pare-feu, et règles de NAT en place sur le routeur (lecture seule, règles manuelles « reprenables »).
import { computed, ref, watch } from 'vue';
import { router, useForm } from '@inertiajs/vue3';
import { AlertTriangle, ArrowRight, ChevronDown, ChevronRight, GripVertical, Import, Lock, Pencil, Plus, Trash2, Unlock, Waypoints } from 'lucide-vue-next';
import Button from './ui/Button.vue';
import Badge from './ui/Badge.vue';
import Modal from './ui/Modal.vue';
import Field from './ui/Field.vue';
import Toggle from './ui/Toggle.vue';
import EmptyState from './ui/EmptyState.vue';
import { ago } from '../lib/format';
import { toastError } from '../lib/toasts';

const props = defineProps({
    device: Object, rules: { type: Array, default: () => [] }, interfaces: { type: Array, default: () => [] },
    snapshot: Object, canOperate: Boolean, isAdmin: Boolean, routerLists: { type: Array, default: () => [] },
});
const emit = defineEmits(['read', 'editing', 'show-list']);

const TYPES = {
    'dst-nat': { tone: 'blue', label: 'Redirection de port', hint: 'Rend un serveur interne joignable depuis l\'extérieur (ex. port 443 du WAN → 192.168.130.129).' },
    redirect: { tone: 'amber', label: 'Redirection vers le routeur', hint: 'Renvoie le trafic vers un service du routeur lui-même (ex. DNS forcé).' },
    masquerade: { tone: 'green', label: 'Masquerade', hint: 'Sortie Internet d\'un réseau local derrière l\'adresse du routeur.' },
    'src-nat': { tone: 'gray', label: 'NAT source fixe', hint: 'Fait sortir une machine ou un réseau avec une adresse précise (ex. boucle locale, IP publique dédiée).' },
};
const ORIGINS = {
    netmanager: ['blue', 'netManager'], defconf: ['gray', 'par défaut'], hotspot: ['amber', 'hotspot'],
    dynamic: ['gray', 'dynamique'], manual: ['gray', 'manuelle'],
};
const isDst = (action) => ['dst-nat', 'redirect'].includes(action);

// Redirection masquée (en tout ou partie) par une redirection plus large placée avant : RouterOS applique la première
// qui correspond. Ex. « tout le trafic vers l'IP publique → serveur interne » avant « port 5000 → NAS ».
const same = (a, b) => (a || '') === (b || '');
function covers(a, b) {
    const proto = a.protocol === 'any' || a.protocol === b.protocol || (a.protocol === 'tcp-udp' && ['tcp', 'udp'].includes(b.protocol));
    return proto
        && (!a.dst_port || same(a.dst_port, b.dst_port))
        && (!a.src_address || same(a.src_address, b.src_address))
        && (!a.src_address_list || same(a.src_address_list, b.src_address_list))
        && (!a.in_interface || same(a.in_interface, b.in_interface))
        && (!a.in_interface_list || same(a.in_interface_list, b.in_interface_list))
        && (!a.dst_address || !b.dst_address || same(a.dst_address, b.dst_address));
}
function shadowedBy(i) {
    const b = ordered.value[i];
    if (!b.enabled || !isDst(b.action)) return null;
    for (let k = 0; k < i; k++) {
        const a = ordered.value[k];
        if (a.enabled && isDst(a.action) && covers(a, b)) return { index: k + 1, rule: a };
    }
    return null;
}
function shadowText(i) {
    const s = shadowedBy(i);
    if (!s) return '';
    const a = s.rule;
    const what = a.dst_address && !ordered.value[i].dst_address ? `tout le trafic vers ${a.dst_address}` : 'le même trafic';
    return `Masquée par la règle n° ${s.index}${a.comment ? ` « ${a.comment} »` : ''}, placée avant : elle capte ${what}${a.dst_port ? '' : ', tous ports confondus'}. `
        + 'Glissez cette règle-ci au-dessus, puis appliquez.';
}
const PROTOS = { any: 'tout', tcp: 'TCP', udp: 'UDP', 'tcp-udp': 'TCP+UDP' };

const interfaceLists = computed(() => props.snapshot?.data?.interface_lists || []);
// listes proposées : gérées par netManager et lues sur le routeur (hors groupes netManager « nm-… »)
const addressLists = computed(() => [...new Set([...props.routerLists.map((l) => l.name),
    ...(props.snapshot?.data?.address_lists || []).filter((n) => !n.startsWith('nm-'))])].sort());
// entrées d'une liste : version netManager si elle est gérée, sinon dernière lecture du routeur
function listEntries(name) {
    const managed = props.routerLists.find((l) => l.name === name);
    if (managed) return { managed: true, entries: managed.entries.map((e) => ({ ...e, disabled: e.enabled === false })) };
    const r = props.snapshot?.data?.address_list_entries?.[name];
    return r ? { managed: false, entries: r.entries } : null;
}
const expanded = ref(new Set());
function toggleList(id) {
    const s = new Set(expanded.value);
    s.has(id) ? s.delete(id) : s.add(id);
    expanded.value = s;
}
const routerNat = computed(() => props.snapshot?.data?.nat || []);
const routerChains = computed(() => [...new Set(routerNat.value.map((r) => r.chain))]);
const taken = computed(() => new Set(props.rules.map((r) => r.adopted_from).filter(Boolean)));
const toAdopt = computed(() => routerNat.value.filter((r) => r.adoptable && !taken.value.has(r.id)));

function iface(r, side) {
    if (r[`${side}_interface`]) return r[`${side}_interface`];
    if (r[`${side}_interface_list`]) return `liste ${r[`${side}_interface_list`]}`;
    return null;
}
// colonnes « traduit vers » : adresse et port séparés
function toAddress(r) {
    if (r.action === 'masquerade') return null; // adresse de l'interface de sortie
    if (r.action === 'redirect') return 'routeur';
    return r.to_addresses;
}
function toPort(r) {
    if (r.to_ports) return r.to_ports;
    return r.action === 'dst-nat' && r.dst_port ? 'même' : null;
}

// ---- ordre
const post = (url, data = {}) => router.post(url, data, { preserveScroll: true });
// ---- réorganisation par glisser-déposer (comme les règles de filtrage ; les règles verrouillées restent à leur rang)
const ordered = ref([...props.rules]);
watch(() => props.rules, (rules) => (ordered.value = [...rules]));
const drag = ref({ from: null, to: null });
function onDragStart(e, i) {
    drag.value = { from: i, to: null };
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', String(ordered.value[i].id)); // requis par Firefox
}
function onDragOver(e, i) {
    if (drag.value.from === null) return;
    e.preventDefault();
    const rect = e.currentTarget.getBoundingClientRect();
    drag.value.to = e.clientY > rect.top + rect.height / 2 ? i + 1 : i; // avant ou après la ligne survolée
}
function onDrop() {
    const { from, to } = drag.value;
    drag.value = { from: null, to: null };
    if (from === null || to === null || to === from || to === from + 1) return;
    const next = [...ordered.value];
    const [moved] = next.splice(from, 1);
    next.splice(to > from ? to - 1 : to, 0, moved);
    if (ordered.value.some((r, i) => r.locked && next[i].id !== r.id)) {
        toastError('Une règle verrouillée ne peut pas être déplacée ni enjambée.');
        return;
    }
    ordered.value = next;
    router.post(`/firewall/${props.device.id}/nat/reorder`, { ids: next.map((r) => r.id) }, {
        preserveScroll: true,
        onError: () => (ordered.value = [...props.rules]),
    });
}
function onDragEnd() {
    drag.value = { from: null, to: null };
}
const dropLine = (i) => (drag.value.from !== null && drag.value.to === i ? 'shadow-[inset_0_2px_0_var(--nm-primary)]' : '')
    + (drag.value.from !== null && i === ordered.value.length - 1 && drag.value.to === ordered.value.length ? ' shadow-[inset_0_-2px_0_var(--nm-primary)]' : '');
function remove(r) {
    if (confirm(`Supprimer la règle de NAT « ${r.comment || TYPES[r.action].label} » ? Elle sera retirée du routeur à la prochaine application.`)) {
        router.delete(`/firewall/nat/${r.id}`, { preserveScroll: true });
    }
}
function lock(r, locked) {
    if (locked || confirm('Déverrouiller cette règle ? Elle pourra de nouveau être modifiée ou supprimée.')) post(`/firewall/nat/${r.id}/lock`, { locked });
}
function adopt(ids) {
    post(`/firewall/${props.device.id}/nat/adopt`, { ids });
}

// ---- formulaire : interface ou liste d'interfaces dans un même choix (« if:… » / « list:… »)
const modal = ref(false);
const editing = ref(null);
watch(modal, (v) => emit('editing', v));
const blank = () => ({
    enabled: true, action: 'dst-nat', in_sel: '', out_sel: '', src_type: 'any', src_address: '', src_address_list: '',
    dst_address: '', protocol: 'tcp', dst_port: '', to_addresses: '', to_ports: '', comment: '',
});
const form = useForm(blank());
const sel = (r, side) => (r[`${side}_interface`] ? `if:${r[`${side}_interface`]}` : r[`${side}_interface_list`] ? `list:${r[`${side}_interface_list`]}` : '');
function open(r = null) {
    editing.value = r;
    form.clearErrors();
    Object.assign(form, blank());
    if (r) {
        Object.assign(form, {
            enabled: r.enabled, action: r.action, in_sel: sel(r, 'in'), out_sel: sel(r, 'out'),
            src_type: r.src_address_list ? 'list' : r.src_address ? 'address' : 'any', src_address: r.src_address || '',
            src_address_list: r.src_address_list || '', dst_address: r.dst_address || '', protocol: r.protocol,
            dst_port: r.dst_port || '', to_addresses: r.to_addresses || '', to_ports: r.to_ports || '', comment: r.comment || '',
        });
    } else {
        const wan = interfaceLists.value.includes('WAN') ? 'list:WAN' : '';
        form.in_sel = wan;
        form.out_sel = wan;
    }
    modal.value = true;
}
function save() {
    const split = (v) => ({ name: v.startsWith('if:') ? v.slice(3) : null, list: v.startsWith('list:') ? v.slice(5) : null });
    form.transform((d) => {
        const i = split(d.in_sel || '');
        const o = split(d.out_sel || '');
        return {
            enabled: d.enabled, action: d.action, protocol: d.protocol, comment: d.comment,
            in_interface: i.name, in_interface_list: i.list, out_interface: o.name, out_interface_list: o.list,
            src_address: d.src_type === 'address' ? d.src_address : null, src_address_list: d.src_type === 'list' ? d.src_address_list : null,
            dst_address: d.dst_address, dst_port: d.protocol === 'any' ? null : d.dst_port,
            to_addresses: d.to_addresses, to_ports: d.protocol === 'any' ? null : d.to_ports,
        };
    });
    const opts = { preserveScroll: true, onSuccess: () => (modal.value = false) };
    editing.value ? form.put(`/firewall/nat/${editing.value.id}`, opts) : form.post(`/firewall/${props.device.id}/nat`, opts);
}
watch(() => form.action, (a) => {
    if (a === 'masquerade' && form.protocol !== 'any' && !form.dst_port) form.protocol = 'any';
    if (isDst(a) && form.protocol === 'any') form.protocol = 'tcp';
});
</script>

<template>
    <div>
        <div class="flex flex-wrap items-center gap-2 p-3 text-xs text-muted">
            Appliquées avec le pare-feu, après les règles de NAT existantes du routeur (qui gardent leur priorité et restent intactes).
            <div class="flex-1" />
            <Button v-if="canOperate" variant="primary" size="sm" :icon="Plus" @click="open()">Nouvelle règle de NAT</Button>
        </div>
        <div class="overflow-x-auto">
            <table v-if="ordered.length" class="nm-table">
                <thead><tr><th class="w-6" /><th>#</th><th>Active</th><th>Type</th><th>Interface</th><th>Source</th><th>Destination</th><th>Protocole</th><th>Port</th><th class="border-l border-line">Adresse traduite</th><th>Port traduit</th><th>Commentaire</th><th /></tr></thead>
                <tbody>
                    <template v-for="(r, i) in ordered" :key="r.id">
                    <tr :class="[!r.enabled && 'opacity-55', drag.from === i && 'opacity-40', dropLine(i)]"
                        :draggable="canOperate && !r.locked" @dragstart="onDragStart($event, i)" @dragover="onDragOver($event, i)"
                        @drop.prevent="onDrop" @dragend="onDragEnd">
                        <td class="pr-0">
                            <GripVertical v-if="canOperate && !r.locked" class="size-4 cursor-grab text-muted active:cursor-grabbing" title="Glisser pour déplacer" />
                        </td>
                        <td class="whitespace-nowrap tabular-nums text-muted">
                            {{ i + 1 }}<AlertTriangle v-if="shadowedBy(i)" class="ml-1 inline size-3.5 text-bad" :title="shadowText(i)" />
                        </td>
                        <td><input type="checkbox" class="accent-[var(--nm-primary)]" :checked="r.enabled" :disabled="!canOperate || r.locked" @change="post(`/firewall/nat/${r.id}/toggle`)" /></td>
                        <td class="whitespace-nowrap">
                            <Badge :tone="TYPES[r.action]?.tone || 'gray'">{{ TYPES[r.action]?.label || r.action }}</Badge>
                            <Import v-if="r.adopted_from" class="ml-1 inline size-3.5 text-warn" :title="`Reprise de la règle ${r.adopted_from} du routeur : modifiée sur place à la prochaine application`" />
                        </td>
                        <td class="nm-mono text-xs">
                            <template v-if="iface(r, isDst(r.action) ? 'in' : 'out')">{{ isDst(r.action) ? 'entrée' : 'sortie' }} {{ iface(r, isDst(r.action) ? 'in' : 'out') }}</template>
                            <span v-else class="text-muted">toutes</span>
                        </td>
                        <td class="nm-mono whitespace-nowrap text-xs">
                            <button v-if="r.src_address_list" type="button" class="inline-flex items-center gap-1 rounded hover:text-primary"
                                :title="expanded.has(r.id) ? 'Replier la liste' : 'Voir les adresses de la liste'" @click="toggleList(r.id)">
                                <component :is="expanded.has(r.id) ? ChevronDown : ChevronRight" class="size-3.5" />
                                <span class="font-sans text-muted">liste</span><span class="underline decoration-dotted">{{ r.src_address_list }}</span>
                            </button>
                            <template v-else-if="r.src_address">{{ r.src_address }}</template>
                            <span v-else class="text-muted">toutes</span>
                        </td>
                        <td class="nm-mono text-xs"><template v-if="r.dst_address">{{ r.dst_address }}</template><span v-else class="text-muted">toutes</span></td>
                        <td class="text-xs"><template v-if="r.protocol !== 'any'">{{ PROTOS[r.protocol] }}</template><span v-else class="text-muted">tous</span></td>
                        <td class="nm-mono text-xs"><template v-if="r.dst_port">{{ r.dst_port }}</template><span v-else class="text-muted">—</span></td>
                        <td class="nm-mono whitespace-nowrap border-l border-line text-xs">
                            <ArrowRight class="mr-1 inline size-3 text-muted" />
                            <template v-if="toAddress(r)">{{ toAddress(r) }}</template>
                            <span v-else class="font-sans text-muted" title="Masquerade : adresse de l'interface de sortie">adresse de sortie</span>
                        </td>
                        <td class="nm-mono text-xs">
                            <span v-if="toPort(r) === 'même'" class="font-sans text-muted" title="Même port que le port externe">même</span>
                            <template v-else-if="toPort(r)">{{ toPort(r) }}</template>
                            <span v-else class="text-muted">—</span>
                        </td>
                        <td class="max-w-56 truncate text-xs text-muted" :title="r.comment">{{ r.comment }}</td>
                        <td class="whitespace-nowrap text-right">
                            <span v-if="r.locked" class="mr-1 inline-flex text-warn" :title="`Verrouillée${r.locked_by ? ' par ' + r.locked_by.name : ''}`"><Lock class="size-3.5" /></span>
                            <template v-if="canOperate && !r.locked">
                                <Button size="sm" variant="ghost" :icon="Pencil" title="Modifier" @click="open(r)" />
                                <Button size="sm" variant="ghost" :icon="Trash2" title="Supprimer" @click="remove(r)" />
                            </template>
                            <Button v-if="isAdmin" size="sm" variant="ghost" :icon="r.locked ? Unlock : Lock" :title="r.locked ? 'Déverrouiller' : 'Verrouiller'" @click="lock(r, !r.locked)" />
                        </td>
                    </tr>
                    <tr v-if="r.src_address_list && expanded.has(r.id)">
                        <td colspan="5" />
                        <td colspan="8" class="pt-0">
                            <div class="rounded-md bg-surface-2 px-3 py-2 text-xs">
                                <div class="mb-1 flex items-center gap-2">
                                    <span class="font-medium">Liste {{ r.src_address_list }}</span>
                                    <span class="text-muted">{{ listEntries(r.src_address_list)?.managed ? 'gérée par netManager' : 'lue sur le routeur' }}</span>
                                    <button type="button" class="ml-auto text-primary hover:underline" @click="emit('show-list', r.src_address_list)">Gérer la liste</button>
                                </div>
                                <ul v-if="listEntries(r.src_address_list)" class="space-y-0.5">
                                    <li v-for="e in listEntries(r.src_address_list).entries" :key="e.id || e.address" :class="['flex gap-3', e.disabled && 'opacity-50']">
                                        <span class="nm-mono w-44">{{ e.address }}</span><span class="text-muted">{{ e.comment }}</span>
                                        <span v-if="e.dynamic" class="text-muted">dynamique</span>
                                    </li>
                                    <li v-if="!listEntries(r.src_address_list).entries.length" class="text-muted">Liste vide.</li>
                                </ul>
                                <p v-else class="text-muted">Liste inconnue : « Lire le routeur » pour afficher son contenu.</p>
                            </div>
                        </td>
                    </tr>
                    </template>
                </tbody>
            </table>
            <EmptyState v-else :icon="Waypoints" title="Aucune règle de NAT netManager"
                text="Ajoutez une redirection de port ou un NAT source, ou reprenez une règle existante du routeur (ci-dessous)." />
        </div>

        <!-- NAT en place sur le routeur -->
        <div class="border-t border-line p-4">
            <div class="mb-3 flex flex-wrap items-center gap-2 text-xs text-muted">
                <span class="font-medium text-fg">NAT en place sur le routeur</span>
                <span><template v-if="snapshot">lu {{ ago(snapshot.read_at) }} · </template>lecture seule</span>
                <button v-if="canOperate" type="button" class="text-primary hover:underline" @click="emit('read')">Relire</button>
                <div class="flex-1" />
                <Button v-if="canOperate && toAdopt.length > 1" size="sm" :icon="Import"
                    title="Copie les règles manuelles dans netManager ; elles seront modifiées sur place (sans doublon) à la prochaine application"
                    @click="adopt(toAdopt.map((r) => r.id))">Tout reprendre ({{ toAdopt.length }})</Button>
            </div>
            <p v-if="!snapshot || !snapshot.data?.nat" class="text-xs text-muted">« Lire le routeur » affiche les règles de NAT en place.</p>
            <div v-for="c in routerChains" :key="c" class="mb-4">
                <div class="nm-label">Chaîne {{ c }}</div>
                <ul class="divide-y divide-line rounded-lg border border-line text-xs">
                    <li v-for="r in routerNat.filter((x) => x.chain === c)" :key="r.id"
                        :class="['flex flex-wrap items-center gap-2 px-3 py-1.5', r.disabled && 'opacity-50', r.origin === 'netmanager' && 'bg-primary-soft/40']">
                        <span class="w-6 tabular-nums text-muted">{{ r.position }}</span>
                        <Badge :tone="ORIGINS[r.origin]?.[0] || 'gray'">{{ ORIGINS[r.origin]?.[1] || r.origin }}</Badge>
                        <span class="font-medium">{{ r.action }}</span>
                        <span class="nm-mono text-muted">{{ r.summary }}</span>
                        <span class="ml-auto max-w-80 truncate text-muted" :title="r.comment">{{ r.comment }}</span>
                        <template v-if="canOperate && ['manual', 'defconf'].includes(r.origin)">
                            <span v-if="taken.has(r.id)" class="text-warn" title="Reprise : sera modifiée sur place à la prochaine application">reprise</span>
                            <Button v-else size="sm" variant="ghost" :icon="Import" :disabled="!r.adoptable"
                                :title="r.adoptable ? 'Reprendre dans netManager (modifiée sur place, sans doublon). Reprise seule : placée après les règles manuelles restantes ; « Tout reprendre » garde l\'ordre.' : `Non reprenable : ${r.reason}`"
                                @click="adopt([r.id])">Reprendre</Button>
                        </template>
                    </li>
                </ul>
            </div>
        </div>
    </div>

    <Modal :open="modal" :title="editing ? 'Règle de NAT' : 'Nouvelle règle de NAT'" width="max-w-2xl" @close="modal = false">
        <form id="nat-form" class="grid gap-4 sm:grid-cols-2" @submit.prevent="save">
            <Field label="Type" class="sm:col-span-2" :hint="TYPES[form.action].hint" :error="form.errors.action">
                <select v-model="form.action" class="nm-input" :disabled="!!editing && !!editing.adopted_from">
                    <option v-for="(t, k) in TYPES" :key="k" :value="k">{{ t.label }} ({{ k }})</option>
                </select>
            </Field>
            <Field v-if="isDst(form.action)" label="Interface d'entrée" hint="D'où arrive le trafic (en général le WAN)" :error="form.errors.in_interface">
                <select v-model="form.in_sel" class="nm-input">
                    <option value="">— Toutes —</option>
                    <optgroup v-if="interfaceLists.length" label="Listes d'interfaces"><option v-for="l in interfaceLists" :key="l" :value="`list:${l}`">{{ l }}</option></optgroup>
                    <optgroup label="Interfaces"><option v-for="i in interfaces" :key="i.name" :value="`if:${i.name}`">{{ i.name }}{{ i.comment ? ` (${i.comment})` : '' }}</option></optgroup>
                </select>
            </Field>
            <Field v-else label="Interface de sortie" hint="Par où sort le trafic (en général le WAN)" :error="form.errors.out_interface">
                <select v-model="form.out_sel" class="nm-input">
                    <option value="">— Toutes —</option>
                    <optgroup v-if="interfaceLists.length" label="Listes d'interfaces"><option v-for="l in interfaceLists" :key="l" :value="`list:${l}`">{{ l }}</option></optgroup>
                    <optgroup label="Interfaces"><option v-for="i in interfaces" :key="i.name" :value="`if:${i.name}`">{{ i.name }}{{ i.comment ? ` (${i.comment})` : '' }}</option></optgroup>
                </select>
            </Field>
            <Field label="Source" :hint="isDst(form.action) ? 'Facultatif : limiter à certaines adresses distantes' : 'Réseau ou machine concernés'" :error="form.errors.src_address || form.errors.src_address_list">
                <div class="flex gap-2">
                    <select v-model="form.src_type" class="nm-input w-32 shrink-0">
                        <option value="any">Toutes</option><option value="address">Adresse</option><option value="list" :disabled="!addressLists.length">Liste</option>
                    </select>
                    <input v-if="form.src_type === 'address'" v-model="form.src_address" class="nm-input nm-mono" placeholder="192.168.10.0/24" />
                    <select v-else-if="form.src_type === 'list'" v-model="form.src_address_list" class="nm-input">
                        <option value="">— Choisir —</option>
                        <option v-for="l in addressLists" :key="l" :value="l">{{ l }}</option>
                    </select>
                </div>
            </Field>
            <Field v-if="isDst(form.action)" label="Adresse de destination" hint="Facultatif : adresse publique visée (plusieurs IP publiques)" :error="form.errors.dst_address">
                <input v-model="form.dst_address" class="nm-input nm-mono" placeholder="185.215.14.104" />
            </Field>
            <Field label="Protocole" :error="form.errors.protocol">
                <select v-model="form.protocol" class="nm-input">
                    <option v-for="(l, k) in PROTOS" :key="k" :value="k">{{ k === 'any' ? 'Tous' : l }}</option>
                </select>
            </Field>
            <Field v-if="form.protocol !== 'any'" :label="isDst(form.action) ? 'Port(s) externe(s)' : 'Port(s) de destination'" hint="Ex. 443 ou 80,443 ou 8000-8100" :error="form.errors.dst_port">
                <input v-model="form.dst_port" class="nm-input nm-mono" placeholder="443" />
            </Field>
            <Field v-if="['dst-nat', 'src-nat'].includes(form.action)" :label="form.action === 'dst-nat' ? 'Vers l\'adresse interne' : 'Adresse de sortie'" :error="form.errors.to_addresses">
                <input v-model="form.to_addresses" class="nm-input nm-mono" :placeholder="form.action === 'dst-nat' ? '192.168.130.129' : '185.215.14.104'" required />
            </Field>
            <Field v-if="form.action !== 'masquerade' && form.protocol !== 'any'" :label="form.action === 'redirect' ? 'Port du routeur' : 'Vers le port'"
                :hint="form.action === 'dst-nat' ? 'Vide : même port' : ''" :error="form.errors.to_ports">
                <input v-model="form.to_ports" class="nm-input nm-mono" placeholder="8443" />
            </Field>
            <Field label="Commentaire" class="sm:col-span-2" :error="form.errors.comment"><input v-model="form.comment" class="nm-input" maxlength="120" /></Field>
            <div class="sm:col-span-2"><Toggle v-model="form.enabled" label="Règle active" /></div>
            <p v-if="form.action === 'dst-nat'" class="text-xs text-muted sm:col-span-2">
                Le trafic redirigé passe ensuite par la chaîne forward du pare-feu : la règle par défaut « drop all from WAN not DSTNATed » le laisse passer.
            </p>
        </form>
        <template #footer>
            <Button @click="modal = false">Annuler</Button>
            <Button type="submit" form="nat-form" variant="primary" :loading="form.processing">Enregistrer</Button>
        </template>
    </Modal>
</template>
