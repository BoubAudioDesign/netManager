<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { Link, usePage } from '@inertiajs/vue3';
import { AlertTriangle, Ban, ExternalLink, Info, Loader2, Pencil, Radar, RotateCw, ShieldPlus } from 'lucide-vue-next';
import Button from './ui/Button.vue';
import Badge from './ui/Badge.vue';
import EndpointForm from './EndpointForm.vue';
import { runJob } from '../lib/useJobFlow';
import { errorMessage, http, pollJob } from '../lib/api';
import { toastError, toastSuccess } from '../lib/toasts';
import { ago, clientPort, clientPortTitle, dateTime, portNum, speed, uptime, rosUptime } from '../lib/format';

/** Fiche détail d'un device client (identifiant ou adresse MAC) : identité, emplacement, accès, analyse réseau. */
const props = defineProps({ clientKey: { type: [Number, String], required: true } });
const emit = defineEmits(['loaded']);

const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));
const data = ref(null);
const error = ref(null);
const scanning = ref(false);

async function load() {
    const key = props.clientKey;
    try {
        const fresh = (await http.get(`/clients/${encodeURIComponent(key)}/details`)).data;
        if (key !== props.clientKey) return;
        data.value = fresh;
        error.value = null;
        emit('loaded', fresh);
        if (fresh.scan_job && !scanning.value) follow(fresh.scan_job.id);
    } catch (e) {
        error.value = e?.response?.status === 404 ? 'Device inconnu.' : errorMessage(e);
    }
}
watch(() => props.clientKey, () => { data.value = null; load(); }, { immediate: true });

// rafraîchissement léger tant que la fiche est ouverte (état en ligne, port, blocage)
const timer = setInterval(() => { if (document.visibilityState === 'visible' && !scanning.value) load(); }, 15000);
onBeforeUnmount(() => clearInterval(timer));

async function follow(jobId) {
    scanning.value = true;
    try {
        const job = await pollJob(jobId, { interval: 2000, timeout: 300000 });
        if (job.status === 'failed') throw new Error(job.error || 'Analyse en échec');
        toastSuccess(job.result?.message || 'Analyse terminée.');
    } catch (e) {
        toastError(errorMessage(e));
    } finally {
        scanning.value = false;
        load();
    }
}
async function scan() {
    try {
        const { data: res } = await http.post(`/clients/${c.value.id}/scan`);
        follow(res.job.id);
    } catch (e) {
        toastError(errorMessage(e));
    }
}

const c = computed(() => data.value?.client);
const s = computed(() => data.value?.scan);
const name = computed(() => c.value?.alias || c.value?.known?.name || c.value?.hostname || data.value?.endpoint?.name || 'Device inconnu');


const names = computed(() => {
    const out = [];
    if (c.value?.hostname) out.push(['DHCP', c.value.hostname]);
    if (s.value?.dns) out.push(['DNS', s.value.dns]);
    if (nm.value?.hostname && nm.value.hostname !== s.value?.dns) out.push(['nmap', nm.value.hostname]);
    const smbName = hostScript('smb-os-discovery').match(/Computer name:\s*(.+)/)?.[1];
    if (smbName) out.push(['SMB', smbName.trim()]);
    const rdpName = hostScript('rdp-ntlm-info').match(/DNS_Computer_Name:\s*(.+)/)?.[1];
    if (rdpName) out.push(['RDP', rdpName.trim()]);
    if (s.value?.netbios?.name) out.push(['NetBIOS', s.value.netbios.name + (s.value.netbios.workgroup ? ` (${s.value.netbios.workgroup})` : '')]);
    if (s.value?.mdns?.name) out.push(['mDNS', s.value.mdns.name]);
    if (s.value?.snmp?.name) out.push(['SNMP', s.value.snmp.name]);
    if (s.value?.upnp?.friendlyName) out.push(['UPnP', s.value.upnp.friendlyName]);
    return out;
});
const model = computed(() => {
    const u = s.value?.upnp || {};
    return s.value?.mdns?.model || [u.manufacturer, u.modelName, u.modelNumber].filter(Boolean).join(' ') || null;
});
const confidence = { high: ['green', 'fiable'], medium: ['amber', 'probable'], low: ['gray', 'indicatif'] };

