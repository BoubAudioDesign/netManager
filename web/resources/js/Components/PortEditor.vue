<script setup>
import { computed, reactive, ref, watch } from 'vue';
import { Link, usePage } from '@inertiajs/vue3';
import { AlertTriangle, ArrowUp, ChevronDown, CheckCircle2, Eye, Loader2, RotateCw, ShieldCheck, ShieldPlus, Zap } from 'lucide-vue-next';
import Button from './ui/Button.vue';
import Field from './ui/Field.vue';
import Toggle from './ui/Toggle.vue';
import Badge from './ui/Badge.vue';
import ChangeList from './ChangeList.vue';
import EndpointForm from './EndpointForm.vue';
import TrunkClone from './TrunkClone.vue';
import TrafficGauges from './TrafficGauges.vue';
import TrafficHistory from './TrafficHistory.vue';
import { useLive } from '../lib/traffic';
import { bps, portNum, speed } from '../lib/format';
import { errorMessage, http } from '../lib/api';
import { toastError } from '../lib/toasts';
import { isAsleep, linkIssueText } from '../lib/linkIssue';
import { runJob, useJobFlow } from '../lib/useJobFlow';

const props = defineProps({
    device: { type: Object, required: true },
    port: { type: Object, required: true },
    vlans: { type: Array, required: true },
    busy: { type: String, default: null }, // modification en attente / en cours sur ce port
});
const emit = defineEmits(['applied']);

const page = usePage();
const canEdit = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const vlanCapable = computed(() => ['access', 'trunk'].includes(props.port.mode));

// trafic : jauges temps réel (rafraîchies toutes les 5 s) et historique dépliable (choix mémorisé)
const live = useLive(() => [props.port.id]);
const showHistory = ref(localStorage.getItem('nm-port-history') === '1');
watch(showHistory, (v) => localStorage.setItem('nm-port-history', v ? '1' : '0'));

const form = reactive({});
let snapshot = '';
function load() {
    Object.assign(form, {
        description: props.port.label ?? props.port.comment ?? '',
        mac_auth: !!props.port.mac_auth,
        mac_auth_multi_vlan: !!props.port.mac_auth_multi_vlan,
        mode: vlanCapable.value ? props.port.mode : null,
        pvid: props.port.pvid || 1,
        tagged_vlans: [...(props.port.tagged_vlans || [])],
        poe_mode: props.port.poe_mode,
        poe_priority: props.port.poe_priority,
        poe_max_w: props.port.poe_max_w,
        force: false,
    });
    snapshot = JSON.stringify(form);
}
load();

const flow = useJobFlow({ forceable: true, successMessage: `Port ${portNum(props.port)} mis à jour.`, onApplied: () => emit('applied') });
// rafraîchissement automatique : le formulaire suit l'équipement tant qu'il n'a pas été modifié
watch(() => props.port, (port, old) => {
    if (port.id !== old?.id) { load(); flow.reset(); return; }
    if (JSON.stringify(form) === snapshot && flow.state.value === 'idle') load();
});
watch(form, () => { if (flow.state.value === 'preview') flow.reset(); }, { deep: true });

const macAuthCapable = computed(() => props.port.physical && !!props.device.facts?.mac_auth_supported);
const multiVlanCapable = computed(() => macAuthCapable.value && !!props.device.facts?.mac_auth_multi_vlan_supported);
watch(() => form.mac_auth, (on) => { if (!on) form.mac_auth_multi_vlan = false; });
const poeOptions = computed(() => props.device.facts?.poe?.port_options || []);
const poeMaxRange = computed(() => props.device.facts?.poe?.max_power_range_w || [1, 30]);

const dirty = computed(() =>
    form.description.trim() !== (props.port.label ?? props.port.comment ?? '').trim() ||
    (macAuthCapable.value && form.mac_auth !== !!props.port.mac_auth) ||
    (multiVlanCapable.value && form.mac_auth_multi_vlan !== !!props.port.mac_auth_multi_vlan) ||
    (props.port.poe_supported && (form.poe_mode !== props.port.poe_mode || form.poe_priority !== props.port.poe_priority ||
        (form.poe_max_w ?? null) !== (props.port.poe_max_w ?? null))) ||
    (vlanCapable.value && (form.mode !== props.port.mode || Number(form.pvid) !== Number(props.port.pvid) ||
        (form.mode === 'trunk' && [...form.tagged_vlans].sort().join() !== [...props.port.tagged_vlans].sort().join()))),
);

