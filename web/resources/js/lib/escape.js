import { onBeforeUnmount, watch } from 'vue';

/**
 * Touche Échap : ferme la fenêtre ouverte la plus récente (boîte de dialogue au-dessus d'un panneau, etc.),
 * une seule par appui. Chaque fenêtre s'inscrit à son ouverture et se retire à sa fermeture.
 */
const stack = [];

if (typeof window !== 'undefined') {
    window.addEventListener('keydown', (e) => {
        if (e.key !== 'Escape' || e.defaultPrevented || !stack.length) return;
        // un sélecteur natif ouvert (liste déroulante) ou une saisie IME gère Échap lui-même
        if (e.isComposing) return;
        e.preventDefault();
        e.stopPropagation();
        stack[stack.length - 1].close();
    }, true);
}

/** open : getter booléen ; close : fonction de fermeture. */
export function useEscape(open, close) {
    const entry = { close };
    const remove = () => {
        const i = stack.indexOf(entry);
        if (i >= 0) stack.splice(i, 1);
    };
    watch(open, (v) => {
        remove();
        if (v) stack.push(entry);
    }, { immediate: true });
    onBeforeUnmount(remove);
}