// résultat nmap (objet) ; ancien format : simple booléen « nmap installé »
const nm = computed(() => (s.value?.nmap && typeof s.value.nmap === 'object' ? s.value.nmap : null));
function hostScript(id) {
    const all = [...(nm.value?.host_scripts || []), ...(s.value?.ports || []).flatMap((p) => p.scripts || [])];
    return all.find((x) => x.id === id)?.output || '';
}
const KINDS = {
    phone: 'Téléphone', computer: 'Ordinateur', printer: 'Imprimante', camera: 'Caméra', webcam: 'Caméra', media: 'Multimédia',
    'media device': 'Multimédia', voip: 'Téléphone IP', 'VoIP phone': 'Téléphone IP', 'VoIP adapter': 'Adaptateur téléphonique',
    embedded: 'Système embarqué', 'general purpose': 'Ordinateur / serveur', WAP: "Point d'accès Wi-Fi", router: 'Routeur',
    'broadband router': 'Box / routeur', switch: 'Switch', firewall: 'Pare-feu', specialized: 'Équipement spécialisé',
    'storage-misc': 'Stockage (NAS)', 'game console': 'Console de jeu', 'power-device': 'Onduleur / alimentation',
    terminal: 'Terminal', 'print server': "Serveur d'impression", PDA: 'Assistant personnel', 'security-misc': 'Sécurité',
};
const kind = computed(() => {
    const k = s.value?.os?.kind || nm.value?.os?.[0]?.type
        || (s.value?.ports || []).map((p) => p.devicetype).find(Boolean);
    return k ? KINDS[k] || k : null;
});
const dhcp = computed(() => c.value?.dhcp || null);
const portScripts = (p) => (p.scripts || []).filter((x) => !['http-title', 'http-server-header'].includes(x.id) || !p.title);
const isWeb = (p) => p.status || p.server || p.title || [80, 443, 8080, 8443, 8000, 8888, 5000, 5001, 3000, 9000].includes(p.port);
const portDetail = (p) => [[p.product, p.version].filter(Boolean).join(' '), p.extrainfo, p.server, p.title && `« ${p.title} »`,
    p.cert_cn && `certificat ${p.cert_cn}`, p.banner].filter(Boolean).join(' · ');
const authTone = { accept: 'green', reject: 'red' };
const statusLabel = { active: ['green', 'Autorisé'], disabled: ['gray', 'Désactivé'], expired: ['amber', 'Expiré'] };

// ------------------------------------------------------------ enregistrement dans Authentification réseau
const epOpen = ref(false);
const epOptions = ref(null);
async function openEndpointForm() {
    try {
        if (!epOptions.value) epOptions.value = (await http.get('/access/options')).data;
        epOpen.value = true;
    } catch (e) {
        toastError(errorMessage(e));
    }
}
// meilleur nom disponible et sa source (alias, DHCP, Windows, mDNS…)
const suggestedName = computed(() => {
    const strip = (n) => String(n).replace(/\.(local|lan|home|localdomain)\.?$/i, '').replace(/\.$/, '');
    const cands = [
        [c.value?.alias, 'alias'], [c.value?.hostname, 'nom DHCP'],
        [hostScript('smb-os-discovery').match(/Computer name:\s*(.+)/)?.[1], 'nom Windows (SMB)'],
        [hostScript('rdp-ntlm-info').match(/DNS_Computer_Name:\s*(.+)/)?.[1], 'nom Windows (RDP)'],
        [s.value?.netbios?.name, 'nom NetBIOS'], [s.value?.mdns?.name && strip(s.value.mdns.name), 'nom mDNS'],
        [s.value?.upnp?.friendlyName, 'nom UPnP'], [s.value?.snmp?.name, 'nom SNMP'],
        [s.value?.dns && strip(s.value.dns).split('.')[0], 'nom DNS'],
    ];
    const hit = cands.find(([v]) => v && String(v).trim());
    if (hit) return { value: String(hit[0]).trim(), source: hit[1] };
    const guess = [kind.value, data.value?.vendor].filter(Boolean).join(' ');
    return guess ? { value: guess, source: 'type et fabricant' } : { value: '', source: null };
});
const suggestedDescription = computed(() => {
    const os = s.value?.os && s.value.os.confidence !== 'low' ? s.value.os.name : null;
    const where = c.value?.device ? `vu sur ${c.value.device.name} ${(c.value.connection === 'wifi' ? c.value.ssid : c.value.interface_name) || ''}`.trim() : null;
    return [os, model.value, data.value?.vendor, where].filter(Boolean).join(' · ').slice(0, 255);
});
const epPreset = computed(() => ({
    mac: data.value?.mac, name: suggestedName.value.value, description: suggestedDescription.value,
    vlan_vid: c.value?.vlan || null,
}));
const epSources = computed(() => ({
    mac: 'adresse du client', ...(suggestedName.value.source ? { name: suggestedName.value.source } : {}),
    ...(suggestedDescription.value ? { description: 'analyse et emplacement' } : {}),
    ...(c.value?.vlan ? { vlan_vid: `VLAN actuel du client (${c.value.vlan})` } : {}),
}));

