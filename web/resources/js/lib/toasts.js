import { reactive } from 'vue';

export const toasts = reactive([]);
let seq = 0;
const shownFlash = new Set(); // messages de session déjà affichés (identifiant fourni par le serveur)

/** Message de session (flash) : affiché une seule fois par identifiant. */
export function toastFlash(flash) {
    if (!flash?.id || shownFlash.has(flash.id)) return;
    shownFlash.add(flash.id);
    if (flash.success) toastSuccess(flash.success);
    if (flash.error) toastError(flash.error);
}

export function toast(message, tone = 'info', timeout = 5000) {
    const id = ++seq;
    toasts.push({ id, message, tone });
    if (timeout) setTimeout(() => dismiss(id), timeout);
    return id;
}

export function dismiss(id) {
    const i = toasts.findIndex((t) => t.id === id);
    if (i >= 0) toasts.splice(i, 1);
}

export const toastSuccess = (m) => toast(m, 'success');
export const toastError = (m) => toast(m, 'error', 9000);