// Comware : les VLAN d'un trunk sont la liste « port trunk permit vlan », PVID compris s'il y est autorisé
const permitList = computed(() => !!props.device.facts?.trunk_permit_list);
// clonage d'un trunk d'un autre port : remplit le formulaire, appliqué après prévisualisation
const cloned = ref(null);
function cloneTrunk(c) {
    Object.assign(form, { mode: 'trunk', pvid: c.pvid, tagged_vlans: c.tagged_vlans });
    cloned.value = c;
}
watch(() => form.mode, (m) => { if (m !== 'trunk') cloned.value = null; });
watch(() => props.port.id, () => (cloned.value = null));

function setMode(mode) {
    // passage d'un port d'accès en trunk : son VLAN (futur PVID) reste autorisé par défaut
    if (mode === 'trunk' && form.mode !== 'trunk' && permitList.value && !form.tagged_vlans.length) form.tagged_vlans = [Number(form.pvid)];
    form.mode = mode;
}

function toggleVlan(vid) {
    const i = form.tagged_vlans.indexOf(vid);
    i >= 0 ? form.tagged_vlans.splice(i, 1) : form.tagged_vlans.push(vid);
}

function preview() {
    flow.preview((dry, forced) => http.put(`/devices/${props.device.id}/interfaces/${props.port.id}`, { ...form, force: form.force || forced, dry_run: dry }));
}

// ------------------------------------------------------------ appareils branchés et autorisation RADIUS
const connected = computed(() => props.port.connected || { items: [], total: 0 });
const EP_STATUS = { active: ['green', 'Autorisé'], disabled: ['gray', 'Désactivé'], expired: ['amber', 'Expiré'] };
const epOptions = ref(null);
const epTarget = ref(null); // appareil en cours d'enregistrement
async function authorize(c) {
    try {
        if (!epOptions.value) epOptions.value = (await http.get('/access/options')).data;
        epTarget.value = c;
    } catch (e) {
        toastError(errorMessage(e));
    }
}
const epPreset = computed(() => {
    const c = epTarget.value;
    if (!c) return {};
    return {
        mac: c.mac, name: c.name || c.ip || '', vlan_vid: c.vlan || (props.port.mac_auth ? null : props.port.pvid) || null,
        description: `vu sur ${props.device.name} ${props.port.name}`.slice(0, 255),
    };
});
const epSources = computed(() => {
    const c = epTarget.value;
    if (!c) return {};
    return {
        mac: `adresse vue sur le port${c.source === 'lldp' ? ' (LLDP)' : ''}`, ...(c.name ? { name: c.source === 'lldp' ? 'nom LLDP' : 'nom du client' } : {}),
        ...(epPreset.value.vlan_vid ? { vlan_vid: c.vlan ? `VLAN actuel (${c.vlan})` : 'VLAN du port' } : {}),
        description: 'emplacement',
    };
});

// activation / désactivation et redémarrage du port : appliqués tout de suite, sans prévisualisation
const portAction = ref(null); // 'admin' | 'bounce' pendant la tâche
const adminTarget = ref(null); // état demandé, affiché pendant la tâche
const portUrl = computed(() => `/devices/${props.device.id}/interfaces/${props.port.id}`);
const bounceBlocked = computed(() => props.port.is_uplink && !props.port.mac_auth);

async function setAdmin(on) {
    if (portAction.value) return;
    if (!on) {
        const msg = props.port.is_uplink
            ? `Le port ${portNum(props.port)} est un port montant : le désactiver coupe les équipements situés derrière, et l'accès à ce switch s'il passe par ce port. Désactiver quand même ?`
            : `Désactiver le port ${portNum(props.port)} ? Les appareils branchés perdent le réseau.`;
        if (!confirm(msg)) return;
    }
    portAction.value = 'admin';
    adminTarget.value = on;
    const job = await runJob(() => http.put(portUrl.value, { admin_up: on, force: !on && !!props.port.is_uplink, dry_run: false }), {
        success: `Port ${portNum(props.port)} ${on ? 'activé' : 'désactivé'}.`,
        pending: () => { portAction.value = null; adminTarget.value = null; },
    });
    if (job) emit('applied');
}

