<script setup>
import { computed, onMounted, reactive, ref } from 'vue';
import { Head, Link, router, usePage } from '@inertiajs/vue3';
import { AlertTriangle, CheckCircle2, HardDriveDownload, Power, RefreshCw, Trash2, Upload, XCircle } from 'lucide-vue-next';
import Card from '../../Components/ui/Card.vue';
import Button from '../../Components/ui/Button.vue';
import Badge from '../../Components/ui/Badge.vue';
import Modal from '../../Components/ui/Modal.vue';
import Toggle from '../../Components/ui/Toggle.vue';
import Gauge from '../../Components/ui/Gauge.vue';
import StatusDot from '../../Components/ui/StatusDot.vue';
import EmptyState from '../../Components/ui/EmptyState.vue';
import { useAutoRefresh } from '../../lib/useAutoRefresh';
import { ago, dateTime } from '../../lib/format';
import { errorMessage, http, pollJob } from '../../lib/api';
import { toastError, toastSuccess } from '../../lib/toasts';

/**
 * Firmware : images déposées (.ipe des HP 5130, paquets .npk RouterOS) et mise à jour des équipements. Toute la
 * mise à jour se déroule dans le moteur (file dédiée) : sauvegarde, transfert (TFTP, ou téléchargement direct
 * par un MikroTik depuis les serveurs MikroTik), installation ; le redémarrage est proposé à la fin.
 */
const props = defineProps({ images: Array, devices: Array, maxUpload: Number, channels: Array });
const switches = computed(() => props.devices.filter((d) => d.platform === 'comware'));
const routers = computed(() => props.devices.filter((d) => d.platform === 'mikrotik'));
const sections = computed(() => [
    { key: 'comware', title: 'Switches HP 5130', list: switches.value,
        subtitle: 'Image .ipe : sauvegarde, transfert TFTP, installation, puis redémarrage proposé',
        empty: 'Aucun switch HP 5130', emptyText: "Les switches Comware de l'inventaire apparaissent ici." },
    { key: 'mikrotik', title: 'MikroTik (RouterOS)', list: routers.value,
        subtitle: 'Téléchargement direct depuis les serveurs MikroTik, ou paquets .npk de la bibliothèque ; installation au redémarrage proposé',
        empty: 'Aucun MikroTik', emptyText: "Les routeurs, switches et bornes MikroTik de l'inventaire apparaissent ici." },
].filter((s) => s.list.length || s.key === 'comware'));
const page = usePage();
const canOperate = computed(() => ['operator', 'admin'].includes(page.props.auth?.user?.role));

const active = (d) => d.job && ['queued', 'running'].includes(d.job.status);
const anyActive = computed(() => props.devices.some(active));
useAutoRefresh(['devices', 'images'], { ms: () => (anyActive.value ? 2000 : 10000) });

const mb = (n) => `${((n || 0) / 1048576).toFixed(1)} Mo`;
const imageById = (id) => props.images.find((i) => i.id === id);

// ------------------------------------------------------------------ dépôt
const uploads = ref([]); // { name, size, loaded, status: waiting|sending|done|error, error }
const dragging = ref(false);
const fileInput = ref(null);

function pick(files) {
    for (const f of files) {
        const item = reactive({ file: f, name: f.name, size: f.size, loaded: 0, status: 'waiting', error: null });
        if (!/\.(ipe|npk)$/i.test(f.name)) Object.assign(item, { status: 'error', error: 'Extension .ipe ou .npk attendue' });
        else if (props.maxUpload && f.size > props.maxUpload) Object.assign(item, { status: 'error', error: `Trop gros (limite du serveur : ${mb(props.maxUpload)})` });
        uploads.value.push(item);
    }
    sendNext();
}

