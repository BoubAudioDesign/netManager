<script setup>
import { computed, ref, watch } from 'vue';
import { Head, router, useForm, usePage } from '@inertiajs/vue3';
import { Clock, Lock, Plus, QrCode, Router, Shield, ShieldBan, ShieldCheck, Trash2, Unlock, Wifi, WifiOff } from 'lucide-vue-next';
import SectionRow from '../../Components/ui/SectionRow.vue';
import WifiAccessList from '../../Components/WifiAccessList.vue';
import { useCollapse } from '../../lib/useCollapse';
import Card from '../../Components/ui/Card.vue';
import Button from '../../Components/ui/Button.vue';
import Badge from '../../Components/ui/Badge.vue';
import Modal from '../../Components/ui/Modal.vue';
import Field from '../../Components/ui/Field.vue';
import Toggle from '../../Components/ui/Toggle.vue';
import StatusDot from '../../Components/ui/StatusDot.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import OrderReset from '../../Components/ui/OrderReset.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import { useSort } from '../../lib/useSort';
import DeviceDrawer from '../../Components/DeviceDrawer.vue';
import WifiQr from '../../Components/WifiQr.vue';
import { ago, dateTime, isoToLocal, localToIso } from '../../lib/format';
import { http } from '../../lib/api';
import { runJob } from '../../lib/useJobFlow';
import { useAutoRefresh } from '../../lib/useAutoRefresh';

const props = defineProps({
    networks: Array, aps: Array, controllers: Array, vlans: Array,
    accessRules: { type: Object, default: () => ({}) }, macChoices: { type: Array, default: () => [] },
});
const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const qrNetwork = ref(null); // réseau dont on affiche le QR code de connexion
const netSort = useSort(() => props.networks, 'wifi-networks', {
    validity: (n) => (n.is_temporary ? n.starts_at : null), acl: (n) => aclOf(n).count,
}, { reorder: true });

// SSID regroupés par routeur contrôleur (sections repliables, état mémorisé dans le navigateur)
const nameCollator = new Intl.Collator('fr', { numeric: true, sensitivity: 'base' });
const fold = useCollapse('wifi-networks');
const sections = computed(() => {
    const out = new Map();
    for (const n of netSort.rows.value) {
        const key = n.controller_device_id ?? 'none';
        if (!out.has(key)) out.set(key, { key, controller: n.controller, label: n.controller?.name || 'Sans contrôleur', rows: [] });
        out.get(key).rows.push(n);
    }
    return [...out.values()].sort((a, b) => nameCollator.compare(a.label, b.label));
});

// liste d'accès d'un SSID (image de la liste CAPsMAN du contrôleur) : liste blanche, liste noire ou aucune
function aclOf(n) {
    const rules = (props.accessRules[n.controller_device_id] || []).filter((r) => r.ssid === n.ssid && !r.conditions && !r.expiry);
    const macs = rules.filter((r) => r.mac);
    const allow = rules.some((r) => !r.mac && r.action === 'reject') || macs.some((r) => r.action === 'accept');
    return { mode: allow ? 'allow' : macs.length ? 'deny' : 'none', count: macs.filter((r) => !r.disabled).length };
}
const commonCount = (ctrlId) => (props.accessRules[ctrlId] || []).filter((r) => r.ssid === null && r.mac && !r.conditions).length;
const isCapsman = (ctrlId) => !!props.controllers.find((c) => String(c.id) === String(ctrlId))?.capsman;
const aclTarget = ref(null);
function openAcl(controller, ssid) {
    aclTarget.value = { controller, ssid };
    if (canOperate.value && !props.macChoices.length) router.reload({ only: ['macChoices'] });
}
const apSort = useSort(() => props.aps, 'wifi-aps', {
    address: (a) => a.host || a.mac, uplink: (a) => (a.uplink ? `${a.uplink.device} · ${a.uplink.interface}` : null),
}, { reorder: true });

