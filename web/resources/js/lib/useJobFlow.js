import { computed, ref } from 'vue';
import { router, usePage } from '@inertiajs/vue3';
import { errorMessage, http, pollJob } from './api';
import { toastError, toastSuccess } from './toasts';

/**
 * Réglage global « Appliquer sans prévisualisation » (Paramètres → Général). Lu à chaque action.
 */
export function useSkipPreview() {
    const page = usePage();
    return computed(() => !!page.props.app?.skipPreview);
}

/**
 * Cycle « prévisualiser → appliquer » d'une modification exécutée par le moteur.
 * state : idle | previewing | preview | applying | done | error
 *
 * La requête reçoit `dryRun` (true : prévisualisation). Avec le réglage « Appliquer sans prévisualisation »,
 * elle est appelée avec false et la modification est appliquée directement ; une requête qui ne sait faire
 * qu'une prévisualisation (tâche revenue en dry_run) est confirmée aussitôt.
 *
 * Garde-fou (port montant / trunk, vu par netManager ou par l'équipement) : avec `forceable`, une demande de
 * confirmation s'affiche aussitôt et, si l'opérateur accepte, la requête est relancée avec `forced` = true
 * (2e argument, à reporter dans `force`). Sinon, la case « Je confirme… » du formulaire reste la voie.
 * `forceWarning` : conséquence rappelée dans cette demande (par défaut, celle d'un port montant).
 */
export function useJobFlow({
    successMessage = 'Modification appliquée.', reloadOnly = null, onApplied, forceable = false,
    forceWarning = 'Le modifier peut couper les équipements situés derrière ce port.',
} = {}) {
    const skip = useSkipPreview();
    const label = computed(() => (skip.value ? 'Appliquer' : 'Prévisualiser'));
    const state = ref('idle');
    const changes = ref([]);
    const error = ref(null);
    const needsForce = ref(false);
    const previewJob = ref(null);

    function reset() {
        state.value = 'idle';
        changes.value = [];
        error.value = null;
        previewJob.value = null;
    }

    // garde-fou rencontré : confirmation proposée tout de suite, puis même requête relancée avec force
    function confirmForce(request, forced) {
        if (!forceable || forced || !needsForce.value) return false;
        const ok = window.confirm(`${error.value}\n\n${forceWarning}\n`
            + `${skip.value ? 'Appliquer' : 'Prévisualiser'} quand même ?`);
        if (ok) preview(request, true);
        return ok;
    }

    async function preview(request, forced = false) {
        state.value = 'previewing';
        error.value = null;
        needsForce.value = false;
        if (skip.value) return direct(request, forced);
        try {
            const { data } = await request(true, forced);
            const job = await pollJob(data.job.id);
            if (job.status === 'failed') {
                // garde-fou du moteur (port montant détecté par l'équipement) : confirmation renforcée proposée
                if (job.result?.guardrail) needsForce.value = true;
                throw new Error(job.error || 'Prévisualisation en échec');
            }
            previewJob.value = job;
            changes.value = job.result?.changes || [];
            state.value = 'preview';
        } catch (e) {
            const errs = e?.response?.data?.errors;
            if (errs?.force) needsForce.value = true;  // garde-fou côté site (port montant connu de netManager)
            error.value = errorMessage(e);
            state.value = 'error';
            confirmForce(request, forced);
        }
    }

    function applied(job) {
        state.value = 'done';
        toastSuccess(successMessage);
        router.reload(reloadOnly ? { only: reloadOnly } : {});
        onApplied?.(job);
    }

    async function apply() {
        if (!previewJob.value) return;
        state.value = 'applying';
        try {
            const { data } = await http.post(`/jobs/${previewJob.value.id}/confirm`);
            const job = await pollJob(data.job.id, { timeout: 300000 });
            if (job.status === 'failed') throw new Error(job.error || 'Application en échec');
            applied(job);
        } catch (e) {
            error.value = errorMessage(e);
            state.value = 'error';
            toastError(error.value);
        }
    }

    // application directe, sans prévisualisation (réglage global)
    async function direct(request, forced = false) {
        try {
            const { data } = await request(false, forced);
            const job = await pollJob(data.job.id, { timeout: 300000 });
            if (job.status === 'failed') {
                if (job.result?.guardrail) needsForce.value = true;
                throw new Error(job.error || 'Application en échec');
            }
            changes.value = job.result?.changes || [];
            if (job.payload?.dry_run) {
                // la requête n'a produit qu'une prévisualisation : confirmée aussitôt
                previewJob.value = job;
                if (!changes.value.length) { state.value = 'preview'; return; }
                return apply();
            }
            applied(job);
        } catch (e) {
            const errs = e?.response?.data?.errors;
            if (errs?.force) needsForce.value = true;
            error.value = errorMessage(e);
            state.value = 'error';
            confirmForce(request, forced);
        }
    }

    return { state, changes, error, needsForce, preview, apply, reset, skip, label };
}

/** Lance une tâche directe (sans prévisualisation) et notifie le résultat. */
export async function runJob(request, { pending, success, reload = true } = {}) {
    try {
        const { data } = await request();
        const job = await pollJob(data.job.id, { timeout: 300000 });
        if (job.status === 'failed') throw new Error(job.error || 'Tâche en échec');
        if (success) toastSuccess(typeof success === 'function' ? success(job) : success);
        if (reload) router.reload();
        return job;
    } catch (e) {
        toastError(errorMessage(e));
        if (reload) router.reload();
        return null;
    } finally {
        pending?.();
    }
}