let sending = false;
async function sendNext() {
    if (sending) return;
    const item = uploads.value.find((u) => u.status === 'waiting');
    if (!item) return;
    sending = true;
    item.status = 'sending';
    const form = new FormData();
    form.append('file', item.file);
    try {
        await http.post('/firmware/images', form, { onUploadProgress: (e) => (item.loaded = e.loaded) });
        item.status = 'done';
        item.loaded = item.size;
        router.reload({ only: ['images'] });
    } catch (e) {
        item.status = 'error';
        item.error = errorMessage(e);
    } finally {
        sending = false;
        sendNext();
    }
}
const uploadGauge = (u) => ({ label: u.name, done: u.loaded, total: u.size, percent: u.size ? (100 * u.loaded) / u.size : 0, text: `${mb(u.loaded)} / ${mb(u.size)}` });
const clearUploads = () => (uploads.value = uploads.value.filter((u) => u.status === 'sending' || u.status === 'waiting'));

async function removeImage(img) {
    if (!confirm(`Supprimer ${img.filename} du serveur ?`)) return;
    try {
        await http.delete(`/firmware/images/${img.id}`);
        router.reload({ only: ['images'] });
    } catch (e) {
        toastError(errorMessage(e));
    }
}

// ------------------------------------------------------------------ versions
/** Clé de comparaison : Comware « R3507P18 » → [3507, 18] ; RouterOS « 7.16.2 » → [7, 16, 2, 2, 0] (beta < rc < finale). */
function versionKey(platform, r) {
    if (platform === 'mikrotik') {
        const m = /^(\d+)\.(\d+)(?:\.(\d+))?(?:(beta|rc)(\d+))?/i.exec(r || '');
        return m ? [Number(m[1]), Number(m[2]), Number(m[3] || 0), { beta: 0, rc: 1 }[(m[4] || '').toLowerCase()] ?? 2, Number(m[5] || 0)] : null;
    }
    const m = /R(\d{4})(?:P(\d{2}))?/i.exec(r || '');
    return m ? [Number(m[1]), Number(m[2] || 0)] : null;
}
function compareVersion(platform, a, b) {
    const ka = versionKey(platform, a);
    const kb = versionKey(platform, b);
    if (!ka || !kb) return null;
    for (let i = 0; i < ka.length; i++) if (ka[i] !== kb[i]) return ka[i] - kb[i];
    return 0;
}

/** Images principales utilisables pour l'équipement (paquet routeros pour un MikroTik), fichier présent. */
const mainImages = (d) => props.images.filter((i) => i.platform === d.platform && (d.platform !== 'mikrotik' || i.package === 'routeros'));
const sameFamily = (d, i) => !d.family || !i.family || i.family.toLowerCase() === d.family.toLowerCase();

/** Paquets complémentaires (wireless…) de l'équipement absents de la bibliothèque pour cette version. */
function missingExtras(d, img) {
    return (d.extras || []).filter((p) => !props.images.some((i) => i.platform === 'mikrotik' && i.package === p
        && i.release === img.release && sameFamily(d, i) && i.present));
}

// ------------------------------------------------------------------ mise à jour
const target = ref(null); // équipement choisi
const form = reactive({ method: 'manual', channel: 'stable', image_id: null, cleanup: false, delete_ipe: true });
const starting = ref(false);
const isRos = computed(() => target.value?.platform === 'mikrotik');

const choices = computed(() => {
    const d = target.value;
    if (!d) return [];
    return mainImages(d).map((i) => {
        const missing = d.platform === 'mikrotik' ? missingExtras(d, i) : [];
        const reason = !i.present ? 'fichier absent du serveur'
            : !sameFamily(d, i) ? (d.platform === 'mikrotik' ? `architecture ${i.family}, équipement ${d.family}` : `famille ${i.family}, switch ${d.family}`)
            : i.release === d.release ? 'version en service'
            : missing.length ? `manque ${missing.map((p) => `${p}-${i.release}`).join(', ')}` : null;
        const older = d.platform === 'mikrotik' && compareVersion('mikrotik', i.release, d.release) < 0;
        return { ...i, disabled: !!reason, reason, note: older ? 'rétrogradation' : null };
    }).sort((a, b) => Number(a.disabled) - Number(b.disabled) || (compareVersion(a.platform, b.release, a.release) ?? 0));
});

