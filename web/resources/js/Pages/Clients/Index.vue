<script setup>
import { computed, reactive, ref } from 'vue';
import { Head, Link, router, usePage } from '@inertiajs/vue3';
import { AlertTriangle, Ban, Cable, CheckCircle2, Clock, Eye, HelpCircle, Laptop, Loader2, Power, Search, ShieldCheck, ShieldOff, Trash2, Wifi } from 'lucide-vue-next';
import Modal from '../../Components/ui/Modal.vue';
import Button from '../../Components/ui/Button.vue';
import ChangeList from '../../Components/ChangeList.vue';
import ClientDrawer from '../../Components/ClientDrawer.vue';
import PortHistoryModal from '../../Components/PortHistoryModal.vue';
import Sparkline from '../../Components/ui/Sparkline.vue';
import { errorMessage, http, pollJob } from '../../lib/api';
import { toastError, toastSuccess } from '../../lib/toasts';
import { useJobFlow } from '../../lib/useJobFlow';
import Card from '../../Components/ui/Card.vue';
import Tabs from '../../Components/ui/Tabs.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import Toggle from '../../Components/ui/Toggle.vue';
import OrderReset from '../../Components/ui/OrderReset.vue';
import SortTh from '../../Components/ui/SortTh.vue';
import SectionRow from '../../Components/ui/SectionRow.vue';
import { useCollapse } from '../../lib/useCollapse';
import { useSort } from '../../lib/useSort';
import { ago, bps, clientPort, clientPortTitle, portNum } from '../../lib/format';
import { useAutoRefresh } from '../../lib/useAutoRefresh';

const props = defineProps({ clients: Array, firewalls: { type: Array, default: () => [] }, groups: { type: Array, default: () => [] } });
const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const tab = ref('all');
const q = ref('');
const onlineOnly = ref(true);
useAutoRefresh(['clients', 'firewalls'], { ms: 10000, paused: () => !!selectedId.value || !!portHistory.value });

// ------------------------------------------------------------ actions sur un client
const selectedId = ref(null);
const portHistory = ref(null); // historique du port d'un client filaire (clic sur le mini-graphique)
const detailId = ref(null); // fiche détail (clic sur la ligne, tous les rôles) ; les actions s'ouvrent depuis la fiche
const sel = computed(() => props.clients.find((c) => c.id === selectedId.value) || null);
const displayName = (c) => c.alias || c.known?.name || c.hostname || 'Inconnu';
const block = reactive({ device: null, action: 'drop', input: true, busy: false });
const portForce = ref(false);
const portFlow = useJobFlow({ forceable: true, successMessage: 'Port modifié.', reloadOnly: ['clients'] });
function openClient(c) {
    if (!canOperate.value) return;
    selectedId.value = c.id;
    // routeur proposé : le premier où le client n'est pas encore bloqué
    const blocked = new Set((c.blocks || []).map((b) => b.device_id));
    block.device = (props.firewalls.find((f) => !blocked.has(f.id)) || props.firewalls[0])?.id ?? null;
    portForce.value = false;
    portFlow.reset();
}
function previewPort(up) {
    const c = sel.value;
    portFlow.preview((dry, forced) => http.put(`/devices/${c.device_id}/interfaces/${c.port.id}`, { admin_up: up, force: portForce.value || forced, dry_run: dry }));
}
function unauthorize(c) {
    if (confirm(`Retirer l'autorisation de « ${c.known.name} » (${c.mac}) ?`)) router.delete(`/access/endpoints/${c.known.id}`, { preserveScroll: true });
}
// blocage / déblocage : la règle est créée puis poussée aussitôt sur le routeur (sauvegarde et annulation
// automatique côté moteur) ; la tâche est suivie jusqu'au bout, la liste se met à jour à la fin
const pushing = ref({}); // device_id → true pendant l'application
const reloadClients = () => router.reload({ only: ['clients', 'firewalls'], preserveScroll: true });
async function pushFirewall(request, deviceId) {
    block.busy = true;
    try {
        const { data } = await request();
        pushing.value = { ...pushing.value, [deviceId]: true };
        reloadClients();
        toastSuccess(data.message + (data.other_pending ? ' Les autres modifications en attente du pare-feu partent aussi.' : ''));
        const job = await pollJob(data.job.id, { timeout: 300000 });
        if (job.status === 'failed') throw new Error(job.error || 'Application du pare-feu en échec');
        toastSuccess(job.result?.message || 'Pare-feu appliqué.');
    } catch (e) {
        toastError(errorMessage(e));
    } finally {
        block.busy = false;
        const { [deviceId]: _, ...rest } = pushing.value;
        pushing.value = rest;
        reloadClients();
    }
}
function blockClient(c) {
    pushFirewall(() => http.post(`/firewall/${block.device}/block-client`, { client_id: c.id, action: block.action, input: block.input }), block.device);
}
const blockedOn = (c) => new Set((c?.blocks || []).map((b) => b.device_id));
const blockTitle = (c) => (c.blocks || []).map((b) => `${b.device}${b.applied ? '' : ' (à appliquer)'}${b.enabled ? '' : ' (désactivée)'}`).join(', ');
const chainLabel = (b) => b.chains.map((ch) => (ch === 'input' ? 'accès au routeur' : 'trafic traversant')).join(' + ');
const fwLink = (b) => `/firewall?device=${b.device_id}&tab=rules&highlight=${b.rules.join(',')}`;
function unblock(c, b) {
    if (!confirm(`Supprimer le blocage de « ${displayName(c)} » sur ${b.device} ? La règle est retirée du routeur immédiatement.`)) return;
    pushFirewall(() => http.delete(`/firewall/${b.device_id}/block-client/${c.id}`), b.device_id);
}
const isApplying = (b) => b.applying || !!pushing.value[b.device_id];
const blockState = (b) => (isApplying(b) ? 'applying' : !b.enabled ? 'disabled' : b.applied ? 'applied' : 'pending');
function forget(c) {
    if (confirm(`Retirer « ${displayName(c)} » de la liste ? Il réapparaîtra s'il est revu sur le réseau.`)) {
        router.delete(`/clients/${c.id}`, { preserveScroll: true, onSuccess: () => (selectedId.value = null) });
    }
}

