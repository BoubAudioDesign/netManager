import { ref, watch } from 'vue';

function load(id) {
    try {
        return JSON.parse(localStorage.getItem(`nm-collapse:${id}`) || '[]');
    } catch {
        return [];
    }
}

/**
 * Sections repliables d'une liste regroupée : sections repliées mémorisées dans le navigateur (par liste).
 * Pendant une recherche (`expandWhen` vrai), toutes les sections sont dépliées pour ne masquer aucun résultat.
 * @param {string} id identifiant de la liste (ex. « clients »)
 * @param {{ expandWhen?: () => any }} options
 */
export function useCollapse(id, { expandWhen = () => false } = {}) {
    const collapsed = ref(new Set(load(id).map(String)));
    watch(collapsed, (s) => {
        try {
            localStorage.setItem(`nm-collapse:${id}`, JSON.stringify([...s]));
        } catch {
            // stockage indisponible : l'état reste valable pour la page
        }
    });
    const isCollapsed = (key) => !expandWhen() && collapsed.value.has(String(key));
    function toggle(key) {
        const s = new Set(collapsed.value);
        s.has(String(key)) ? s.delete(String(key)) : s.add(String(key));
        collapsed.value = s;
    }
    /** Tout replier si au moins une section est dépliée, sinon tout déplier. */
    function toggleAll(keys) {
        const all = keys.map(String);
        collapsed.value = all.some((k) => !collapsed.value.has(k)) ? new Set(all) : new Set();
    }
    return { isCollapsed, toggle, toggleAll };
}
