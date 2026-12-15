<script setup>
import { computed, provide, ref, watch } from 'vue';
import { Head, router, usePage } from '@inertiajs/vue3';
import { Check, Copy, GripVertical, Link2, LayoutDashboard, Minus, Plus, RotateCcw, Save, Settings2, Trash2, X } from 'lucide-vue-next';
import Button from '../Components/ui/Button.vue';
import Modal from '../Components/ui/Modal.vue';
import EmptyState from '../Components/ui/EmptyState.vue';
import DeviceDrawer from '../Components/DeviceDrawer.vue';
import PortHistoryModal from '../Components/PortHistoryModal.vue';
import { SPAN_CLASSES, WIDGETS, WIDGET_MAP, WIDTH_LABELS } from '../Dashboard/registry';
import { errorMessage, http } from '../lib/api';
import { toastError, toastSuccess } from '../lib/toasts';
import { useAutoRefresh } from '../lib/useAutoRefresh';
import { copyText } from '../lib/clipboard';

const props = defineProps({ layout: Array, defaultLayout: Array, data: Object, board: Object, boards: Array });
const page = usePage();
const isAdmin = computed(() => page.props.auth?.user?.role === 'admin');
// tableau affiché : personnel (board = null) ou enregistré ; un tableau partagé d'un autre est en lecture seule
const editable = computed(() => !props.board || props.board.mine);
useAutoRefresh(['data'], { paused: () => editing.value });

const drawer = ref(null);
provide('openDevice', (id) => (drawer.value = id));
// clic sur un port dans un widget : son trafic (jauges et historique)
const portHistory = ref(null);
provide('openPortHistory', (id) => (portHistory.value = id));

// disposition affichée : [{ id, type, w, cfg }] dans l'ordre ; les widgets inconnus du client (version plus récente) sont ignorés
const typeOf = (i) => i.type || i.id;
const items = ref([]);
watch(() => props.layout, (l) => (items.value = l.filter((i) => WIDGET_MAP[typeOf(i)]).map((i) => ({ ...i, type: typeOf(i) }))), { immediate: true });

const widgets = computed(() => items.value.map((i) => {
    const def = WIDGET_MAP[i.type];
    return { ...i, def, props: def.props(props.data) };
}));
// catalogue : widgets absents, et ceux qu'on peut ajouter plusieurs fois
const hidden = computed(() => WIDGETS.filter((w) => w.multi || !items.value.some((i) => i.type === w.id)));

// ── personnalisation ──────────────────────────────────────────────────────────
const editing = ref(false);
const adding = ref(false);
let saveTimer = null;

const plain = (layout) => layout.map(({ id, type, w, cfg }) => ({ id, type, w, ...(cfg ? { cfg } : {}) }));

function save(layout = items.value, reload = false) {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(async () => {
        try {
            const body = { layout: layout && plain(layout) };
            await (props.board ? http.put(`/dashboards/${props.board.id}`, body) : http.put('/me/dashboard-layout', body));
            if (reload) router.reload({ only: ['data'], preserveScroll: true });
        } catch (e) {
            toastError(errorMessage(e));
        }
    }, 400);
}

function resize(i, step) {
    const item = items.value[i];
    const widths = WIDGET_MAP[item.type].widths;
    const k = widths.indexOf(item.w);
    const next = widths[k < 0 ? widths.findIndex((w) => w >= item.w) : k + step];
    if (next) {
        item.w = next;
        save();
    }
}
function canResize(i, step) {
    const widths = WIDGET_MAP[items.value[i].type].widths;
    const k = widths.indexOf(items.value[i].w);
    return step < 0 ? k !== 0 : k !== widths.length - 1;
}

function remove(i) {
    items.value.splice(i, 1);
    save();
}

function add(def) {
    adding.value = false;
    if (def.config) {
        configuring.value = { def, cfg: {}, index: null }; // réglage d'abord, ajout à la validation
        return;
    }
    items.value.push({ id: def.id, type: def.id, w: props.defaultLayout.find((d) => d.id === def.id)?.w ?? def.widths[0] });
    // données du widget pas encore chargées si aucun widget affiché ne les utilisait : rechargement après l'enregistrement
    save(items.value, def.props(props.data) === null);
}