const base = computed(() => props.clients.filter((c) => !onlineOnly.value || c.online));
const tabs = computed(() => [
    { key: 'all', label: 'Tous', count: base.value.length },
    { key: 'wifi', label: 'Wifi', count: base.value.filter((c) => c.connection === 'wifi').length },
    { key: 'wired', label: 'Filaires', count: base.value.filter((c) => c.connection === 'wired').length },
]);
// filtre par groupe (même approche que la page Authentification réseau) : '' tous, id d'un groupe,
// 'none' déclaré sans groupe, 'unknown' non déclaré
const grp = ref('');
const groupOf = (id) => props.groups.find((g) => g.id === id);
const inGroup = (c) => grp.value === ''
    || (grp.value === 'unknown' ? !c.known : grp.value === 'none' ? c.known && !groupOf(c.known.group_id) : c.known?.group_id === Number(grp.value));
const list = computed(() => {
    const s = q.value.trim().toLowerCase();
    return base.value.filter((c) =>
        (tab.value === 'all' || c.connection === tab.value) && inGroup(c) &&
        (!s || [c.hostname, c.alias, c.known?.name, c.known?.group, c.ip, c.mac, c.ssid, c.device?.name].some((v) => v && String(v).toLowerCase().includes(s))));
});
const sort = useSort(list, 'clients', {
    name: (c) => c.alias || c.known?.name || c.hostname,
    place: (c) => [c.device?.name, c.connection === 'wifi' ? c.ssid : c.interface_name].filter(Boolean).join(' · '),
    seen: (c) => (c.online ? Number.MAX_SAFE_INTEGER : Date.parse(c.last_seen_at) || null),
    // filaire : débit mesuré sur le port ; wifi : débit de la liaison radio (« 866.6Mbps… »)
    tx_rate: (c) => (c.traffic ? (c.traffic.down || 0) + (c.traffic.up || 0) : (parseFloat(c.tx_rate) || 0) * 1e6) || null,
}, { reorder: true });
// « Tous les groupes » : une section par groupe (ordre alphabétique), puis « Sans groupe » et « Non déclarés » ;
// clients par nom dans chaque section, sauf si une colonne de tri est choisie ou un ordre manuel enregistré
const nameCollator = new Intl.Collator('fr', { numeric: true, sensitivity: 'base' });
const grouped = computed(() => grp.value === '');
const fold = useCollapse('clients', { expandWhen: () => q.value.trim() });
const sections = computed(() => {
    if (!grouped.value) return [{ key: 'all', rows: sort.rows.value }];
    const k = sort.key.value;
    const rows = !k && !sort.manual.value ? [...list.value].sort((a, b) => nameCollator.compare(displayName(a), displayName(b))) : sort.rows.value;
    const out = [...props.groups].sort((a, b) => nameCollator.compare(a.name, b.name))
        .map((g) => ({ key: g.id, label: g.name, color: g.color, rows: rows.filter((c) => c.known?.group_id === g.id) }));
    out.push({ key: 'none', label: 'Sans groupe', color: '#94a3b8', rows: rows.filter((c) => c.known && !groupOf(c.known.group_id)) });
    out.push({ key: 'unknown', label: 'Non déclarés', color: null, rows: rows.filter((c) => !c.known) });
    return out.filter((x) => x.rows.length);
});
const icons = { wifi: Wifi, wired: Cable, unknown: HelpCircle };

