<script setup>
import { portNum, portTitle } from '../lib/format';
import TrunkClone from './TrunkClone.vue';
import { computed, reactive, ref, watch } from 'vue';
import { AlertTriangle, CheckCircle2, Eye, Zap } from 'lucide-vue-next';
import Button from './ui/Button.vue';
import Field from './ui/Field.vue';
import ChangeList from './ChangeList.vue';
import { http } from '../lib/api';
import { useJobFlow } from '../lib/useJobFlow';

/** Configuration de plusieurs ports à la fois : seuls les champs renseignés sont modifiés. */
const props = defineProps({
    device: { type: Object, required: true },
    ports: { type: Array, required: true },
    vlans: { type: Array, required: true },
});
const emit = defineEmits(['applied']);

const form = reactive({
    naming: '', // '' = ne pas modifier | pattern | clear
    pattern: 'Port {n}',
    start: 1,
    step: 1,
    digits: 0, // 0 = sans zéros
    admin: '', // '' = ne pas modifier | up | down
    mode: '', // '' | access | trunk
    pvid: 1,
    tagged_vlans: [],
    mac_auth: '', // '' | on | multi | off
    poe_mode: '',
    poe_priority: '',
    poe_max_w: '',
    force: false,
});
const skipped = ref([]);

const flow = useJobFlow({ forceable: true, successMessage: `${props.ports.length} port(s) mis à jour.`, onApplied: () => emit('applied') });
watch(form, () => { if (flow.state.value === 'preview') flow.reset(); }, { deep: true });
watch(() => props.ports.map((p) => p.id).join(), () => flow.reset());

const vlanCapable = computed(() => props.ports.some((p) => ['access', 'trunk'].includes(p.mode)));
const macAuthCapable = computed(() => !!props.device.facts?.mac_auth_supported);
const multiCapable = computed(() => macAuthCapable.value && !!props.device.facts?.mac_auth_multi_vlan_supported);
const poePorts = computed(() => props.ports.filter((p) => p.poe_supported));
const poeOptions = computed(() => props.device.facts?.poe?.port_options || []);
const poeMaxRange = computed(() => props.device.facts?.poe?.max_power_range_w || [1, 30]);
const uplinks = computed(() => props.ports.filter((p) => p.is_uplink));

// noms : le compteur {n} s'incrémente dans l'ordre des ports (ajouté en fin de nom s'il est absent)
const ordered = computed(() => [...props.ports].sort((a, b) => (a.position ?? 0) - (b.position ?? 0)
    || String(a.name).localeCompare(String(b.name), 'fr', { numeric: true })));
const names = computed(() => {
    if (!form.naming) return [];
    const tpl = form.pattern.includes('{n}') ? form.pattern : `${form.pattern} {n}`;
    return ordered.value.map((p, i) => {
        const n = String(Number(form.start || 0) + i * Number(form.step || 1)).padStart(Number(form.digits || 0), '0');
        return { port: p, name: form.naming === 'clear' ? '' : tpl.replaceAll('{n}', n).trim().slice(0, 64) };
    });
});

const payload = computed(() => {
    const d = { interfaces: props.ports.map((p) => p.id), force: form.force };
    if (form.naming) d.descriptions = Object.fromEntries(names.value.map((x) => [x.port.id, x.name]));
    if (form.admin) d.admin_up = form.admin === 'up';
    if (form.mode) {
        d.mode = form.mode;
        d.pvid = form.pvid;
        if (form.mode === 'trunk') d.tagged_vlans = form.tagged_vlans;
    }
    if (form.mac_auth) {
        d.mac_auth = form.mac_auth !== 'off';
        d.mac_auth_multi_vlan = form.mac_auth === 'multi';
    }
    if (form.poe_mode) d.poe_mode = form.poe_mode;
    if (form.poe_priority) d.poe_priority = form.poe_priority;
    if (form.poe_max_w !== '' && form.poe_max_w !== null) d.poe_max_w = form.poe_max_w;
    return d;
});
const dirty = computed(() => Object.keys(payload.value).length > 2);

// clonage d'un trunk d'un autre port, appliqué à tous les ports sélectionnés
const cloned = ref(null);
function cloneTrunk(c) {
    Object.assign(form, { mode: 'trunk', pvid: c.pvid, tagged_vlans: c.tagged_vlans });
    cloned.value = c;
}
watch(() => form.mode, (m) => { if (m !== 'trunk') cloned.value = null; });