function openUpgrade(d) {
    target.value = d;
    form.image_id = choices.value.find((c) => !c.disabled)?.id ?? null;
    form.method = d.platform === 'mikrotik' && !form.image_id ? 'auto' : 'manual';
    form.channel = d.latest?.channel || 'stable';
    form.cleanup = false;
    form.delete_ipe = true;
}
const canStart = computed(() => (isRos.value && form.method === 'auto') || !!form.image_id);

function follow(job, title) {
    pollJob(job.id, { timeout: 3 * 3600 * 1000, interval: 1500, title })
        .then((j) => {
            if (j.status === 'done') toastSuccess(j.result?.message || 'Terminé');
        })
        .catch(() => {})
        .finally(() => router.reload({ only: ['devices'] }));
}

async function startUpgrade() {
    starting.value = true;
    try {
        const body = isRos.value && form.method === 'auto'
            ? { method: 'auto', channel: form.channel }
            : { method: 'manual', image_id: form.image_id, cleanup: form.cleanup, delete_ipe: form.delete_ipe };
        const { data } = await http.post(`/devices/${target.value.id}/firmware/upgrade`, body);
        follow(data.job, `Mise à jour du firmware — ${target.value.name}`);
        target.value = null;
        router.reload({ only: ['devices'] });
    } catch (e) {
        toastError(errorMessage(e));
    } finally {
        starting.value = false;
    }
}

/** RouterBOOT plus ancien que celui livré avec RouterOS (après redémarrage, celui de la nouvelle version). */
const routerbootBehind = (d) => d.routerboot && d.routerboot.upgrade && d.routerboot.current !== d.routerboot.upgrade;

async function reboot(d) {
    const ros = d.platform === 'mikrotik';
    const to = d.pending?.release ? ` en ${d.pending.release}` : '';
    const how = ros
        ? (d.pending?.downgrade ? 'La rétrogradation est lancée' : 'Les paquets déposés sont installés') + ' au démarrage ; l\'équipement et tout ce qui en dépend seront coupés (1 à 5 minutes en général).'
        : 'La configuration est enregistrée juste avant. Le switch et tout ce qui en dépend seront coupés le temps du redémarrage (5 à 10 minutes en général).';
    if (!confirm(`Redémarrer ${d.name}${to} maintenant ?\n\n${how}`)) return;
    const routerboot = ros && d.routerboot
        ? confirm(`Mettre aussi à jour le RouterBOOT de ${d.name} (actuellement ${d.routerboot.current}) ?\n\nIl est remplacé par celui de la nouvelle version, puis l'équipement redémarre une seconde fois.\n\nOK : oui — Annuler : non, seulement la nouvelle version`)
        : false;
    try {
        const { data } = await http.post(`/devices/${d.id}/firmware/reboot`, { routerboot });
        follow(data.job, `Redémarrage — ${d.name}`);
        router.reload({ only: ['devices'] });
    } catch (e) {
        toastError(errorMessage(e));
    }
}

const checking = ref({});
async function check(d) {
    checking.value[d.id] = true;
    try {
        const { data } = await http.post(`/devices/${d.id}/firmware/check`);
        const j = await pollJob(data.job.id, { timeout: 5 * 60 * 1000, interval: 1500, progress: false });
        if (j.status === 'done') toastSuccess(`${d.name} : ${j.result?.message || 'vérifié'}`);
        else toastError(`${d.name} : ${j.error || 'recherche en échec'}`);
    } catch (e) {
        toastError(`${d.name} : ${errorMessage(e)}`);
    } finally {
        checking.value[d.id] = false;
        router.reload({ only: ['devices'] });
    }
}
const checkAll = () => routers.value.filter((d) => d.status === 'online' && !active(d)).forEach(check);

