<script setup>
import { Link } from '@inertiajs/vue3';
import { KIND_LABELS, useCatalog } from '../../lib/traffic';

/** Réglage du widget « Liaison » : choix parmi les liaisons suivies (page Trafic). */
const cfg = defineModel({ type: Object, required: true });
const catalog = useCatalog();
</script>

<template>
    <div v-if="catalog" class="space-y-2">
        <ul v-if="catalog.links.length" class="divide-y divide-line rounded-lg border border-line">
            <li v-for="l in catalog.links" :key="l.id">
                <label class="flex cursor-pointer items-center gap-3 px-3 py-2 hover:bg-hover">
                    <input type="radio" :checked="cfg.link_id === l.id" @change="cfg = { ...cfg, link_id: l.id }" />
                    <span class="min-w-0">
                        <span class="block truncate text-sm">{{ l.name }}</span>
                        <span class="block truncate text-xs text-muted">{{ KIND_LABELS[l.kind] }}<template v-if="l.interface"> · {{ l.interface.device }} · {{ l.interface.name }}</template></span>
                    </span>
                </label>
            </li>
        </ul>
        <p class="text-xs text-muted">
            {{ catalog.links.length ? 'Autre liaison :' : 'Aucune liaison suivie pour l\'instant :' }}
            <Link href="/traffic" class="text-primary hover:underline">ajoutez-la dans la page Trafic</Link>.
        </p>
    </div>
    <p v-else class="text-sm text-muted">Chargement…</p>
</template>
