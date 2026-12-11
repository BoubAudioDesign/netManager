import { computed, reactive, ref, unref, watch } from 'vue';
import { usePage } from '@inertiajs/vue3';
import { errorMessage, http } from './api';
import { toastError } from './toasts';

const collator = new Intl.Collator('fr', { numeric: true, sensitivity: 'base' });

/** Valeur triable : nombres, booléens et dates comparés comme tels, le reste en ordre « naturel »
 * (192.168.0.15 avant 192.168.0.100, GigabitEthernet1/0/9 avant 1/0/10). */
function compare(a, b) {
    const empty = (v) => v === null || v === undefined || v === '';
    if (empty(a) || empty(b)) return empty(a) === empty(b) ? 0 : empty(a) ? 1 : -1; // vides toujours en dernier
    if (typeof a === 'number' && typeof b === 'number') return a - b;
    if (typeof a === 'boolean' && typeof b === 'boolean') return a === b ? 0 : a ? -1 : 1;
    if (Array.isArray(a) || Array.isArray(b)) return compare([].concat(a)[0], [].concat(b)[0]);
    return collator.compare(String(a), String(b));
}

function read(row, key) {
    if (typeof key === 'function') return key(row);
    return String(key).split('.').reduce((o, k) => (o == null ? o : o[k]), row);
}

function load(id) {
    try {
        return JSON.parse(localStorage.getItem(`nm-sort:${id}`) || 'null');
    } catch {
        return null;
    }
}

function save(id, value) {
    try {
        value ? localStorage.setItem(`nm-sort:${id}`, JSON.stringify(value)) : localStorage.removeItem(`nm-sort:${id}`);
    } catch {
        // stockage indisponible (navigation privée…) : le tri reste valable pour la page
    }
}

/** Ordres manuels (glisser-déplacer) de l'utilisateur, par tableau : [id du tableau] → [identifiants des lignes]. */
const orders = reactive({});

const DROP_BEFORE = 'shadow-[inset_0_2px_0_var(--nm-primary)]';
const DROP_AFTER = 'shadow-[inset_0_-2px_0_var(--nm-primary)]';

/**
 * Tri d'une liste par colonne, croissant puis décroissant puis ordre d'origine.
 * Avec { reorder: true }, l'« ordre d'origine » est l'ordre manuel de l'utilisateur : sans tri actif, les
 * lignes se déplacent par glisser-déplacer (attributs de ligne : v-bind="sort.dragRow(row)") ; l'ordre est
 * enregistré pour l'utilisateur (table user_list_orders) et repris à l'affichage. Les lignes absentes de
 * l'ordre enregistré (nouvelles) viennent après, dans l'ordre d'origine.
 * @param {import('vue').Ref<Array>|Array|Function} items liste (ref, computed ou fonction)
 * @param {string} id identifiant du tableau (mémorisation du tri dans le navigateur)
 * @param {Object<string, string|Function>} columns colonne → chemin (« device.name ») ou fonction d'accès
 * @param {{reorder?: boolean, rowKey?: string|Function}} options ordre manuel ; identifiant des lignes (« id »)
 */
export function useSort(items, id, columns = {}, { reorder = false, rowKey = 'id' } = {}) {
    if (reorder && !(id in orders)) {
        try {
            orders[id] = (usePage().props.listOrders || {})[id] || [];
        } catch {
            orders[id] = [];
        }
    }
    const rowId = (row) => String(read(row, rowKey));
    const saved = load(id);
    const key = ref(saved?.key ?? null);
    const dir = ref(saved?.dir ?? 'asc');
    watch([key, dir], () => save(id, key.value ? { key: key.value, dir: dir.value } : null));

    const rows = computed(() => {
        const list = typeof items === 'function' ? items() : unref(items) || [];
        if (!key.value) {
            const order = reorder ? orders[id] : null;
            if (!order?.length) return list;
            const rank = new Map(order.map((k, i) => [k, i]));
            return list
                .map((row, i) => ({ row, i, r: rank.get(rowId(row)) ?? Infinity }))
                .sort((x, y) => (x.r === y.r ? x.i - y.i : x.r - y.r))
                .map((x) => x.row);
        }
        const accessor = columns[key.value] ?? key.value;
        const sign = dir.value === 'asc' ? 1 : -1;
        return list
            .map((row, i) => ({ row, i, v: read(row, accessor) }))
            .sort((x, y) => {
                const empty = (v) => v === null || v === undefined || v === '';
                if (empty(x.v) !== empty(y.v)) return empty(x.v) ? 1 : -1; // vides en dernier, quel que soit le sens
                return sign * compare(x.v, y.v) || x.i - y.i;
            })
            .map((x) => x.row);
    });

    function toggle(k) {
        if (key.value !== k) {
            key.value = k;
            dir.value = 'asc';
        } else if (dir.value === 'asc') {
            dir.value = 'desc';
        } else {
            key.value = null; // troisième clic : ordre d'origine
        }
    }

    // ------------------------------------------------------------ ordre manuel (glisser-déplacer)
    const drag = reactive({ from: null, over: null, after: false });
    const canReorder = computed(() => reorder && !key.value);
    const manual = computed(() => reorder && (orders[id] || []).length > 0);

    function persist(ids) {
        orders[id] = ids;
        http.put(`/me/list-orders/${encodeURIComponent(id)}`, { ids }).catch((e) => toastError(errorMessage(e)));
    }

    /** Déplace la ligne « from » avant (ou après) la ligne « to ». Les lignes masquées (filtre, onglet) gardent
     * leur place relative dans l'ordre enregistré. */
    function move(from, to, after = false) {
        if (from === null || to === null || from === to) return;
        const visible = rows.value.map(rowId);
        const ids = [...(orders[id] || [])];
        for (const k of visible) if (!ids.includes(k)) ids.push(k);
        ids.splice(ids.indexOf(from), 1);
        ids.splice(ids.indexOf(to) + (after ? 1 : 0), 0, from);
        persist(ids);
    }

    function resetOrder() {
        persist([]);
    }

    function endDrag() {
        drag.from = drag.over = null;
    }

    /** Attributs d'une ligne déplaçable (v-bind) ; rien quand un tri par colonne est actif. */
    function dragRow(row) {
        if (!canReorder.value) return {};
        const k = rowId(row);
        return {
            draggable: 'true',
            title: 'Glisser pour réordonner',
            class: [drag.from === k && 'opacity-40', drag.from !== null && drag.over === k && drag.from !== k && (drag.after ? DROP_AFTER : DROP_BEFORE)],
            onDragstart: (e) => {
                drag.from = k;
                e.dataTransfer.effectAllowed = 'move';
                e.dataTransfer.setData('text/plain', k);
            },
            onDragover: (e) => {
                if (drag.from === null) return;
                e.preventDefault();
                const r = e.currentTarget.getBoundingClientRect();
                drag.over = k;
                drag.after = e.clientY > r.top + r.height / 2;
            },
            onDrop: (e) => {
                e.preventDefault();
                move(drag.from, k, drag.after);
                endDrag();
            },
            onDragend: endDrag,
        };
    }

    return { rows, key, dir, toggle, canReorder, manual, move, resetOrder, dragRow };
}