async function bouncePort() {
    if (portAction.value || !confirm(`Redémarrer le port ${portNum(props.port)} ? Il est coupé 5 secondes puis rallumé ; les appareils branchés se reconnectent.`)) return;
    portAction.value = 'bounce';
    const job = await runJob(() => http.post(`${portUrl.value}/bounce`), {
        success: (j) => j.result?.message || `Port ${portNum(props.port)} redémarré.`,
        pending: () => (portAction.value = null),
    });
    if (job) emit('applied');
}

const cycling = reactive({ on: false });
function poeCycle() {
    if (!confirm(`Couper puis rétablir l'alimentation PoE du port ${portNum(props.port)} ?`)) return;
    cycling.on = true;
    runJob(() => http.post(`/devices/${props.device.id}/interfaces/${props.port.id}/poe-cycle`), {
        success: 'Cycle PoE effectué.',
        pending: () => (cycling.on = false),
        reload: false,
    });
}
</script>

<template>
    <div class="space-y-5">
        <!-- Résumé -->
        <div class="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            <div>
                <div class="nm-label">État</div>
                <Badge :tone="!port.admin_up ? 'gray' : port.oper_up ? 'green' : 'amber'">
                    {{ !port.admin_up ? 'Désactivé' : port.oper_up ? 'Connecté' : 'Déconnecté' }}
                </Badge>
                <Loader2 v-if="busy" :class="['ml-1 inline size-4 text-warn', busy === 'running' && 'animate-spin']"
                    :title="busy === 'running' ? 'Mise à jour du port en cours sur l’équipement…' : 'Mise à jour du port en attente…'" />
                <Badge v-if="port.is_uplink" tone="blue" class="ml-1"
                    title="Port montant / trunk : la désactivation ou la modification des VLAN demandent une confirmation renforcée (sauf port déconnecté)">
                    <ArrowUp class="mr-0.5 inline size-3" />Montant</Badge>
            </div>
            <div><div class="nm-label">Vitesse</div>{{ port.oper_up ? speed(port.speed_mbps) : '—' }}</div>
            <div><div class="nm-label">Reçu</div>{{ bps(live[port.id]?.rx_bps ?? port.rx_bps) }}</div>
            <div><div class="nm-label">Émis</div>{{ bps(live[port.id]?.tx_bps ?? port.tx_bps) }}</div>
        </div>
        <!-- Trafic : jauges et historique -->
        <section v-if="port.id" class="rounded-lg border border-line p-3">
            <div class="flex items-center gap-2">
                <span class="nm-label mb-0 flex-1">Trafic</span>
                <Link :href="`/traffic?tab=ports&device=${device.id}&port=${port.id}`" class="text-xs text-primary hover:underline">Page Trafic</Link>
                <button type="button" class="flex items-center gap-1 text-xs text-muted hover:text-fg" @click="showHistory = !showHistory">
                    Historique <ChevronDown :class="['size-3.5 transition', showHistory && 'rotate-180']" />
                </button>
            </div>
            <TrafficGauges v-if="port.oper_up" :iface="live[port.id] || port" size="sm" class="mt-1" />
            <p v-else class="mt-1 text-xs text-muted">Port déconnecté.</p>
            <TrafficHistory v-if="showHistory" :interface-id="port.id" range="6h" height="h-48" class="mt-2" />
        </section>
        <div v-if="port.mac_auth" class="text-sm text-muted">
            <AlertTriangle v-if="device.facts?.mac_auth_issue" class="mr-1 inline size-4 text-warn"
                :title="`${device.facts.mac_auth_issue} Réparation : bouton « Réparer l'auth. MAC » de la fiche de l'équipement.`" />
            Authentification MAC{{ port.mac_auth_multi_vlan ? ' multi-VLAN' : '' }} ·
            <template v-if="port.active_vlans?.length">VLAN actif <b class="text-fg">{{ port.active_vlans.join(', ') }}</b> (VLAN par défaut du port : {{ port.pvid }})</template>
            <template v-else>aucun device authentifié, VLAN par défaut {{ port.pvid }}</template>
        </div>
        <div v-if="port.neighbor_name || port.comment" class="text-sm text-muted">
            <span v-if="port.neighbor_name">Raccordé à <b class="text-fg">{{ port.neighbor_name }}</b></span>
            <span v-if="port.comment"> · {{ port.comment }}</span>
        </div>
        <!-- Connexion : contrôle de liaison et appareils branchés -->
        <div v-if="port.link_issue" :class="['flex items-start gap-2 rounded-lg border p-3 text-sm', isAsleep(port) ? 'border-warn/40 bg-warn/10 text-warn' : 'border-bad/40 bg-bad/10 text-bad']">
            <AlertTriangle class="mt-0.5 size-4 shrink-0" />
            <span>{{ linkIssueText(port) }}{{ isAsleep(port) ? '' : " Vérifiez le câble et l'appareil." }}</span>
        </div>
        <section v-if="port.oper_up">
            <div class="nm-label mb-1.5">Connexion{{ connected.total ? ` (${connected.total})` : '' }}</div>
            <p v-if="!connected.total" class="text-sm text-muted">
                Aucune adresse MAC apprise sur ce port{{ port.link_issue === 'no_rx' ? " : l'appareil branché n'envoie rien" : '' }}.
            </p>
            <ul v-else class="divide-y divide-line rounded-lg border border-line text-sm">
                <li v-for="c in connected.items" :key="c.mac" class="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
                    <span class="nm-mono shrink-0">{{ c.mac }}</span>
                    <span class="min-w-0 flex-1 truncate">{{ c.endpoint?.name || c.name || '—' }}
                        <span v-if="c.ip" class="nm-mono text-xs text-muted"> · {{ c.ip }}</span>
                        <span v-if="c.vlan" class="text-xs text-muted"> · VLAN {{ c.vlan }}</span>
                        <span v-if="c.source === 'lldp'" class="text-xs text-muted"> · LLDP</span>
                        <span v-if="c.via_uplink" class="text-xs text-muted"> · derrière</span>
                    </span>
                    <Badge v-if="c.endpoint" :tone="EP_STATUS[c.endpoint.status]?.[0] || 'gray'" :title="`Authentification réseau : ${c.endpoint.name}${c.endpoint.vlan ? `, VLAN ${c.endpoint.vlan}` : ''}`">
                        <ShieldCheck class="mr-0.5 inline size-3" />{{ EP_STATUS[c.endpoint.status]?.[1] || c.endpoint.status }}
                    </Badge>
                    <Button v-else-if="canEdit" size="sm" :icon="ShieldPlus" title="Enregistrer cette adresse dans Authentification réseau (RADIUS)"
                        @click="authorize(c)">Autoriser (RADIUS)</Button>
                </li>
            </ul>
            <p v-if="connected.total > connected.items.length" class="mt-1 text-xs text-muted">
                {{ connected.items.length }} premières adresses sur {{ connected.total }}.
            </p>
            <EndpointForm v-if="epOptions" :open="!!epTarget" :preset="epPreset" :sources="epSources"
                :users="epOptions.users" :groups="epOptions.groups" :vlans="epOptions.vlans"
                @close="epTarget = null" @saved="emit('applied')" />
        </section>

        <fieldset :disabled="!canEdit" class="space-y-5">
            <Field label="Nom du port" :hint="port.default_name
                ? `Enregistré dans le nom de l'interface (${port.default_name}-<nom>) ; vide : nom d'usine ${port.default_name}`
                : 'Enregistré sur l\'équipement (description du port) et repris dans netManager ; vide : supprimé'">
                <input v-model="form.description" class="nm-input" maxlength="64" :placeholder="port.default_name ? 'nom' : port.name" />
            </Field>
            <div class="flex flex-wrap items-center justify-between gap-3">
                <Toggle :model-value="adminTarget ?? port.admin_up" :disabled="!!portAction || !canEdit" label="Port activé"
                    :description="portAction === 'admin' ? 'Application en cours…' : 'Ouvrir ou fermer le port (appliqué immédiatement)'"
                    @update:model-value="setAdmin" />
                <Button v-if="port.physical && port.admin_up" size="sm" :icon="RotateCw" :loading="portAction === 'bounce'"
                    :disabled="!!portAction || bounceBlocked || !canEdit"
                    :title="bounceBlocked ? 'Port montant : le couper empêcherait netManager de le rallumer' : 'Couper le port 5 secondes puis le rallumer'"
                    @click="bouncePort">Redémarrer le port</Button>
                <p v-if="port.physical && port.admin_up && bounceBlocked" class="w-full text-xs text-muted">
                    Redémarrage indisponible sur un port montant : une fois coupé, netManager pourrait ne plus joindre le switch pour le rallumer.
                </p>
            </div>
            <Toggle v-if="macAuthCapable" v-model="form.mac_auth" label="Authentification MAC (RADIUS)"
                description="Seuls les devices autorisés (Authentification réseau) passent, dans le VLAN qui leur est attribué" />
            <div v-if="multiVlanCapable && form.mac_auth" class="ml-6 border-l border-line pl-4">
                <Toggle v-model="form.mac_auth_multi_vlan" label="Multi-VLAN"
                    description="Plusieurs devices sur ce port (derrière un petit switch), chacun dans son propre VLAN. Sinon, tous doivent avoir le même VLAN." />
            </div>

            <div v-if="vlanCapable" class="space-y-3">
                <TrunkClone :device="device" :exclude="[port.id]" :vlans="vlans" @pick="cloneTrunk" />
                <p v-if="cloned" class="text-xs text-muted">
                    Configuration copiée depuis <b class="text-fg">{{ cloned.source }}</b> : natif {{ cloned.pvid }}, VLAN {{ cloned.tagged_vlans.join(', ') || '—' }}.
                    Prévisualisez pour vérifier les commandes avant d'appliquer.
                    <span v-if="cloned.missing.length" class="block text-warn">VLAN inconnus de netManager pour cet équipement : {{ cloned.missing.join(', ') }}. Ils ne sont pas cochables ci-dessous ; vérifiez la prévisualisation.</span>
                </p>
                <div class="nm-label">Mode VLAN</div>
                <div class="inline-flex rounded-lg border border-line p-0.5">
                    <button v-for="m in [['access', 'Accès'], ['trunk', 'Trunk']]" :key="m[0]" type="button"
                        :class="['rounded-md px-3 py-1 text-sm', form.mode === m[0] ? 'bg-primary text-white' : 'text-muted hover:text-fg']"
                        @click="setMode(m[0])">{{ m[1] }}</button>
                </div>
                <Field :label="form.mode === 'trunk' ? 'VLAN natif (PVID)' : 'VLAN'">
                    <select v-model.number="form.pvid" class="nm-input">
                        <option v-for="v in vlans" :key="v.vid" :value="v.vid">{{ v.vid }} — {{ v.name }}</option>
                    </select>
                </Field>
                <div v-if="form.mode === 'trunk'">
                    <div class="nm-label">{{ permitList ? 'VLAN autorisés (port trunk permit vlan)' : 'VLAN taggés' }}</div>
                    <div class="flex flex-wrap gap-1.5">
                        <button v-for="v in vlans" :key="v.vid" type="button"
                            :class="['rounded-full border px-2.5 py-1 text-xs transition', form.tagged_vlans.includes(v.vid) ? 'border-primary bg-primary-soft text-primary' : 'border-line text-muted hover:text-fg']"
                            @click="toggleVlan(v.vid)">{{ v.vid }} · {{ v.name }}</button>
                    </div>
                    <p v-if="permitList" :class="['mt-2 text-xs', form.tagged_vlans.includes(Number(form.pvid)) ? 'text-muted' : 'text-warn']">
                        <template v-if="form.tagged_vlans.includes(Number(form.pvid))">
                            Le VLAN {{ form.pvid }} (PVID) est autorisé : il passe non taggé, les autres VLAN cochés passent taggés.
                        </template>
                        <template v-else>
                            Le VLAN {{ form.pvid }} (PVID) n'est pas autorisé sur ce trunk : les trames non taggées reçues seront rejetées.
                            Cochez-le pour les accepter.
                        </template>
                    </p>
                    <p v-else-if="form.tagged_vlans.includes(Number(form.pvid))" class="mt-2 text-xs text-muted">
                        <template v-if="device.facts?.trunk_tagged_pvid">
                            VLAN {{ form.pvid }} natif et taggé : les trames non taggées reçues sur ce port vont dans le VLAN {{ form.pvid }},
                            qui sort taggé ; aucun VLAN ne sort non taggé. Pour un natif non taggé, décochez-le des VLAN taggés.
                        </template>
                        <template v-else>
                            Sur cet équipement, le VLAN natif est toujours non taggé : le VLAN {{ form.pvid }} sera retiré des VLAN taggés.
                        </template>
                    </p>
                </div>
            </div>
            <p v-else class="text-xs text-muted">Port routé (hors bridge) : configuration VLAN non applicable ici.</p>

            <div v-if="port.poe_supported" class="space-y-2">
                <div class="nm-label flex items-center gap-1"><Zap class="size-3.5 text-warn" /> PoE
                    <span v-if="port.poe_power_w" class="ml-1 text-fg">{{ port.poe_power_w }} W</span>
                    <span v-if="port.poe_status" class="ml-1">({{ port.poe_status }})</span>
                </div>
                <div class="flex flex-wrap items-center gap-2">
                    <select v-model="form.poe_mode" class="nm-input w-auto">
                        <option value="auto-on">Automatique</option>
                        <option value="forced-on">Forcé</option>
                        <option value="off">Désactivé</option>
                    </select>
                    <Button size="sm" :icon="RotateCw" :loading="cycling.on" @click="poeCycle">Redémarrer l'appareil</Button>
                </div>
                <div v-if="poeOptions.length" class="grid gap-3 sm:grid-cols-2">
                    <Field v-if="poeOptions.includes('priority')" label="Priorité" hint="Budget dépassé : les ports critiques sont coupés en dernier">
                        <select v-model="form.poe_priority" class="nm-input">
                            <option value="low">Basse</option>
                            <option value="high">Haute</option>
                            <option value="critical">Critique</option>
                        </select>
                    </Field>
                    <Field v-if="poeOptions.includes('max_power')" label="Puissance maximale (W)" :hint="`Vide : selon la classe de l'appareil (max ${poeMaxRange[1]} W)`">
                        <input v-model.number="form.poe_max_w" type="number" step="0.1" :min="poeMaxRange[0]" :max="poeMaxRange[1]" class="nm-input"
                            @input="form.poe_max_w = form.poe_max_w === '' ? null : form.poe_max_w" />
                    </Field>
                </div>
            </div>
        </fieldset>

        <!-- Prévisualisation / application -->
        <div v-if="canEdit" class="space-y-3 border-t border-line pt-4">
            <div v-if="flow.state.value === 'error'" class="space-y-2 rounded-lg bg-bad/10 p-3 text-sm text-bad">
                <div class="flex gap-2"><AlertTriangle class="mt-0.5 size-4 shrink-0" />{{ flow.error.value }}</div>
                <label v-if="flow.needsForce.value" class="flex items-center gap-2 text-fg">
                    <input v-model="form.force" type="checkbox" class="accent-[var(--nm-primary)]" />
                    Je confirme la modification de ce port montant, puis « {{ flow.label.value }} » à nouveau
                </label>
            </div>
            <ChangeList v-if="flow.state.value === 'preview' && flow.changes.value.length" :changes="flow.changes.value" />
            <p v-if="flow.state.value === 'preview' && !flow.changes.value.length" class="flex items-center gap-2 text-sm text-ok">
                <CheckCircle2 class="size-4" /> L'équipement est déjà dans cet état.
            </p>
            <div class="flex justify-end gap-2">
                <Button v-if="flow.state.value !== 'preview'" variant="primary" :icon="Eye" :disabled="!dirty"
                    :loading="flow.state.value === 'previewing'" @click="preview">{{ flow.label.value }}</Button>
                <template v-else>
                    <Button @click="flow.reset()">Modifier</Button>
                    <Button variant="primary" :disabled="!flow.changes.value.length" :loading="flow.state.value === 'applying'" @click="flow.apply()">
                        Appliquer
                    </Button>
                </template>
            </div>
        </div>
    </div>
</template>