// vérification : écarts entre l'enregistrement et ce qui est observé sur le réseau
const checks = computed(() => {
    const e = data.value?.endpoint;
    if (!e || !c.value) return [];
    const out = [];
    if (e.effective_vlan && c.value.vlan && e.effective_vlan !== c.value.vlan) {
        out.push({ tone: 'warn', text: `VLAN attribué ${e.effective_vlan}, mais le client est vu sur le VLAN ${c.value.vlan}.`
            + (data.value.port && !data.value.port.mac_auth ? '' : ' Redémarrez son port pour appliquer.') });
    }
    if (e.status !== 'active' && c.value.online) {
        out.push({ tone: 'warn', text: `Device ${e.status === 'expired' ? 'expiré' : 'désactivé'}, mais toujours en ligne`
            + (data.value.port && !data.value.port.mac_auth ? ' (son port ne contrôle pas les MAC).' : '.') });
    }
    if (data.value.port && !data.value.port.mac_auth && c.value.connection === 'wired') {
        out.push({ tone: 'info', text: `Le port ${portNum(data.value.port)} n'utilise pas l'authentification MAC : l'enregistrement n'y a pas d'effet.` });
    }
    const sug = suggestedName.value;
    if (sug.value && sug.source !== 'type et fabricant' && sug.value.toLowerCase() !== e.name.toLowerCase()) {
        out.push({ tone: 'info', text: `Nom annoncé sur le réseau : « ${sug.value} » (${sug.source}).` });
    }
    return out;
});

// VLAN modifié d'un device connecté : redémarrage de son port proposé (la page Authentification réseau a sa propre fenêtre)
const bounce = ref([]);
watch(() => page.props.flash?.bounce, (list) => {
    if (epSaved.value && list?.length && page.component !== 'Access/Index') bounce.value = list.map((b) => ({ ...b, state: null }));
});
const epSaved = ref(false);
function onEndpointSaved() {
    epSaved.value = true;
    setTimeout(() => (epSaved.value = false), 3000);
    load();
}
async function runBounce(b) {
    b.state = 'run';
    const job = await runJob(() => http.post(`/devices/${b.device_id}/interfaces/${b.interface_id}/bounce`), {
        success: (j) => j.result?.message || `Port ${b.interface} redémarré.`, reload: false,
    });
    b.state = job ? 'ok' : 'err';
}

defineExpose({ name, reload: load });
</script>