const STATES = {
    draft: ['gray', 'Brouillon'], scheduled: ['blue', 'Programmé'], activating: ['blue', 'Activation…'],
    active: ['green', 'Actif'], expiring: ['amber', 'Expiration…'], expired: ['gray', 'Expiré'],
    deleting: ['amber', 'Suppression…'], error: ['red', 'Erreur'],
};

const drawer = ref(null);
const adopting = ref(null);

// suivi des opérations en cours (activation, expiration, suppression…) : liste rechargée toutes les 3 s tant
// qu'un réseau est dans un état transitoire, sinon toutes les 30 s (bornes, clients)
const TRANSIENT = ['activating', 'expiring', 'deleting'];
const busyNetworks = computed(() => props.networks.some((n) => TRANSIENT.includes(n.state)));
useAutoRefresh(['networks', 'aps'], { ms: 3000, paused: () => !busyNetworks.value || showForm.value });
useAutoRefresh(['networks', 'aps', 'accessRules'], { ms: 30000, paused: () => busyNetworks.value || showForm.value || !!aclTarget.value });
const editing = ref(null);
const showForm = ref(false);
const endMode = ref('duration');
const durationH = ref(2);

const form = useForm({
    name: '', ssid: '', security: 'wpa2-psk', passphrase: '', vlan_vid: null, controller_device_id: null,
    enabled: true, hide_ssid: false, is_temporary: false, starts_at: '', ends_at: '', duration_minutes: null,
});

function openForm(net = null, temporary = false) {
    editing.value = net;
    form.clearErrors();
    const ctrl = props.controllers.find((c) => c.capsman) || props.controllers[0];
    Object.assign(form, net ? {
        name: net.name, ssid: net.ssid, security: net.security, passphrase: '', vlan_vid: net.vlan_vid,
        controller_device_id: net.controller_device_id, enabled: net.enabled, hide_ssid: net.hide_ssid,
        is_temporary: net.is_temporary, starts_at: isoToLocal(net.starts_at), ends_at: isoToLocal(net.ends_at), duration_minutes: null,
    } : {
        name: temporary ? 'Invités temporaire' : '', ssid: '', security: 'wpa2-psk', passphrase: '', vlan_vid: null,
        controller_device_id: ctrl?.id ?? null, enabled: true, hide_ssid: false, is_temporary: temporary,
        starts_at: '', ends_at: '', duration_minutes: null,
    });
    endMode.value = net?.ends_at ? 'date' : 'duration';
    showForm.value = true;
}
watch(() => form.ssid, (v, old) => { if (!editing.value && (!form.name || form.name === old)) form.name = v; });

function submit() {
    form.transform((d) => ({
        ...d,
        starts_at: d.is_temporary ? localToIso(d.starts_at) : null,
        ends_at: d.is_temporary && endMode.value === 'date' ? localToIso(d.ends_at) : null,
        duration_minutes: d.is_temporary && endMode.value === 'duration' ? Math.round(durationH.value * 60) : null,
        passphrase: d.passphrase || null,
    }));
    const opts = { preserveScroll: true, onSuccess: () => (showForm.value = false) };
    editing.value ? form.put(`/wifi/networks/${editing.value.id}`, opts) : form.post('/wifi/networks', opts);
}

function destroy(net) {
    const n = (net.group_ids || []).length;
    const what = n > 1 ? ` (ses ${n} configurations : ${net.group_names.join(', ')})` : '';
    if (confirm(`Supprimer le SSID « ${net.ssid} »${what} des bornes ?`)) router.delete(`/wifi/networks/${net.id}`, { preserveScroll: true });
}

function adopt(ap) {
    adopting.value = ap.id;
    runJob(() => http.post(`/devices/${ap.id}/adopt`), { success: `« ${ap.name} » passée en mode CAP.`, pending: () => (adopting.value = null) });
}

const durations = [[1, '1 heure'], [2, '2 heures'], [4, '4 heures'], [8, '8 heures'], [24, '1 jour'], [72, '3 jours'], [168, '1 semaine']];
</script>