// réglages d'un widget multiple (port, liaison…) : à l'ajout, puis par la roue dentée
const configuring = ref(null); // { def, cfg, index }
function configure(i) {
    const item = items.value[i];
    configuring.value = { def: WIDGET_MAP[item.type], cfg: { ...(item.cfg || {}) }, index: i };
}
function applyConfig() {
    const { def, cfg, index } = configuring.value;
    if (index === null) {
        const id = `${def.id}-${Math.random().toString(36).slice(2, 10)}`;
        items.value.push({ id, type: def.id, w: props.defaultLayout.find((d) => d.id === def.id)?.w ?? (def.widths.includes(4) ? 4 : def.widths[0]), cfg });
    } else {
        items.value[index].cfg = cfg;
    }
    configuring.value = null;
    save();
}

function reset() {
    items.value = props.defaultLayout.map((i) => ({ ...i }));
    save(null, true);
}

// ── tableaux enregistrés ─────────────────────────────────────────────────────
const selected = computed(() => props.board?.id ?? '');
const mineBoards = computed(() => props.boards.filter((b) => b.mine));
const sharedBoards = computed(() => props.boards.filter((b) => !b.mine));
function selectBoard(id) {
    router.visit(id ? `/?board=${id}` : '/');
}

// « Enregistrer sous » : la disposition affichée devient un tableau nommé (partagé par défaut pour un administrateur)
const saveAs = ref(null); // { name, shared }
async function submitSaveAs() {
    try {
        const { data } = await http.post('/dashboards', { name: saveAs.value.name, shared: saveAs.value.shared, layout: plain(items.value) });
        saveAs.value = null;
        router.visit(`/?board=${data.id}`);
    } catch (e) {
        toastError(errorMessage(e));
    }
}

// tableau partagé : sa disposition devient celle du tableau personnel (modèle)
async function useAsMine() {
    try {
        await http.put('/me/dashboard-layout', { layout: plain(items.value) });
        toastSuccess('Disposition copiée dans votre tableau de bord.');
        router.visit('/');
    } catch (e) {
        toastError(errorMessage(e));
    }
}

// réglages d'un tableau enregistré : nom, partage, lien public, suppression
const settings = ref(null); // { name, shared, public_url }
function openSettings() {
    settings.value = { name: props.board.name, shared: props.board.shared, show_clients: props.board.show_clients, public_url: props.board.public_url };
}
async function saveSettings() {
    try {
        await http.put(`/dashboards/${props.board.id}`, { name: settings.value.name, ...(isAdmin.value ? { shared: settings.value.shared, show_clients: settings.value.show_clients } : {}) });
        settings.value = null;
        router.reload({ only: ['board', 'boards'] });
    } catch (e) {
        toastError(errorMessage(e));
    }
}
async function setPublic(on) {
    try {
        const url = `/dashboards/${props.board.id}/public`;
        settings.value.public_url = (on ? await http.post(url) : await http.delete(url)).data.public_url;
        router.reload({ only: ['board', 'boards'] });
    } catch (e) {
        toastError(errorMessage(e));
    }
}
async function copyLink() {
    if (await copyText(settings.value.public_url)) toastSuccess('Lien copié.');
    else toastError('Copie impossible : sélectionnez le lien et copiez-le.');
}
async function deleteBoard() {
    if (!window.confirm(`Supprimer le tableau « ${props.board.name} » ?`)) return;
    try {
        await http.delete(`/dashboards/${props.board.id}`);
        settings.value = null;
        router.visit('/');
    } catch (e) {
        toastError(errorMessage(e));
    }
}

// glisser-déposer : réordonne en direct pendant le survol, enregistre au lâcher
const dragIndex = ref(null);
function onDragStart(e, i) {
    dragIndex.value = i;
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', items.value[i].id);
}
function onDragOver(e, i) {
    if (dragIndex.value === null) return;
    e.preventDefault();
    if (i !== dragIndex.value) {
        const [moved] = items.value.splice(dragIndex.value, 1);
        items.value.splice(i, 0, moved);
        dragIndex.value = i;
    }
}
function onDragEnd() {
    if (dragIndex.value !== null) save();
    dragIndex.value = null;
}
</script>