// fiche d'un équipement → « Firmware » : fenêtre de mise à jour ouverte directement
onMounted(() => {
    const id = Number(new URLSearchParams(window.location.search).get('device'));
    const d = props.devices.find((x) => x.id === id);
    if (d && canOperate.value && d.supported && !active(d)) openUpgrade(d);
});

/** Version la plus récente connue : dernière image déposée, et pour RouterOS la dernière publiée sur le canal. */
function latestFor(d) {
    let best = mainImages(d).filter((i) => i.present && i.release && sameFamily(d, i))
        .reduce((b, i) => (!b || compareVersion(d.platform, i.release, b.release) > 0 ? { release: i.release, source: i.filename } : b), null);
    if (d.latest?.release && (!best || compareVersion(d.platform, d.latest.release, best.release) > 0)) {
        best = { release: d.latest.release, source: `publiée sur le canal ${d.latest.channel} (vérifié ${ago(d.latest.at)})` };
    }
    return best;
}

/** État par rapport à la version la plus récente connue : à jour, mise à jour disponible, ou rien à comparer. */
function freshness(d) {
    const latest = latestFor(d);
    if (!latest || !d.release) return null;
    const current = d.pending?.release || d.release; // version installée, active au prochain redémarrage comprise
    const cmp = compareVersion(d.platform, current, latest.release);
    if (cmp === null) return null;
    if (cmp >= 0) return { tone: 'green', text: 'À jour', title: `Plus récente connue : ${latest.release} (${latest.source})` };
    return { tone: 'amber', text: `${latest.release} disponible`, title: latest.source };
}

/** Tâche à signaler : en cours, ou dernier échec non démenti par la version en service. */
function jobLine(d) {
    const j = d.job;
    if (!j) return null;
    const what = j.type === 'firmware_reboot' ? 'Redémarrage' : 'Mise à jour';
    if (j.status === 'queued') return { tone: 'muted', text: `${what} en file d'attente…` };
    if (j.status === 'running') return { tone: 'muted', text: `${what} en cours` };
    if (j.status === 'failed' && !(j.release && j.release === d.release)) {
        return { tone: 'bad', text: `${what} en échec ${ago(j.finished_at)} : ${j.error}` };
    }
    return null; // réussite (ou échec démenti) : l'indication « À jour » / « disponible » suffit
}
</script>