<template>
    <Head title="Wifi" />
    <div class="space-y-5">
        <Card title="Réseaux wifi (SSID)" subtitle="Diffusés par les bornes via le contrôleur CAPsMAN" flush>
            <template v-if="canOperate" #actions>
                <Button :icon="Clock" @click="openForm(null, true)">SSID temporaire</Button>
                <Button variant="primary" :icon="Plus" @click="openForm()">Nouveau réseau</Button>
            </template>
            <div class="overflow-x-auto">
                <table v-if="networks.length" class="nm-table">
                    <OrderReset :sort="netSort" />
                    <thead><tr><SortTh :sort="netSort" k="ssid">SSID</SortTh><SortTh :sort="netSort" k="state">État</SortTh>
                        <SortTh :sort="netSort" k="security">Sécurité</SortTh><SortTh :sort="netSort" k="vlan_vid">VLAN</SortTh>
                        <SortTh :sort="netSort" k="validity">Validité</SortTh><SortTh :sort="netSort" k="acl">Liste d'accès</SortTh><th /></tr></thead>
                    <tbody v-for="sec in sections" :key="sec.key">
                        <SectionRow :colspan="7" :label="sec.label" :count="sec.rows.length" :collapsed="fold.isCollapsed(sec.key)"
                            @toggle="fold.toggle(sec.key)" @toggle-all="fold.toggleAll(sections.map((x) => x.key))">
                            <template #icon><Router class="size-3.5 text-muted" /></template>
                            <template v-if="isCapsman(sec.key)" #actions>
                                <button class="inline-flex items-center gap-1 text-muted hover:text-fg" title="Appareils autorisés ou refusés sur tous les SSID de ce routeur"
                                    @click="openAcl(sec.controller, null)">
                                    <Shield class="size-3.5" /> Règles communes<span v-if="commonCount(sec.key)"> ({{ commonCount(sec.key) }})</span>
                                </button>
                            </template>
                        </SectionRow>
                        <tr v-for="n in (fold.isCollapsed(sec.key) ? [] : sec.rows)" :key="n.id" v-bind="netSort.dragRow(n)" :class="canOperate && 'clickable'" @click="canOperate && openForm(n)">
                            <td>
                                <div class="flex items-center gap-2">
                                    <component :is="n.enabled ? Wifi : WifiOff" class="size-4 text-primary" />
                                    <span class="font-medium">{{ n.ssid }}</span>
                                    <Badge v-if="(n.group_ids || []).length > 1" tone="gray" :title="`Configurations CAPsMAN : ${n.group_names.join(', ')}`">
                                        {{ n.bands?.length > 1 ? n.bands.join(' + ') : `${n.group_ids.length} configurations` }}
                                    </Badge>
                                    <Badge v-else-if="n.bands?.length === 1" tone="gray" :title="`Configuration CAPsMAN : ${n.name}`">{{ n.bands[0] }}</Badge>
                                    <Badge v-if="n.is_temporary" tone="amber"><Clock class="size-3" /> temporaire</Badge>
                                </div>
                                <div v-if="n.last_error" class="mt-0.5 max-w-80 truncate text-xs text-bad" :title="n.last_error">{{ n.last_error }}</div>
                            </td>
                            <td><Badge :tone="(STATES[n.state] || STATES.draft)[0]">{{ (STATES[n.state] || STATES.draft)[1] }}</Badge></td>
                            <td><span class="inline-flex items-center gap-1"><component :is="n.security === 'open' ? Unlock : Lock" class="size-3.5 text-muted" />{{ n.security === 'open' ? 'Ouvert' : 'WPA2' }}</span></td>
                            <td>{{ n.vlan_vid || '—' }}</td>
                            <td class="text-xs">
                                <template v-if="n.is_temporary">{{ dateTime(n.starts_at) }} → {{ dateTime(n.ends_at) }}</template>
                                <span v-else class="text-muted">Permanent</span>
                            </td>
                            <td @click.stop>
                                <button v-if="isCapsman(n.controller_device_id)" class="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs hover:bg-hover"
                                    :title="canOperate ? 'Gérer la liste blanche / noire de ce SSID' : 'Voir la liste d\'accès'" @click="openAcl(n.controller, n.ssid)">
                                    <template v-if="aclOf(n).mode === 'allow'"><ShieldCheck class="size-3.5 text-ok" /> Liste blanche · {{ aclOf(n).count }}</template>
                                    <template v-else-if="aclOf(n).mode === 'deny'"><ShieldBan class="size-3.5 text-bad" /> Liste noire · {{ aclOf(n).count }}</template>
                                    <span v-else class="inline-flex items-center gap-1 text-muted"><Shield class="size-3.5" /> Aucune</span>
                                </button>
                                <span v-else class="text-muted">—</span>
                            </td>
                            <td class="text-right" @click.stop>
                                <Button v-if="canOperate" size="sm" variant="ghost" :icon="QrCode" title="QR code de connexion (image pour écran / vidéoprojecteur)" @click="qrNetwork = n" />
                                <Button v-if="canOperate" size="sm" variant="ghost" :icon="Trash2" title="Supprimer" @click="destroy(n)" />
                            </td>
                        </tr>
                    </tbody>
                </table>
                <EmptyState v-else :icon="Wifi" title="Aucun réseau wifi" text="Les SSID existants du contrôleur CAPsMAN sont importés à la première synchronisation." />
            </div>
        </Card>

        <Card title="Bornes" :subtitle="`${aps.filter((a) => a.adoption_state === 'managed').length} gérée(s) · ${aps.filter((a) => a.adoption_state === 'pending').length} en attente d'adoption`" flush>
            <div class="overflow-x-auto">
                <table v-if="aps.length" class="nm-table">
                    <OrderReset :sort="apSort" />
                    <thead><tr><SortTh :sort="apSort" k="name">Borne</SortTh><SortTh :sort="apSort" k="status">État</SortTh>
                        <SortTh :sort="apSort" k="model">Modèle</SortTh><SortTh :sort="apSort" k="address">Adresse</SortTh>
                        <SortTh :sort="apSort" k="os_version">Version</SortTh><SortTh :sort="apSort" k="uplink">Raccordement</SortTh>
                        <SortTh :sort="apSort" k="clients_count">Clients</SortTh><th /></tr></thead>
                    <tbody>
                        <tr v-for="ap in apSort.rows.value" :key="ap.id" v-bind="apSort.dragRow(ap)" class="clickable" @click="drawer = ap.id">
                            <td class="font-medium">{{ ap.name }}</td>
                            <td><StatusDot :status="ap.status" :adoption="ap.adoption_state" label /></td>
                            <td>{{ ap.model || '—' }}</td>
                            <td class="nm-mono">{{ ap.host || ap.mac || '—' }}</td>
                            <td>{{ ap.os_version || '—' }}</td>
                            <td>{{ ap.uplink ? `${ap.uplink.device} · ${ap.uplink.interface}` : '—' }}</td>
                            <td>{{ ap.clients_count }}</td>
                            <td class="text-right" @click.stop>
                                <Button v-if="canOperate && ap.adoption_state === 'pending'" size="sm" variant="primary" :loading="adopting === ap.id" @click="adopt(ap)">Adopter</Button>
                                <span v-else class="text-xs text-muted">{{ ago(ap.last_seen_at) }}</span>
                            </td>
                        </tr>
                    </tbody>
                </table>
                <EmptyState v-else :icon="Wifi" title="Aucune borne détectée"
                    text="Les bornes sont découvertes via la liste CAPsMAN du contrôleur et les voisins MNDP/LLDP. Lancez une découverte." />
            </div>
        </Card>
    </div>

    <Modal :open="showForm" :title="editing ? `Modifier « ${editing.ssid} »` : form.is_temporary ? 'Nouveau SSID temporaire' : 'Nouveau réseau wifi'" @close="showForm = false">
        <form id="wifi-form" class="grid gap-4 sm:grid-cols-2" @submit.prevent="submit">
            <Field label="SSID" :error="form.errors.ssid"><input v-model="form.ssid" class="nm-input" maxlength="32" required /></Field>
            <Field label="Nom interne" :error="form.errors.name"><input v-model="form.name" class="nm-input" required /></Field>
            <Field label="Sécurité">
                <select v-model="form.security" class="nm-input"><option value="wpa2-psk">WPA2 personnel</option><option value="open">Ouvert</option></select>
            </Field>
            <Field v-if="form.security !== 'open'" label="Clé" :error="form.errors.passphrase" :hint="editing?.has_passphrase ? 'Vide : clé inchangée' : '8 à 63 caractères'">
                <input v-model="form.passphrase" type="text" class="nm-input nm-mono" autocomplete="off" />
            </Field>
            <Field label="VLAN" :error="form.errors.vlan_vid">
                <select v-model="form.vlan_vid" class="nm-input">
                    <option :value="null">Aucun (non taggé)</option>
                    <option v-for="v in vlans" :key="v.vid" :value="v.vid">{{ v.vid }} — {{ v.name }}</option>
                </select>
            </Field>
            <Field label="Contrôleur" :error="form.errors.controller_device_id">
                <select v-model="form.controller_device_id" class="nm-input" required>
                    <option v-for="c in controllers" :key="c.id" :value="c.id">{{ c.name }}{{ c.capsman ? '' : ' (CAPsMAN inactif)' }}</option>
                </select>
            </Field>
            <div class="flex flex-col gap-3 sm:col-span-2">
                <Toggle v-model="form.enabled" label="Diffusé" />
                <Toggle v-model="form.hide_ssid" label="SSID masqué" />
                <Toggle v-model="form.is_temporary" label="SSID temporaire" description="Créé et supprimé automatiquement" />
            </div>
            <template v-if="form.is_temporary">
                <Field label="Début" hint="Vide : immédiatement">
                    <input v-model="form.starts_at" type="datetime-local" class="nm-input" />
                </Field>
                <div>
                    <span class="nm-label">Fin</span>
                    <div class="mb-2 inline-flex rounded-lg border border-line p-0.5 text-xs">
                        <button type="button" :class="['rounded-md px-2.5 py-1', endMode === 'duration' ? 'bg-primary text-white' : 'text-muted']" @click="endMode = 'duration'">Durée</button>
                        <button type="button" :class="['rounded-md px-2.5 py-1', endMode === 'date' ? 'bg-primary text-white' : 'text-muted']" @click="endMode = 'date'">Date</button>
                    </div>
                    <select v-if="endMode === 'duration'" v-model.number="durationH" class="nm-input">
                        <option v-for="d in durations" :key="d[0]" :value="d[0]">{{ d[1] }}</option>
                    </select>
                    <input v-else v-model="form.ends_at" type="datetime-local" class="nm-input" />
                    <span v-if="form.errors.ends_at" class="mt-1 block text-xs text-bad">{{ form.errors.ends_at }}</span>
                </div>
                <p class="text-xs text-muted sm:col-span-2">
                    Sécurité : une tâche planifiée est aussi posée sur le routeur pour bloquer le SSID à l'échéance, même si netManager est arrêté.
                    La création provoque un court re-provisioning des bornes.
                </p>
            </template>
        </form>
        <template #footer>
            <Button @click="showForm = false">Annuler</Button>
            <Button type="submit" form="wifi-form" variant="primary" :loading="form.processing">{{ editing ? 'Enregistrer' : 'Créer' }}</Button>
        </template>
    </Modal>
    <DeviceDrawer :device-id="drawer" @close="drawer = null" />
    <WifiAccessList :target="aclTarget" :rules="aclTarget ? accessRules[aclTarget.controller.id] || [] : []" :choices="macChoices" @close="aclTarget = null" />
    <WifiQr :network="qrNetwork" @close="qrNetwork = null" />
</template>