<template>
    <Head title="Tableau de bord" />
    <div class="space-y-4">
        <div class="flex flex-wrap items-center justify-end gap-2">
            <div v-if="!editing" class="mr-auto flex min-w-0 items-center gap-2">
                <select :value="selected" class="nm-input h-8 w-auto max-w-72 py-0 text-sm" aria-label="Tableau de bord affiché" @change="selectBoard($event.target.value)">
                    <option value="">Mon tableau de bord</option>
                    <optgroup v-if="mineBoards.length" label="Mes tableaux">
                        <option v-for="b in mineBoards" :key="b.id" :value="b.id">{{ b.name }}{{ b.shared ? ' (partagé)' : '' }}</option>
                    </optgroup>
                    <optgroup v-if="sharedBoards.length" label="Partagés">
                        <option v-for="b in sharedBoards" :key="b.id" :value="b.id">{{ b.name }} · {{ b.owner }}</option>
                    </optgroup>
                </select>
                <span v-if="board && !board.mine" class="truncate text-xs text-muted" :title="`Partagé par ${board.owner} : lecture seule`">lecture seule</span>
                <Link2 v-if="board?.public_url" class="size-4 shrink-0 text-primary" :title="`Publié : ${board.public_url}`" />
            </div>
            <template v-if="editing">
                <span class="mr-auto text-xs text-muted">Glissez les widgets pour les déplacer ; − / + change leur largeur.</span>
                <Button size="sm" :icon="Plus" :disabled="!hidden.length" @click="adding = true">Ajouter un widget</Button>
                <Button size="sm" variant="ghost" :icon="RotateCcw" title="Revenir à la disposition par défaut" @click="reset">Par défaut</Button>
                <Button size="sm" variant="primary" :icon="Check" @click="editing = false">Terminer</Button>
            </template>
            <template v-else>
                <Button v-if="board && !board.mine" size="sm" variant="ghost" :icon="Copy" title="Utiliser cette disposition pour votre tableau de bord personnel" @click="useAsMine">
                    Utiliser comme modèle
                </Button>
                <Button size="sm" variant="ghost" :icon="Save" title="Enregistrer la disposition affichée sous un nom" @click="saveAs = { name: '', shared: true }">Enregistrer sous…</Button>
                <Button v-if="board?.mine" size="sm" variant="ghost" :icon="Settings2" title="Nom, partage, lien public, suppression" @click="openSettings">Réglages</Button>
                <Button v-if="editable" size="sm" variant="ghost" :icon="LayoutDashboard" title="Réorganiser, redimensionner, ajouter ou retirer des widgets" @click="editing = true">
                    Personnaliser
                </Button>
            </template>
        </div>

        <div v-if="widgets.length" class="grid grid-flow-row-dense grid-cols-12 gap-4">
            <div v-for="(wg, i) in widgets" :key="wg.id" :class="['relative', SPAN_CLASSES[wg.w], dragIndex === i && 'opacity-40']"
                :draggable="editing" @dragstart="onDragStart($event, i)" @dragover="onDragOver($event, i)" @dragend="onDragEnd">
                <component :is="wg.def.component" v-if="wg.props" v-bind="wg.props" :cfg="wg.def.multi ? wg.cfg : undefined" class="h-full" :inert="editing || undefined" />
                <div v-else class="grid h-full min-h-24 place-items-center rounded-xl border border-line bg-surface text-xs text-muted">Chargement…</div>

                <div v-if="editing" class="absolute inset-0 flex cursor-move flex-col items-center justify-center gap-1.5 rounded-xl border-2 border-dashed border-primary/50 bg-surface/75 p-2 backdrop-blur-[1px]">
                    <div class="flex max-w-full items-center gap-1 text-xs font-medium">
                        <GripVertical class="size-4 shrink-0 text-muted" />
                        <span class="truncate">{{ wg.def.title }}</span>
                    </div>
                    <div class="flex items-center gap-1">
                        <button class="rounded-md border border-line bg-surface p-1 hover:bg-hover disabled:opacity-40" title="Plus étroit"
                            :disabled="!canResize(i, -1)" @click="resize(i, -1)"><Minus class="size-3.5" /></button>
                        <span class="min-w-12 text-center text-[11px] text-muted tabular-nums">{{ WIDTH_LABELS[wg.w] }}</span>
                        <button class="rounded-md border border-line bg-surface p-1 hover:bg-hover disabled:opacity-40" title="Plus large"
                            :disabled="!canResize(i, 1)" @click="resize(i, 1)"><Plus class="size-3.5" /></button>
                        <button v-if="wg.def.config" class="ml-1 rounded-md border border-line bg-surface p-1 hover:bg-hover" title="Réglages du widget"
                            @click="configure(i)"><Settings2 class="size-3.5" /></button>
                        <button class="ml-1 rounded-md border border-line bg-surface p-1 text-bad hover:bg-hover" title="Retirer du tableau de bord"
                            @click="remove(i)"><X class="size-3.5" /></button>
                    </div>
                </div>
            </div>
        </div>
        <EmptyState v-else :icon="LayoutDashboard" title="Tableau de bord vide"
            text="Cliquez sur « Personnaliser » puis « Ajouter un widget », ou revenez à la disposition par défaut." />
    </div>

    <Modal :open="adding" title="Ajouter un widget" @close="adding = false">
        <ul class="divide-y divide-line">
            <li v-for="w in hidden" :key="w.id">
                <button class="flex w-full items-center gap-3 rounded-lg px-2 py-2.5 text-left hover:bg-hover" @click="add(w)">
                    <span class="grid size-9 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary"><component :is="w.icon" class="size-4" /></span>
                    <span class="min-w-0">
                        <span class="block text-sm font-medium">{{ w.title }}</span>
                        <span class="block text-xs text-muted">{{ w.description }}</span>
                    </span>
                </button>
            </li>
        </ul>
    </Modal>
    <Modal :open="!!configuring" :title="configuring ? configuring.def.title : ''" width="max-w-xl" @close="configuring = null">
        <component :is="configuring.def.config" v-if="configuring" v-model="configuring.cfg" />
        <template #footer>
            <Button variant="ghost" @click="configuring = null">Annuler</Button>
            <Button variant="primary" :disabled="!configuring?.def.ready(configuring.cfg)" @click="applyConfig">
                {{ configuring?.index === null ? 'Ajouter' : 'Enregistrer' }}
            </Button>
        </template>
    </Modal>
    <Modal :open="!!saveAs" title="Enregistrer le tableau de bord" @close="saveAs = null">
        <form v-if="saveAs" class="space-y-3" @submit.prevent="submitSaveAs">
            <label class="block"><span class="nm-label">Nom</span><input v-model="saveAs.name" class="nm-input" maxlength="100" required autofocus /></label>
            <label v-if="isAdmin" class="flex items-center gap-2 text-sm"><input v-model="saveAs.shared" type="checkbox" /> Partager avec tous les utilisateurs (lecture seule, utilisable comme modèle)</label>
        </form>
        <template #footer>
            <Button variant="ghost" @click="saveAs = null">Annuler</Button>
            <Button variant="primary" :disabled="!saveAs?.name?.trim()" @click="submitSaveAs">Enregistrer</Button>
        </template>
    </Modal>
    <Modal :open="!!settings" :title="board ? `Réglages · ${board.name}` : ''" @close="settings = null">
        <div v-if="settings" class="space-y-4">
            <label class="block"><span class="nm-label">Nom</span><input v-model="settings.name" class="nm-input" maxlength="100" /></label>
            <label v-if="isAdmin" class="flex items-center gap-2 text-sm"><input v-model="settings.shared" type="checkbox" /> Partager avec tous les utilisateurs (lecture seule, utilisable comme modèle)</label>
            <div v-if="isAdmin">
                <span class="nm-label">Lien public (sans authentification)</span>
                <template v-if="settings.public_url">
                    <div class="flex items-center gap-2">
                        <input :value="settings.public_url" class="nm-input nm-mono flex-1 text-xs" readonly @focus="$event.target.select()" />
                        <Button size="sm" :icon="Copy" @click="copyLink">Copier</Button>
                    </div>
                    <label class="mt-2 flex items-center gap-2 text-sm"><input v-model="settings.show_clients" type="checkbox" /> Afficher les clients : nom et IP de ce qui est branché sur un port, dans la fenêtre de trafic</label>
                    <p class="mt-1 text-xs text-muted">Toute personne qui a ce lien voit ce tableau, rafraîchi en continu, sans se connecter. Ajouter <span class="nm-mono">?theme=dark</span> ou <span class="nm-mono">?theme=light</span> pour imposer le thème.</p>
                    <div class="mt-2 flex gap-2">
                        <Button size="sm" variant="ghost" :icon="RotateCcw" title="Nouveau lien ; l'ancien ne fonctionne plus" @click="setPublic(true)">Nouveau lien</Button>
                        <Button size="sm" variant="ghost" :icon="X" @click="setPublic(false)">Retirer le lien</Button>
                    </div>
                </template>
                <Button v-else size="sm" :icon="Link2" @click="setPublic(true)">Créer un lien public</Button>
            </div>
        </div>
        <template #footer>
            <Button variant="danger" :icon="Trash2" class="mr-auto" @click="deleteBoard">Supprimer</Button>
            <Button variant="ghost" @click="settings = null">Annuler</Button>
            <Button variant="primary" :disabled="!settings?.name?.trim()" @click="saveSettings">Enregistrer</Button>
        </template>
    </Modal>
    <DeviceDrawer :device-id="drawer" @close="drawer = null" />
    <PortHistoryModal :interface-id="portHistory" @close="portHistory = null" @device="(id) => { portHistory = null; drawer = id; }" />
</template>
