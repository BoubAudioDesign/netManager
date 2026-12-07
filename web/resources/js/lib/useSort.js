import { computed, ref, unref, watch } from 'vue';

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

/**
 * Tri d'une liste par colonne, croissant puis décroissant puis ordre d'origine.
 * @param {import('vue').Ref<Array>|Array|Function} items liste (ref, computed ou fonction)
 * @param {string} id identifiant du tableau (mémorisation du tri dans le navigateur)
 * @param {Object<string, string|Function>} columns colonne → chemin (« device.name ») ou fonction d'accès
 */
export function useSort(items, id, columns = {}) {
    const saved = load(id);
    const key = ref(saved?.key ?? null);
    const dir = ref(saved?.dir ?? 'asc');
    watch([key, dir], () => save(id, key.value ? { key: key.value, dir: dir.value } : null));

    const rows = computed(() => {
        const list = typeof items === 'function' ? items() : unref(items) || [];
        if (!key.value) return list;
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

    return { rows, key, dir, toggle };
}