<template>
    <div v-if="error" class="p-6 text-sm text-bad">{{ error }}</div>
    <div v-else-if="!data" class="p-6 text-sm text-muted">Chargement…</div>
    <div v-else class="space-y-5 text-sm">
        <!-- identité -->
        <section class="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <div>
                <div class="nm-label">Adresse IP</div>
                <span class="nm-mono" :class="{ 'text-warn': c?.ip_mismatch }">{{ c?.ip || '—' }}</span>
                <div v-if="c?.ip_mismatch" class="text-xs text-warn">
                    Hors du sous-réseau du VLAN {{ c.ip_mismatch.vlan }} ({{ c.ip_mismatch.subnet }}) : sans doute une ancienne adresse
                </div>
            </div>
            <div><div class="nm-label">Adresse MAC</div><span class="nm-mono">{{ data.mac }}</span></div>
            <div>
                <div class="nm-label">Fabricant</div>
                <span v-if="data.vendor">{{ data.vendor }}</span>
                <span v-else-if="data.random_mac" class="text-muted" title="Adresse administrée localement : les téléphones et ordinateurs récents en changent par réseau">MAC aléatoire (privée)</span>
                <span v-else-if="nm?.mac_vendor">{{ nm.mac_vendor }}</span>
                <span v-else class="text-muted">inconnu</span>
            </div>
            <div v-if="kind"><div class="nm-label">Type d'appareil</div>{{ kind }}</div>
            <div v-if="s?.os" class="col-span-2 sm:col-span-3">
                <div class="nm-label">Système probable</div>
                <span class="font-medium">{{ s.os.name }}</span>
                <Badge class="ml-2" :tone="confidence[s.os.confidence]?.[0]">{{ confidence[s.os.confidence]?.[1] }}</Badge>
                <span class="ml-2 text-xs text-muted">{{ s.os.reason }}</span>
            </div>
            <div v-if="model" class="col-span-2 sm:col-span-3"><div class="nm-label">Modèle annoncé</div>{{ model }}</div>
            <div v-if="s?.snmp?.descr" class="col-span-2 sm:col-span-3"><div class="nm-label">Description SNMP</div><span class="text-xs">{{ s.snmp.descr }}</span></div>
        </section>

        <section v-if="names.length">
            <div class="nm-label mb-1.5">Noms annoncés</div>
            <div class="flex flex-wrap gap-1.5">
                <span v-for="[src, n] in names" :key="src + n" class="rounded-md border border-line px-2 py-0.5 text-xs">
                    <span class="text-muted">{{ src }}</span> {{ n }}
                </span>
            </div>
        </section>

        <!-- connexion -->
        <section v-if="c">
            <div class="nm-label mb-1.5">Connexion</div>
            <div class="grid grid-cols-2 gap-3 rounded-lg border border-line p-3 sm:grid-cols-3">
                <div><div class="nm-label">État</div>
                    <Badge :tone="c.online ? 'green' : 'gray'">{{ c.online ? 'En ligne' : 'Hors ligne' }}</Badge>
                </div>
                <div><div class="nm-label">Type</div>{{ { wifi: 'Wifi', wired: 'Filaire', unknown: 'Inconnu' }[c.connection] }}</div>
                <div><div class="nm-label">Équipement</div>
                    <Link v-if="c.device" :href="`/devices/${c.device.id}`" class="text-primary hover:underline">{{ c.device.name }}</Link>
                    <span v-else>—</span>
                </div>
                <div><div class="nm-label">{{ c.connection === 'wifi' ? 'SSID' : 'Port' }}</div>
                    <span :title="clientPortTitle(c)">{{ clientPort(c) || '—' }}</span>
                    <div v-if="data.behind" class="text-xs text-muted">derrière {{ data.behind }}</div>
                    <div v-else-if="c.via_uplink" class="text-xs text-muted">derrière un port montant</div>
                </div>
                <div><div class="nm-label">VLAN</div>{{ data.vlan ? `${data.vlan.vid}${data.vlan.name ? ' · ' + data.vlan.name : ''}` : '—' }}</div>
                <div v-if="c.connection === 'wifi'"><div class="nm-label">Signal</div>{{ c.signal ? c.signal + ' dBm' : '—' }}</div>
                <div v-if="c.tx_rate || c.rx_rate"><div class="nm-label">Débit (émis / reçu)</div><span class="text-xs">{{ c.tx_rate || '—' }} / {{ c.rx_rate || '—' }}</span></div>
                <div v-if="c.uptime"><div class="nm-label">Connecté depuis</div>{{ rosUptime(c.uptime) }}</div>
                <div v-if="s?.snmp?.uptime_seconds"><div class="nm-label">Uptime (SNMP)</div>{{ uptime(s.snmp.uptime_seconds) }}</div>
                <div v-else-if="nm?.uptime_seconds" :title="nm.lastboot ? 'Démarré le ' + nm.lastboot : ''">
                    <div class="nm-label">Uptime estimé (nmap)</div>{{ uptime(nm.uptime_seconds) }}
                    <span class="text-xs text-muted">à la date de l'analyse</span>
                </div>
                <div v-if="nm?.distance"><div class="nm-label">Distance</div>{{ nm.distance === 1 ? 'même réseau' : `${nm.distance} sauts` }}</div>
                <div><div class="nm-label">Première apparition</div>{{ dateTime(c.first_seen_at) }}</div>
                <div><div class="nm-label">Dernière vue</div>{{ c.online ? 'maintenant' : ago(c.last_seen_at) }}</div>
            </div>
        </section>
        <p v-else class="rounded-lg border border-line p-3 text-muted">Ce device n'a jamais été vu sur le réseau.</p>

        <!-- bail DHCP (routeur) -->
        <section v-if="dhcp">
            <div class="nm-label mb-1.5">Bail DHCP{{ dhcp.router ? ` (${dhcp.router})` : '' }}</div>
            <div class="grid grid-cols-2 gap-3 rounded-lg border border-line p-3 sm:grid-cols-3">
                <div><div class="nm-label">Bail</div>
                    {{ dhcp.static === true ? 'Statique (réservé)' : dhcp.static === false ? 'Dynamique' : '—' }}
                    <span v-if="dhcp.status && dhcp.status !== 'bound'" class="text-xs text-muted">· {{ dhcp.status }}</span>
                    <Link v-if="canOperate && dhcp.static === false && data.mac" :href="`/router?tab=leases&reserve=${encodeURIComponent(data.mac)}`"
                        class="ml-1 text-xs text-primary hover:underline" title="Bail statique : l'appareil gardera cette adresse">Réserver cette adresse</Link>
                    <Link v-if="canOperate && data.mac && c?.ip" :href="`/router?tab=qos&new=client:${encodeURIComponent(data.mac)}`"
                        class="block text-xs text-primary hover:underline" title="Limite de débit ou priorité de ce client sur le routeur">Limiter / prioriser…</Link>
                </div>
                <div v-if="dhcp.server"><div class="nm-label">Serveur</div>{{ dhcp.server }}</div>
                <div v-if="dhcp.expires_after"><div class="nm-label">Expire dans</div>{{ rosUptime(dhcp.expires_after) }}</div>
                <div v-if="dhcp.class_id" class="col-span-2 sm:col-span-3">
                    <div class="nm-label">Classe annoncée (option 60)</div><span class="nm-mono text-xs">{{ dhcp.class_id }}</span>
                </div>
                <div v-if="dhcp.client_id" class="col-span-2 sm:col-span-3">
                    <div class="nm-label">Identifiant client</div><span class="nm-mono text-xs break-all">{{ dhcp.client_id }}</span>
                </div>
            </div>
        </section>

        <!-- port d'accès -->
        <section v-if="data.port">
            <div class="nm-label mb-1.5" :title="data.port.name">Port {{ portNum(data.port) }}</div>
            <div class="flex flex-wrap items-center gap-2 rounded-lg border border-line p-3">
                <Badge :tone="!data.port.admin_up ? 'red' : data.port.oper_up ? 'green' : 'gray'">
                    {{ !data.port.admin_up ? 'Désactivé' : data.port.oper_up ? 'Actif' : 'Sans lien' }}
                </Badge>
                <span v-if="data.port.speed_mbps">{{ speed(data.port.speed_mbps) }}</span>
                <span v-if="data.port.poe_power_w" class="text-muted">· PoE {{ data.port.poe_power_w }} W</span>
                <span v-if="data.port.mode" class="text-muted">· {{ data.port.mode }}{{ data.port.pvid ? ' ' + data.port.pvid : '' }}</span>
                <span v-if="data.port.mac_auth" class="text-muted">· authentification MAC</span>
                <span v-if="data.port.comment" class="w-full text-xs text-muted">{{ data.port.comment }}</span>
            </div>
        </section>

        <!-- authentification réseau -->
        <section>
            <div class="mb-1.5 flex items-center gap-2">
                <div class="nm-label flex-1">Authentification réseau</div>
                <Button v-if="canOperate && data.endpoint" size="sm" :icon="Pencil" @click="openEndpointForm">Vérifier / modifier</Button>
                <Button v-else-if="canOperate" size="sm" variant="primary" :icon="ShieldPlus" @click="openEndpointForm">Enregistrer dans Authentification réseau</Button>
            </div>
            <div v-if="data.endpoint" class="space-y-2 rounded-lg border border-line p-3"
                :style="data.endpoint.group?.color ? { boxShadow: `inset 3px 0 0 ${data.endpoint.group.color}` } : null">
                <div class="flex flex-wrap items-center gap-2">
                    <span class="font-medium">{{ data.endpoint.name }}</span>
                    <Badge :tone="statusLabel[data.endpoint.status]?.[0]">{{ statusLabel[data.endpoint.status]?.[1] }}</Badge>
                    <span v-if="data.endpoint.group" class="inline-flex items-center gap-1.5 text-xs">
                        <span class="size-2 rounded-full" :style="{ background: data.endpoint.group.color }" />{{ data.endpoint.group.name }}
                    </span>
                    <span v-if="data.endpoint.user" class="text-xs text-muted">· {{ data.endpoint.user }}</span>
                </div>
                <p v-if="data.endpoint.description" class="text-xs text-muted">{{ data.endpoint.description }}</p>
                <p v-if="data.endpoint.expires_at" class="text-xs text-muted">Expire le {{ dateTime(data.endpoint.expires_at) }}</p>
                <ul v-if="data.auth_log.length" class="space-y-0.5 text-xs">
                    <li v-for="(a, i) in data.auth_log" :key="i" class="flex items-center gap-2">
                        <Badge :tone="authTone[a.result] || 'gray'">{{ a.result === 'accept' ? 'accepté' : 'refusé' }}</Badge>
                        <span class="text-muted">{{ dateTime(a.created_at) }} · {{ a.nas_ip }} {{ a.nas_port }}{{ a.vlan ? ' · VLAN ' + a.vlan : '' }}</span>
                    </li>
                </ul>
            </div>
            <p v-else class="text-muted">Non déclaré dans <Link href="/access" class="text-primary hover:underline">Authentification réseau</Link>.
                <template v-if="canOperate"> Le formulaire est pré-rempli avec les informations de la fiche{{ s ? '' : ' (une analyse peut fournir un meilleur nom)' }}.</template>
            </p>
            <ul v-if="checks.length" class="mt-2 space-y-1 text-xs">
                <li v-for="(k, i) in checks" :key="i" :class="['flex items-start gap-1.5', k.tone === 'warn' ? 'text-warn' : 'text-muted']">
                    <component :is="k.tone === 'warn' ? AlertTriangle : Info" class="mt-0.5 size-3.5 shrink-0" />{{ k.text }}
                </li>
            </ul>
            <div v-for="b in bounce" :key="b.interface_id" class="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-warn/40 bg-warn/10 p-2 text-xs">
                <span class="flex-1">VLAN modifié : redémarrer le port {{ b.interface }} de {{ b.device }} pour que le device rejoigne son VLAN.</span>
                <Button size="sm" :icon="RotateCw" :loading="b.state === 'run'" :disabled="b.state === 'ok'" @click="runBounce(b)">
                    {{ b.state === 'ok' ? 'Port redémarré' : 'Redémarrer le port' }}
                </Button>
            </div>
            <EndpointForm v-if="epOptions" :open="epOpen" :endpoint="data.endpoint" :preset="epPreset" :sources="epSources"
                :users="epOptions.users" :groups="epOptions.groups" :vlans="epOptions.vlans"
                @close="epOpen = false" @saved="onEndpointSaved" />
        </section>

        <!-- blocages pare-feu -->
        <section v-if="data.blocks.length">
            <div class="nm-label mb-1.5">Blocage pare-feu</div>
            <ul class="space-y-1">
                <li v-for="b in data.blocks" :key="b.device_id" class="flex items-center gap-2">
                    <Ban class="size-4 text-bad" />
                    <span>Bloqué sur {{ b.device }}</span><span v-if="!b.enabled" class="text-xs text-muted">(règle désactivée)</span>
                    <Link :href="`/firewall?device=${b.device_id}&tab=rules&highlight=${b.rules.join(',')}`" class="text-xs text-primary hover:underline">voir les règles</Link>
                </li>
            </ul>
        </section>

        <!-- analyse réseau -->
        <section>
            <div class="mb-1.5 flex items-center gap-2">
                <div class="nm-label flex-1">Analyse réseau</div>
                <span v-if="data.scanned_at && !scanning" class="text-xs text-muted">{{ ago(data.scanned_at) }}</span>
                <Button v-if="canOperate && c" size="sm" :icon="Radar" :loading="scanning" :disabled="!c.ip"
                    :title="c.ip ? 'Ports ouverts, services, noms annoncés et système probable (lecture seule)' : 'Adresse IP inconnue'" @click="scan">
                    {{ scanning ? 'Analyse…' : s ? 'Relancer' : 'Analyser' }}
                </Button>
            </div>
            <p v-if="scanning" class="flex items-center gap-2 text-xs text-muted"><Loader2 class="size-3.5 animate-spin" />Analyse en cours (jusqu'à 2 à 3 minutes pour un device protégé par un pare-feu)…</p>
            <template v-if="s">
                <p v-if="!s.reachable" class="rounded-lg border border-line p-3 text-muted">
                    Injoignable lors de la dernière analyse : éteint, en veille, isolé ou protégé par un pare-feu.
                </p>
                <template v-else>
                    <p class="mb-2 text-xs text-muted">
                        <template v-if="s.ping?.reachable">Répond au ping ({{ s.ping.rtt_ms }} ms, TTL {{ s.ping.ttl }})</template>
                        <template v-else>Ne répond pas au ping</template>
                        · {{ s.ports.length }} port(s) ouvert(s) sur {{ s.tested || '?' }} testés · {{ s.duration_s }} s
                        <template v-if="!s.nmap"> · versions détaillées : installer nmap sur le serveur</template>
                        <template v-else-if="nm && !nm.privileged"> · empreinte du système et UDP indisponibles (droits du moteur)</template>
                    </p>
                    <div v-if="nm?.os?.length" class="mb-2">
                        <div class="nm-label mb-1">Empreinte du système (nmap)</div>
                        <ul class="space-y-0.5 text-xs">
                            <li v-for="o in nm.os" :key="o.name">
                                <span class="tabular-nums text-muted">{{ o.accuracy }} %</span> {{ o.name }}
                                <span v-if="o.type" class="text-muted">· {{ KINDS[o.type] || o.type }}</span>
                            </li>
                        </ul>
                    </div>
                    <table v-if="s.ports.length" class="nm-table text-xs">
                        <thead><tr><th>Port</th><th>Service</th><th>Détail</th></tr></thead>
                        <tbody>
                            <tr v-for="p in s.ports" :key="(p.proto || 'tcp') + p.port">
                                <td class="nm-mono whitespace-nowrap">{{ p.port }}<span class="text-muted">/{{ p.proto || 'tcp' }}</span></td>
                                <td>{{ p.service }}</td>
                                <td class="max-w-72 break-words">
                                    {{ portDetail(p) || '—' }}
                                    <a v-if="(p.proto || 'tcp') === 'tcp' && isWeb(p) && c?.ip" :href="`${p.tls || [443, 5001, 8443].includes(p.port) ? 'https' : 'http'}://${c.ip}:${p.port}/`"
                                        target="_blank" rel="noopener noreferrer" class="ml-1 inline-flex items-center gap-0.5 text-primary hover:underline">
                                        ouvrir<ExternalLink class="size-3" />
                                    </a>
                                    <details v-if="portScripts(p).length" class="mt-1">
                                        <summary class="cursor-pointer text-muted">{{ portScripts(p).length }} information(s) nmap</summary>
                                        <div v-for="x in portScripts(p)" :key="x.id" class="mt-1">
                                            <span class="font-medium">{{ x.id }}</span>
                                            <pre class="nm-mono whitespace-pre-wrap text-[11px] text-muted">{{ x.output }}</pre>
                                        </div>
                                    </details>
                                </td>
                            </tr>
                        </tbody>
                    </table>
                    <details v-if="nm?.host_scripts?.length" class="mt-2 text-xs" open>
                        <summary class="nm-label cursor-pointer">Informations du système (scripts nmap)</summary>
                        <div v-for="x in nm.host_scripts" :key="x.id" class="mt-1.5">
                            <span class="font-medium">{{ x.id }}</span>
                            <pre class="nm-mono whitespace-pre-wrap text-[11px] text-muted">{{ x.output }}</pre>
                        </div>
                    </details>
                </template>
            </template>
            <p v-else-if="!scanning" class="text-xs text-muted">
                Aucune analyse. {{ canOperate ? 'L\'analyse interroge le device depuis le serveur (lecture seule) : 1000 ports TCP et ports UDP courants, versions des services, empreinte du système, uptime estimé, NetBIOS, mDNS, UPnP, SNMP public.' : '' }}
            </p>
        </section>
    </div>
</template>