<template>
    <Head title="Firmware" />
    <div class="space-y-5">
        <Card v-for="sec in sections" :key="sec.key" :title="sec.title" :subtitle="sec.subtitle" flush>
            <template v-if="sec.key === 'mikrotik' && canOperate && sec.list.length" #actions>
                <Button size="sm" variant="ghost" :icon="RefreshCw" title="Chaque MikroTik en ligne interroge les serveurs MikroTik (canal configuré sur l'équipement)" @click="checkAll">Vérifier les mises à jour</Button>
            </template>
            <div v-if="sec.list.length" class="overflow-x-auto">
                <table class="nm-table">
                    <thead><tr><th>Équipement</th><th>Modèle</th><th>Version</th><th class="w-[45%]">Mise à jour</th><th /></tr></thead>
                    <tbody>
                        <tr v-for="d in sec.list" :key="d.id">
                            <td><Link :href="`/devices/${d.id}`" class="font-medium hover:text-primary">{{ d.name }}</Link>
                                <div class="flex items-center gap-1.5 text-xs text-muted"><StatusDot :status="d.status" /> <span class="nm-mono">{{ d.host }}</span></div></td>
                            <td class="text-sm">{{ d.model }}<div v-if="d.platform === 'mikrotik' && d.family" class="text-xs text-muted">{{ d.family }}<template v-if="d.extras?.length"> · + {{ d.extras.join(', ') }}</template></div></td>
                            <td><span class="nm-mono" :title="d.version">{{ d.release || d.version || '—' }}</span>
                                <div v-if="d.pending" class="text-xs text-warn" :title="`Préparée ${ago(d.pending.at)}, installée au prochain redémarrage`">→ {{ d.pending.release }} au redémarrage<template v-if="d.pending.downgrade"> (rétrogradation)</template></div>
                                <div v-else-if="routerbootBehind(d)" class="text-xs text-muted" :title="`RouterBOOT ${d.routerboot.current}, ${d.routerboot.upgrade} livré avec la version en service : proposé au prochain redémarrage par netManager`">RouterBOOT {{ d.routerboot.current }}</div></td>
                            <td>
                                <Gauge v-if="active(d) && d.job.progress" :progress="d.job.progress" />
                                <p v-if="jobLine(d)" :class="['text-xs', { muted: 'text-muted', bad: 'text-bad', ok: 'text-ok' }[jobLine(d).tone], active(d) && d.job.progress && 'mt-1']">
                                    <XCircle v-if="jobLine(d).tone === 'bad'" class="mr-1 inline size-3.5" /><CheckCircle2 v-else-if="jobLine(d).tone === 'ok'" class="mr-1 inline size-3.5" />{{ jobLine(d).text }}
                                </p>
                                <p v-else-if="!d.supported" class="text-xs text-muted">{{ d.platform === 'mikrotik' ? 'RouterOS 6 ou 7 requis' : 'Comware 7 requis' }}</p>
                                <Badge v-else-if="freshness(d)" :tone="freshness(d).tone" :title="freshness(d).title">{{ freshness(d).text }}</Badge>
                                <span v-else-if="d.platform === 'mikrotik'" class="text-xs text-muted">Pas encore vérifié</span>
                            </td>
                            <td class="whitespace-nowrap text-right">
                                <template v-if="canOperate && d.supported && !active(d)">
                                    <Button v-if="d.platform === 'mikrotik'" size="sm" variant="ghost" :icon="RefreshCw" :loading="checking[d.id]"
                                        title="Rechercher une nouvelle version (l'équipement interroge les serveurs MikroTik, rien n'est modifié)" @click="check(d)" />
                                    <Button v-if="d.pending" size="sm" variant="primary" :icon="Power" class="ml-2" @click="reboot(d)"
                                        :title="`Redémarrer pour passer en ${d.pending.release}`">Redémarrer</Button>
                                    <Button size="sm" :icon="HardDriveDownload" class="ml-2" @click="openUpgrade(d)">Mettre à jour</Button>
                                </template>
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
            <EmptyState v-else :icon="HardDriveDownload" :title="sec.empty" :text="sec.emptyText" />
        </Card>

        <Card title="Images" :subtitle="`Fichiers .ipe (HP 5130) et .npk (RouterOS) déposés sur le serveur${maxUpload ? ' · ' + mb(maxUpload) + ' maximum par fichier' : ''}`" flush>
            <div v-if="canOperate" class="p-4">
                <div :class="['flex flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed px-4 py-6 text-sm transition',
                        dragging ? 'border-primary bg-primary-soft' : 'border-line text-muted']"
                    @dragover.prevent="dragging = true" @dragleave.prevent="dragging = false"
                    @drop.prevent="dragging = false; pick($event.dataTransfer.files)">
                    <Upload class="size-6" />
                    <span>Déposer un ou plusieurs fichiers .ipe / .npk ici, ou
                        <button type="button" class="text-primary hover:underline" @click="fileInput.click()">les choisir</button></span>
                    <input ref="fileInput" type="file" accept=".ipe,.npk" multiple class="hidden" @change="pick($event.target.files); $event.target.value = ''" />
                </div>
                <div v-if="uploads.length" class="mt-3 space-y-2">
                    <div v-for="(u, i) in uploads" :key="i">
                        <Gauge v-if="u.status === 'sending' || u.status === 'waiting'" :progress="{ ...uploadGauge(u), text: u.status === 'waiting' ? 'en attente' : uploadGauge(u).text }" />
                        <p v-else-if="u.status === 'done'" class="text-xs text-ok"><CheckCircle2 class="mr-1 inline size-3.5" />{{ u.name }} déposé ({{ mb(u.size) }})</p>
                        <p v-else class="text-xs text-bad"><AlertTriangle class="mr-1 inline size-3.5" />{{ u.name }} : {{ u.error }}</p>
                    </div>
                    <button v-if="uploads.some((u) => u.status === 'done' || u.status === 'error')" type="button" class="text-xs text-muted hover:text-fg" @click="clearUploads">Effacer la liste</button>
                </div>
            </div>
            <div v-if="images.length" class="overflow-x-auto">
                <table class="nm-table">
                    <thead><tr><th>Fichier</th><th>Famille / arch.</th><th>Version</th><th class="text-right">Taille</th><th>MD5</th><th>Déposé</th><th /></tr></thead>
                    <tbody>
                        <tr v-for="img in images" :key="img.id">
                            <td class="nm-mono">{{ img.filename }} <Badge v-if="!img.present" tone="red" title="Fichier absent du dossier des images">absent</Badge>
                                <Badge v-if="img.in_use" tone="blue">en cours d'utilisation</Badge></td>
                            <td>{{ img.family || '—' }}</td>
                            <td class="nm-mono">{{ img.release || '—' }}</td>
                            <td class="text-right tabular-nums">{{ mb(img.size) }}</td>
                            <td class="nm-mono text-xs text-muted" :title="img.platform === 'mikrotik' ? 'À comparer avec la somme publiée par MikroTik' : 'À comparer avec la somme publiée par HPE'">{{ img.md5 }}</td>
                            <td class="text-xs text-muted" :title="dateTime(img.created_at)">{{ ago(img.created_at) }}<template v-if="img.user"> · {{ img.user }}</template></td>
                            <td class="text-right"><Button v-if="canOperate && !img.in_use" size="sm" variant="ghost" :icon="Trash2" title="Supprimer du serveur" @click="removeImage(img)" /></td>
                        </tr>
                    </tbody>
                </table>
            </div>
            <p v-else class="px-4 pb-4 text-sm text-muted">Aucune image déposée.</p>
        </Card>
    </div>

    <Modal :open="!!target" :title="target ? `Mettre à jour ${target.name}` : ''" width="max-w-xl" @close="target = null">
        <template v-if="target">
            <p class="text-sm text-muted">Version en service : <span class="nm-mono text-fg">{{ target.version || '?' }}</span>
                <template v-if="target.family"> · {{ isRos ? 'architecture' : 'famille' }} {{ target.family }}</template>
                <template v-if="isRos && target.extras?.length"> · paquets en plus : {{ target.extras.join(', ') }}</template></p>

            <div v-if="isRos" class="mt-4 grid grid-cols-2 gap-2">
                <label v-for="m in [{ v: 'auto', t: 'Téléchargement direct', d: 'L\'équipement télécharge la dernière version depuis les serveurs MikroTik (accès Internet requis)' },
                        { v: 'manual', t: 'Paquets de la bibliothèque', d: 'netManager envoie en TFTP les .npk déposés ci-dessous (sans Internet, version au choix)' }]" :key="m.v"
                    :class="['cursor-pointer rounded-lg border px-3 py-2 text-sm', form.method === m.v ? 'border-primary bg-primary-soft' : 'border-line hover:bg-hover']">
                    <input v-model="form.method" type="radio" :value="m.v" class="mr-2 accent-[var(--nm-primary)]" />{{ m.t }}
                    <span class="mt-0.5 block text-xs text-muted">{{ m.d }}</span>
                </label>
            </div>

            <div v-if="isRos && form.method === 'auto'" class="mt-4 space-y-1.5">
                <label class="nm-label" for="fw-channel">Canal</label>
                <select id="fw-channel" v-model="form.channel" class="nm-input w-48">
                    <option v-for="c in channels" :key="c" :value="c">{{ c }}</option>
                </select>
                <p class="text-xs text-muted">
                    <template v-if="target.latest?.release">Dernière vérification : {{ target.latest.release }} sur le canal {{ target.latest.channel }}, {{ ago(target.latest.at) }}. </template>
                    Le canal est enregistré sur l'équipement ; s'il est déjà à jour, rien n'est téléchargé.
                </p>
            </div>

            <div v-else class="mt-4 space-y-1.5">
                <div class="nm-label">{{ isRos ? 'Paquet routeros' : 'Image' }}</div>
                <p v-if="!choices.length" class="text-sm text-muted">{{ isRos ? 'Aucun paquet routeros déposé' : 'Aucune image déposée' }} : en déposer dans la section Images.</p>
                <label v-for="c in choices" :key="c.id" :class="['flex items-center gap-3 rounded-lg border px-3 py-2 text-sm',
                        c.disabled ? 'border-line opacity-50' : form.image_id === c.id ? 'border-primary bg-primary-soft' : 'cursor-pointer border-line hover:bg-hover']">
                    <input v-model="form.image_id" type="radio" :value="c.id" :disabled="c.disabled" class="accent-[var(--nm-primary)]" />
                    <span class="nm-mono flex-1">{{ c.filename }}</span>
                    <Badge v-if="c.note && !c.disabled" tone="amber">{{ c.note }}</Badge>
                    <span class="text-xs text-muted">{{ c.reason || mb(c.size) }}</span>
                </label>
                <p v-if="isRos && target.extras?.length" class="text-xs text-muted">Les paquets {{ target.extras.join(', ') }} de même version sont envoyés avec routeros (à déposer aussi : archive « Extra packages » de mikrotik.com).</p>
            </div>

            <div v-if="!isRos" class="mt-4 space-y-3">
                <Toggle v-model="form.delete_ipe" label="Supprimer le fichier .ipe après l'installation"
                    description="Les images décompressées restent ; libère la place du fichier (≈ sa taille) pour les prochaines mises à jour" />
                <Toggle v-model="form.cleanup" label="Libérer de la place si nécessaire"
                    description="Supprime d'anciennes images .bin / .ipe qui ne servent à aucun démarrage (jamais les images en service ni de secours)" />
            </div>

            <ol v-if="isRos" class="mt-4 list-decimal space-y-0.5 pl-5 text-xs text-muted">
                <li>Copie de la configuration dans netManager et sauvegarde .backup sur l'équipement</li>
                <li v-if="form.method === 'auto'">Recherche de la dernière version du canal, puis téléchargement par l'équipement (jauge)</li>
                <li v-else>Contrôle de la place libre, puis transfert des paquets par TFTP depuis netManager (jauge)</li>
                <li>Redémarrage proposé à la fin (non automatique) : les paquets sont installés au démarrage</li>
                <li>RouterBOOT : mise à jour proposée au redémarrage (second redémarrage)</li>
            </ol>
            <ol v-else class="mt-4 list-decimal space-y-0.5 pl-5 text-xs text-muted">
                <li>Enregistrement de la configuration (save force) et copie dans netManager</li>
                <li>Contrôle de la place libre sur la flash</li>
                <li>Transfert de l'image par TFTP depuis netManager (jauge)</li>
                <li>Installation : image de démarrage principale, tous les membres</li>
                <li>Redémarrage proposé à la fin (non automatique)</li>
            </ol>
            <p class="mt-3 text-xs text-muted">Pendant la mise à jour, aucune modification de configuration de cet équipement n'est acceptée.</p>
        </template>
        <template #footer>
            <Button variant="ghost" @click="target = null">Annuler</Button>
            <Button variant="primary" :icon="HardDriveDownload" :loading="starting" :disabled="!canStart" @click="startUpgrade">Lancer la mise à jour</Button>
        </template>
    </Modal>
</template>