// infobulle du débit d'un client filaire : mesure du port du switch, partagée s'il y a plusieurs clients sur le port
function trafficTitle(c) {
    const t = c.traffic;
    const shared = t.shared ? ` — port partagé avec ${t.shared} autre${t.shared > 1 ? 's' : ''} client${t.shared > 1 ? 's' : ''}` : '';
    return `Mesuré sur le port ${c.port.name} de ${c.device?.name || 'switch'}${shared}\nReçu ↓ ${bps(t.down)} (sortant du port) · envoyé ↑ ${bps(t.up)} (entrant)\nDernière heure, tranches de 2 min — clic : historique du port`;
}
function signalTone(s) {
    if (!s) return 'text-muted';
    return s >= -60 ? 'text-ok' : s >= -72 ? 'text-warn' : 'text-bad';
}
</script>

<template>
    <Head title="Clients" />
    <Card flush>
        <div class="flex flex-wrap items-center gap-3 px-4 pt-2">
            <Tabs v-model="tab" class="flex-1" :tabs="tabs" />
        </div>
        <div class="flex flex-wrap items-center gap-2 p-3">
            <div class="relative">
                <Search class="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted" />
                <input v-model="q" class="nm-input w-72 pl-8" placeholder="Nom, IP, MAC, SSID, équipement…" />
            </div>
            <select v-model="grp" class="nm-input w-auto">
                <option value="">Tous les groupes</option>
                <option v-for="g in groups" :key="g.id" :value="String(g.id)">{{ g.name }}</option>
                <option value="none">Sans groupe</option>
                <option value="unknown">Non déclarés</option>
            </select>
            <div class="flex-1" />
            <Toggle v-model="onlineOnly" label="En ligne uniquement" />
        </div>
        <div class="overflow-x-auto">
            <table v-if="list.length" class="nm-table">
                <OrderReset :sort="sort" />
                <thead><tr>
                    <SortTh :sort="sort" k="name">Client</SortTh><SortTh :sort="sort" k="ip">Adresse IP</SortTh>
                    <SortTh :sort="sort" k="mac">MAC</SortTh><SortTh :sort="sort" k="place">Connecté à</SortTh>
                    <SortTh :sort="sort" k="vlan">VLAN</SortTh><SortTh :sort="sort" k="signal">Signal</SortTh>
                    <SortTh :sort="sort" k="tx_rate">Débit</SortTh><SortTh :sort="sort" k="seen">Vu</SortTh><th />
                </tr></thead>
                <tbody v-for="sec in sections" :key="sec.key">
                    <SectionRow v-if="grouped" :colspan="9" :label="sec.label" :count="sec.rows.length" :color="sec.color"
                        :collapsed="fold.isCollapsed(sec.key)" @toggle="fold.toggle(sec.key)" @toggle-all="fold.toggleAll(sections.map((x) => x.key))">
                        <template v-if="!sec.color" #icon><HelpCircle class="size-3 text-muted" /></template>
                    </SectionRow>
                    <tr v-for="c in (grouped && fold.isCollapsed(sec.key) ? [] : sec.rows)" :key="c.id" v-bind="sort.dragRow(c)" :class="[!c.online && 'opacity-55', 'clickable']" title="Fiche détail" @click="detailId = c.id">
                        <td :style="c.known ? { boxShadow: `inset 3px 0 0 ${c.known.color || 'var(--color-primary)'}` } : null">
                            <div class="flex items-center gap-2.5">
                                <component :is="icons[c.connection] || Laptop" class="size-4 text-muted" />
                                <span class="font-medium">{{ displayName(c) }}</span>
                                <span v-if="c.blocks?.length" :title="`Bloqué par le pare-feu : ${blockTitle(c)}`"
                                    :class="['inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium', c.blocks.every((b) => blockState(b) === 'applied') ? 'bg-bad/15 text-bad' : 'bg-warn/15 text-warn']">
                                    <Loader2 v-if="c.blocks.some(isApplying)" class="size-3 animate-spin" /><Ban v-else class="size-3" />
                                    {{ c.blocks.some(isApplying) ? 'Blocage en cours' : c.blocks.every((b) => blockState(b) === 'applied') ? 'Bloqué' : 'Blocage à appliquer' }}
                                </span>
                                <span v-if="c.known?.group && !grouped" class="inline-flex items-center gap-1 text-xs text-muted">
                                    <span class="size-2 rounded-full" :style="{ background: c.known.color }" />{{ c.known.group }}
                                </span>
                            </div>
                        </td>
                        <td class="nm-mono">
                            <span v-if="c.ip_mismatch" class="text-warn"
                                  :title="`Adresse hors du sous-réseau du VLAN ${c.ip_mismatch.vlan} (${c.ip_mismatch.subnet}) : sans doute une ancienne adresse, corrigée à la prochaine collecte du routeur`">
                                {{ c.ip }} ⚠
                            </span>
                            <template v-else>{{ c.ip || '—' }}</template>
                        </td>
                        <td class="nm-mono">{{ c.mac }}</td>
                        <td @click.stop>
                            <Link v-if="c.device" :href="`/devices/${c.device.id}`" class="hover:text-primary">{{ c.device.name }}</Link>
                            <span class="text-muted" :title="clientPortTitle(c)"> · {{ clientPort(c) }}</span>
                            <span v-if="c.via_uplink" class="block text-xs text-muted"
                                title="Vu sur un port montant : le client est derrière un équipement non adopté (emplacement approximatif)">
                                derrière {{ c.behind || 'un équipement non géré' }}
                            </span>
                        </td>
                        <td>{{ c.vlan || '—' }}</td>
                        <td v-if="c.traffic" @click.stop>
                            <button type="button" class="rounded hover:bg-hover" :title="trafficTitle(c)" @click="portHistory = c.port.id">
                                <Sparkline :points="c.traffic.history" />
                            </button>
                        </td>
                        <td v-else :class="signalTone(c.signal)">{{ c.signal ? c.signal + ' dBm' : '—' }}</td>
                        <td v-if="c.traffic" class="whitespace-nowrap text-xs" :title="trafficTitle(c)">
                            <span class="text-traffic-out">↓ {{ bps(c.traffic.down) }}</span>
                            <span class="block text-traffic-in">↑ {{ bps(c.traffic.up) }}</span>
                        </td>
                        <td v-else class="text-xs text-muted">{{ c.tx_rate || '—' }}</td>
                        <td class="text-xs text-muted">{{ c.online ? 'En ligne' : ago(c.last_seen_at) }}</td>
                        <td class="text-right" @click.stop>
                            <span v-if="c.known" class="inline-flex items-center gap-1 text-xs text-ok"><ShieldCheck class="size-3.5" />Autorisé</span>
                            <Link v-else :href="`/access?tab=devices&mac=${encodeURIComponent(c.mac)}&name=${encodeURIComponent(c.alias || c.hostname || '')}`"
                                class="text-xs text-primary hover:underline">Autoriser</Link>
                        </td>
                    </tr>
                </tbody>
            </table>
            <EmptyState v-else :icon="Laptop" title="Aucun client" text="Les clients sont relevés dans les tables MAC, ARP, DHCP et CAPsMAN à chaque collecte." />
        </div>
    </Card>

    <Modal :open="!!sel" :title="sel ? displayName(sel) : ''" width="max-w-xl" @close="selectedId = null">
        <div v-if="sel" class="space-y-5 text-sm">
            <p class="text-muted">
                <span class="nm-mono">{{ sel.mac }}</span><span v-if="sel.ip"> · <span class="nm-mono">{{ sel.ip }}</span></span>
                <span v-if="sel.device"> · {{ sel.device.name }} · <span :title="clientPortTitle(sel)">{{ clientPort(sel) }}</span></span>
            </p>

            <!-- Authentification réseau -->
            <section class="space-y-2">
                <div class="nm-label">Authentification réseau (RADIUS)</div>
                <div v-if="sel.known" class="flex flex-wrap items-center gap-2">
                    <span class="inline-flex items-center gap-1.5"><ShieldCheck class="size-4 text-ok" />Autorisé sous « {{ sel.known.name }} »</span>
                    <span v-if="sel.known.group" class="inline-flex items-center gap-1 text-xs text-muted">
                        <span class="size-2 rounded-full" :style="{ background: sel.known.color }" />{{ sel.known.group }}
                    </span>
                    <div class="flex-1" />
                    <Link href="/access?tab=devices"><Button size="sm">Gérer</Button></Link>
                    <Button size="sm" variant="danger" :icon="Trash2" @click="unauthorize(sel)">Retirer l'autorisation</Button>
                </div>
                <div v-else class="flex items-center gap-2">
                    <span class="flex-1 text-muted">Ce device n'est pas déclaré.</span>
                    <Link :href="`/access?tab=devices&mac=${encodeURIComponent(sel.mac)}&name=${encodeURIComponent(sel.alias || sel.hostname || '')}`">
                        <Button size="sm" variant="primary" :icon="ShieldCheck">Autoriser</Button>
                    </Link>
                </div>
            </section>

            <!-- Port -->
            <section class="space-y-2 border-t border-line pt-4">
                <div class="nm-label">Port</div>
                <template v-if="sel.port">
                    <div class="flex flex-wrap items-center gap-2">
                        <Cable class="size-4 text-muted" />
                        <span>Port <b :title="sel.port.name">{{ portNum(sel.port) }}</b> de {{ sel.device.name }}</span>
                        <span class="text-xs text-muted">· {{ !sel.port.admin_up ? 'désactivé' : sel.port.oper_up ? 'connecté' : 'déconnecté' }}</span>
                        <span v-if="sel.port.is_uplink" class="inline-flex items-center gap-0.5 rounded-full bg-warn/15 px-1.5 text-[11px] text-warn"
                            title="Port montant : d'autres équipements peuvent être coupés en même temps"><AlertTriangle class="size-3" />Montant</span>
                        <div class="flex-1" />
                        <Button v-if="portFlow.state.value !== 'preview'" size="sm" :icon="sel.port.admin_up ? Power : Eye"
                            :variant="sel.port.admin_up ? 'danger' : 'primary'" :loading="portFlow.state.value === 'previewing'"
                            @click="previewPort(!sel.port.admin_up)">
                            {{ sel.port.admin_up ? 'Couper le port' : 'Réactiver le port' }}
                        </Button>
                    </div>
                    <div v-if="portFlow.state.value === 'error'" class="space-y-2 rounded-lg bg-bad/10 p-3 text-bad">
                        <div class="flex gap-2"><AlertTriangle class="mt-0.5 size-4 shrink-0" />{{ portFlow.error.value }}</div>
                        <label v-if="portFlow.needsForce.value" class="flex items-center gap-2 text-fg">
                            <input v-model="portForce" type="checkbox" class="accent-[var(--nm-primary)]" />Je confirme la modification de ce port montant
                        </label>
                    </div>
                    <template v-if="portFlow.state.value === 'preview'">
                        <ChangeList v-if="portFlow.changes.value.length" :changes="portFlow.changes.value" />
                        <p v-else class="flex items-center gap-2 text-ok"><CheckCircle2 class="size-4" />Le port est déjà dans cet état.</p>
                        <div class="flex justify-end gap-2">
                            <Button size="sm" @click="portFlow.reset()">Annuler</Button>
                            <Button size="sm" variant="primary" :disabled="!portFlow.changes.value.length"
                                :loading="portFlow.state.value === 'applying'" @click="portFlow.apply()">Appliquer</Button>
                        </div>
                    </template>
                </template>
                <p v-else-if="sel.connection === 'wifi'" class="text-muted">Client wifi : pas de port filaire à couper.</p>
                <p v-else-if="sel.via_uplink" class="text-muted">
                    Emplacement approximatif (derrière {{ sel.behind || 'un équipement non géré' }}) : le port exact n'est pas connu,
                    couper le port montant couperait aussi les autres appareils.
                </p>
                <p v-else class="text-muted">Port inconnu ou équipement non géré par netManager.</p>
            </section>

            <!-- Pare-feu -->
            <section class="space-y-2 border-t border-line pt-4">
                <div class="nm-label">Pare-feu</div>
                <div v-for="b in sel.blocks || []" :key="b.device_id"
                    :class="['flex flex-wrap items-center gap-2 rounded-lg p-3', blockState(b) === 'applied' ? 'bg-bad/10' : 'bg-warn/10']">
                    <Loader2 v-if="isApplying(b)" class="size-4 shrink-0 animate-spin text-warn" />
                    <Ban v-else :class="['size-4 shrink-0', blockState(b) === 'applied' ? 'text-bad' : 'text-warn']" />
                    <div class="min-w-0 flex-1">
                        <div class="font-medium">Bloqué sur {{ b.device }} <span class="font-normal text-muted">— {{ chainLabel(b) }}</span></div>
                        <div class="flex items-center gap-1 text-xs" :class="blockState(b) === 'applied' ? 'text-muted' : 'text-warn'">
                            <template v-if="blockState(b) === 'applying'">Application sur le routeur en cours…</template>
                            <template v-else-if="blockState(b) === 'disabled'">Règle désactivée</template>
                            <template v-else-if="blockState(b) === 'applied'">Appliqué sur le routeur</template>
                            <template v-else><Clock class="size-3" /> Pas encore appliqué (échec de l'application ?) — réessayer depuis le pare-feu</template>
                            · <Link :href="fwLink(b)" class="text-primary hover:underline">voir dans le pare-feu</Link>
                        </div>
                    </div>
                    <Button size="sm" :icon="ShieldOff" :loading="block.busy" :disabled="isApplying(b)" @click="unblock(sel, b)">Supprimer le blocage</Button>
                </div>
                <p v-if="!sel.ip" class="text-muted">Adresse IP inconnue : impossible de créer une règle.</p>
                <p v-else-if="!firewalls.length" class="text-muted">Aucun routeur avec pare-feu géré.</p>
                <template v-else-if="firewalls.some((f) => !blockedOn(sel).has(f.id))">
                    <div class="flex flex-wrap items-center gap-2">
                        <span>Bloquer <span class="nm-mono">{{ sel.ip }}</span> sur</span>
                        <select v-model="block.device" class="nm-input w-auto">
                            <option v-for="f in firewalls" :key="f.id" :value="f.id" :disabled="blockedOn(sel).has(f.id)">{{ f.name }}{{ blockedOn(sel).has(f.id) ? ' (déjà bloqué)' : '' }}</option>
                        </select>
                        <select v-model="block.action" class="nm-input w-auto">
                            <option value="drop">Ignorer (drop)</option>
                            <option value="reject">Rejeter (reject)</option>
                        </select>
                    </div>
                    <label class="flex items-center gap-2">
                        <input v-model="block.input" type="checkbox" class="accent-[var(--nm-primary)]" />
                        Bloquer aussi l'accès au routeur lui-même (DNS, administration…)
                    </label>
                    <div class="flex items-center justify-end gap-2">
                        <span v-if="firewalls.find((f) => f.id === block.device)?.pending" class="inline-flex items-center gap-0.5 rounded-full bg-warn/15 px-1.5 text-[11px] text-warn"
                            :title="`D'autres modifications du pare-feu de ${firewalls.find((f) => f.id === block.device)?.name} sont en attente : elles seront appliquées en même temps que ce blocage.`">
                            <AlertTriangle class="size-3" />modifications en attente</span>
                        <Link :href="`/firewall?device=${block.device}&tab=rules`" class="text-xs text-primary hover:underline"
                            title="Règle ajoutée en tête des règles netManager et appliquée aussitôt sur le routeur (règles sauvegardées avant, annulation en cas d'erreur). Elle vise l'adresse IP : réservez-la (bail DHCP statique).">Règles du pare-feu</Link>
                        <Button size="sm" variant="danger" :icon="Ban" :loading="block.busy" :disabled="!block.device || blockedOn(sel).has(block.device)" @click="blockClient(sel)">
                            Bloquer maintenant
                        </Button>
                    </div>
                </template>
            </section>
        </div>
        <template v-if="sel" #footer>
            <Button variant="ghost" :icon="Trash2" @click="forget(sel)">Retirer de la liste</Button>
            <div class="flex-1" />
            <Button @click="selectedId = null">Fermer</Button>
        </template>
    </Modal>
    <ClientDrawer :client-key="detailId" @close="detailId = null">
        <template v-if="canOperate" #footer>
            <Button variant="primary" :icon="Power" :disabled="!props.clients.some((x) => x.id === detailId)"
                @click="() => { const c = props.clients.find((x) => x.id === detailId); detailId = null; if (c) openClient(c); }">
                Actions (blocage, port, accès…)
            </Button>
        </template>
    </ClientDrawer>
    <PortHistoryModal :interface-id="portHistory" readonly @close="portHistory = null" />
</template>
