import { reactive } from 'vue';

export const toasts = reactive([]);
let seq = 0;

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