function toggleVlan(vid) {
    const i = form.tagged_vlans.indexOf(vid);
    i >= 0 ? form.tagged_vlans.splice(i, 1) : form.tagged_vlans.push(vid);
}

function preview() {
    skipped.value = [];
    flow.preview(async (dry, forced) => {
        const res = await http.put(`/devices/${props.device.id}/interfaces/bulk`, { ...payload.value, force: payload.value.force || forced, dry_run: dry });
        skipped.value = res.data.skipped || [];
        return res;
    });
}

const UNCHANGED = '— Ne pas modifier —';
</script>

<template>
    <div class="space-y-5">
        <div class="flex flex-wrap gap-1.5">
            <span v-for="p in ports" :key="p.id" :title="portTitle(p)" class="nm-mono rounded-md bg-hover px-2 py-0.5 text-xs">{{ portNum(p) }}</span>
        </div>

        <div class="space-y-3">
            <Field label="Nom des ports" hint="Enregistré sur l'équipement : description du port, ou nom de l'interface sur MikroTik (ether8-<nom>)">
                <select v-model="form.naming" class="nm-input">
                    <option value="">{{ UNCHANGED }}</option>
                    <option value="pattern">Nommer avec un compteur</option>
                    <option value="clear">Effacer les noms</option>
                </select>
            </Field>
            <div v-if="form.naming === 'pattern'" class="grid gap-3 sm:grid-cols-4">
                <Field label="Modèle" hint="{n} = compteur" class="sm:col-span-2"><input v-model="form.pattern" class="nm-input" maxlength="60" /></Field>
                <Field label="Départ"><input v-model.number="form.start" type="number" class="nm-input" /></Field>
                <Field label="Pas"><input v-model.number="form.step" type="number" min="1" class="nm-input" /></Field>
                <Field label="Chiffres" hint="0 = sans zéros (3 → 001)"><input v-model.number="form.digits" type="number" min="0" max="5" class="nm-input" /></Field>
            </div>
            <div v-if="form.naming" class="flex flex-wrap gap-1.5 text-xs">
                <span v-for="x in names" :key="x.port.id" class="rounded-md border border-line px-2 py-0.5">
                    <span class="nm-mono text-muted" :title="x.port.name">{{ portNum(x.port) }}</span> → {{ x.name || '(sans nom)' }}
                </span>
            </div>
        </div>

        <div class="grid gap-4 sm:grid-cols-2">
            <Field label="État du port">
                <select v-model="form.admin" class="nm-input">
                    <option value="">{{ UNCHANGED }}</option>
                    <option value="up">Activé</option>
                    <option value="down">Désactivé</option>
                </select>
            </Field>
            <Field v-if="macAuthCapable" label="Authentification MAC (RADIUS)">
                <select v-model="form.mac_auth" class="nm-input">
                    <option value="">{{ UNCHANGED }}</option>
                    <option value="on">Activée</option>
                    <option v-if="multiCapable" value="multi">Activée, multi-VLAN</option>
                    <option value="off">Désactivée</option>
                </select>
            </Field>
        </div>

        <div v-if="vlanCapable" class="space-y-3">
            <TrunkClone :device="device" :exclude="ports.map((p) => p.id)" :vlans="vlans" @pick="cloneTrunk" />
            <p v-if="cloned" class="text-xs text-muted">
                Configuration copiée depuis <b class="text-fg">{{ cloned.source }}</b> : natif {{ cloned.pvid }}, VLAN {{ cloned.tagged_vlans.join(', ') || '—' }}.
                Prévisualisez pour vérifier les commandes avant d'appliquer.
                <span v-if="cloned.missing.length" class="block text-warn">VLAN inconnus de netManager pour cet équipement : {{ cloned.missing.join(', ') }}. Ils ne sont pas cochables ci-dessous ; vérifiez la prévisualisation.</span>
            </p>
            <Field label="VLAN">
                <select v-model="form.mode" class="nm-input">
                    <option value="">{{ UNCHANGED }}</option>
                    <option value="access">Accès (non taggé)</option>
                    <option value="trunk">Trunk</option>
                </select>
            </Field>
            <template v-if="form.mode">
                <Field :label="form.mode === 'trunk' ? 'VLAN natif (PVID)' : 'VLAN'">
                    <select v-model.number="form.pvid" class="nm-input">
                        <option v-for="v in vlans" :key="v.vid" :value="v.vid">{{ v.vid }} — {{ v.name }}</option>
                    </select>
                </Field>
                <div v-if="form.mode === 'trunk'">
                    <div class="nm-label">{{ device.facts?.trunk_permit_list ? 'VLAN autorisés (port trunk permit vlan)' : 'VLAN taggés' }}</div>
                    <div class="flex flex-wrap gap-1.5">
                        <button v-for="v in vlans" :key="v.vid" type="button"
                            :class="['rounded-full border px-2.5 py-1 text-xs transition', form.tagged_vlans.includes(v.vid) ? 'border-primary bg-primary-soft text-primary' : 'border-line text-muted hover:text-fg']"
                            @click="toggleVlan(v.vid)">{{ v.vid }} · {{ v.name }}</button>
                    </div>
                    <p v-if="device.facts?.trunk_permit_list && form.pvid && !form.tagged_vlans.includes(Number(form.pvid))" class="mt-2 text-xs text-warn">
                        Le VLAN {{ form.pvid }} (PVID) n'est pas coché : il ne sera pas autorisé et les trames non taggées seront rejetées.
                    </p>
                </div>
            </template>
        </div>

        <div v-if="poePorts.length" class="space-y-3">
            <div class="nm-label flex items-center gap-1"><Zap class="size-3.5 text-warn" /> PoE
                <span v-if="poePorts.length < ports.length" class="normal-case">({{ poePorts.length }} port(s) PoE sur {{ ports.length }})</span>
            </div>
            <div class="grid gap-4 sm:grid-cols-3">
                <Field label="Alimentation">
                    <select v-model="form.poe_mode" class="nm-input">
                        <option value="">{{ UNCHANGED }}</option>
                        <option value="auto-on">Automatique</option>
                        <option value="forced-on">Forcé</option>
                        <option value="off">Désactivé</option>
                    </select>
                </Field>
                <Field v-if="poeOptions.includes('priority')" label="Priorité">
                    <select v-model="form.poe_priority" class="nm-input">
                        <option value="">{{ UNCHANGED }}</option>
                        <option value="low">Basse</option>
                        <option value="high">Haute</option>
                        <option value="critical">Critique</option>
                    </select>
                </Field>
                <Field v-if="poeOptions.includes('max_power')" label="Puissance max. (W)">
                    <input v-model.number="form.poe_max_w" type="number" step="0.1" :min="poeMaxRange[0]" :max="poeMaxRange[1]"
                        placeholder="Inchangée" class="nm-input" />
                </Field>
            </div>
        </div>

        <div class="space-y-3 border-t border-line pt-4">
            <p v-if="uplinks.length" class="text-xs text-primary">
                Sélection avec {{ uplinks.length }} port(s) montant(s) : {{ uplinks.map((p) => portNum(p)).join(', ') }}.
            </p>
            <div v-if="flow.state.value === 'error'" class="space-y-2 rounded-lg bg-bad/10 p-3 text-sm text-bad">
                <div class="flex gap-2"><AlertTriangle class="mt-0.5 size-4 shrink-0" />{{ flow.error.value }}</div>
                <label v-if="flow.needsForce.value" class="flex items-center gap-2 text-fg">
                    <input v-model="form.force" type="checkbox" class="accent-[var(--nm-primary)]" />
                    Je confirme la modification des ports montants, puis « {{ flow.label.value }} » à nouveau
                </label>
            </div>
            <p v-if="skipped.length" class="text-xs text-warn">
                Authentification MAC ignorée sur les ports en trunk : {{ skipped.join(', ') }}.
            </p>
            <ChangeList v-if="flow.state.value === 'preview' && flow.changes.value.length" :changes="flow.changes.value" />
            <p v-if="flow.state.value === 'preview' && !flow.changes.value.length" class="flex items-center gap-2 text-sm text-ok">
                <CheckCircle2 class="size-4" /> Les ports sont déjà dans cet état.
            </p>
            <div class="flex justify-end gap-2">
                <Button v-if="flow.state.value !== 'preview'" variant="primary" :icon="Eye" :disabled="!dirty"
                    :loading="flow.state.value === 'previewing'" @click="preview">{{ flow.label.value }}</Button>
                <template v-else>
                    <Button @click="flow.reset()">Modifier</Button>
                    <Button variant="primary" :disabled="!flow.changes.value.length" :loading="flow.state.value === 'applying'" @click="flow.apply()">
                        Appliquer à {{ ports.length }} port(s)
                    </Button>
                </template>
            </div>
        </div>
    </div>
</template>
