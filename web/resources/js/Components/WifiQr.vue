<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue';
import QRCode from 'qrcode';
import { Download, Maximize, Printer, RotateCcw } from 'lucide-vue-next';
import Modal from './ui/Modal.vue';
import Button from './ui/Button.vue';
import Field from './ui/Field.vue';
import Toggle from './ui/Toggle.vue';
import { http, errorMessage } from '../lib/api';

/**
 * QR code de connexion à un réseau wifi, en image PNG pour vidéoprojecteur / télévision.
 * Nom, SSID et clé en clair ; textes, champs affichés, couleurs et format personnalisables (mémorisés
 * dans le navigateur, par réseau).
 */
const props = defineProps({ network: { type: Object, default: null } });
const emit = defineEmits(['close']);

const FORMATS = {
    '1920x1080': 'Full HD 1920 × 1080 (TV, vidéoprojecteur)',
    '3840x2160': '4K 3840 × 2160',
    '1280x720': 'HD 1280 × 720',
    '1080x1920': 'Portrait 1080 × 1920 (écran vertical)',
    '2480x3508': 'A4 portrait (impression 300 dpi)',
    '3508x2480': 'A4 paysage (impression 300 dpi)',
    '3508x4961': 'A3 portrait (impression 300 dpi)',
    '4961x3508': 'A3 paysage (impression 300 dpi)',
};
const THEMES = {
    dark: { label: 'Sombre', bg: '#0f172a', fg: '#ffffff', accent: '#38bdf8', muted: '#94a3b8' },
    light: { label: 'Clair', bg: '#ffffff', fg: '#0f172a', accent: '#2563eb', muted: '#64748b' },
    contrast: { label: 'Contraste élevé', bg: '#000000', fg: '#ffffff', accent: '#facc15', muted: '#d4d4d4' },
};

const data = ref(null);
const error = ref('');
const canvas = ref(null);
const stage = ref(null);
const opts = reactive({});

function defaults(d) {
    return {
        title: 'Connexion au Wi-Fi',
        message: "Scannez le QR code avec l'appareil photo de votre téléphone",
        footer: '',
        showName: true, nameLabel: 'Réseau', nameText: d?.name || '',
        showSsid: true, ssidLabel: 'Nom du Wi-Fi (SSID)',
        showKey: true, keyLabel: 'Mot de passe',
        theme: 'dark', bg: THEMES.dark.bg, fg: THEMES.dark.fg, accent: THEMES.dark.accent,
        format: '1920x1080',
    };
}
const storageKey = computed(() => (props.network ? `nm-wifiqr:${props.network.id}` : ''));
function loadOpts(d) {
    let saved = {};
    try {
        saved = JSON.parse(localStorage.getItem(storageKey.value) || '{}');
    } catch {
        saved = {};
    }
    Object.assign(opts, defaults(d), saved);
}
function reset() {
    Object.assign(opts, defaults(data.value));
}

watch(() => props.network?.id, async (id) => {
    data.value = null;
    error.value = '';
    if (!id) return;
    try {
        const res = await http.get(`/wifi/networks/${id}/qr`);
        data.value = res.data;
        loadOpts(res.data);
        await nextTick();
        draw();
    } catch (e) {
        error.value = errorMessage(e);
    }
}, { immediate: true });

watch(opts, () => {
    try {
        if (storageKey.value) localStorage.setItem(storageKey.value, JSON.stringify(opts));
    } catch {
        // stockage indisponible : réglages valables pour la session
    }
    draw();
}, { deep: true });

function setTheme(key) {
    opts.theme = key;
    if (THEMES[key]) Object.assign(opts, { bg: THEMES[key].bg, fg: THEMES[key].fg, accent: THEMES[key].accent });
}

/** Chaîne normalisée « WIFI: » (caractères spéciaux \ ; , : " échappés). */
const wifiString = computed(() => {
    if (!data.value) return '';
    const esc = (s) => String(s ?? '').replace(/([\\;,:"])/g, '\\$1');
    const open = data.value.security === 'open' || !data.value.passphrase;
    return `WIFI:T:${open ? 'nopass' : 'WPA'};S:${esc(data.value.ssid)};${open ? '' : `P:${esc(data.value.passphrase)};`}${data.value.hidden ? 'H:true;' : ''};`;
});

function mutedColor() {
    return THEMES[opts.theme]?.muted || opts.fg;
}

/** Police réduite jusqu'à ce que le texte tienne dans la largeur. */
function fit(ctx, text, maxWidth, size, weight = 700, family = 'system-ui, -apple-system, "Segoe UI", sans-serif') {
    let s = size;
    do {
        ctx.font = `${weight} ${s}px ${family}`;
        if (ctx.measureText(text).width <= maxWidth) break;
        s -= Math.max(1, size * 0.04);
    } while (s > size * 0.35);
    return s;
}

function draw() {
    const c = canvas.value;
    if (!c || !data.value) return;
    const [W, H] = opts.format.split('x').map(Number);
    c.width = W;
    c.height = H;
    const ctx = c.getContext('2d');
    const portrait = H > W;
    const unit = Math.min(W, H);
    const m = unit * 0.07;

    ctx.fillStyle = opts.bg;
    ctx.fillRect(0, 0, W, H);
    ctx.textBaseline = 'top';

    // titre + message
    ctx.fillStyle = opts.fg;
    ctx.textAlign = portrait ? 'center' : 'left';
    const tx = portrait ? W / 2 : m;
    const titleSize = fit(ctx, opts.title, W - 2 * m, unit * 0.085);
    ctx.fillText(opts.title, tx, m);
    let y = m + titleSize * 1.25;
    if (opts.message) {
        ctx.fillStyle = mutedColor();
        const ms = fit(ctx, opts.message, W - 2 * m, unit * 0.036, 400);
        ctx.fillText(opts.message, tx, y);
        y += ms * 1.8;
    }

    // QR code sur carte blanche (lisible quel que soit le thème)
    const qr = QRCode.create(wifiString.value, { errorCorrectionLevel: 'M' });
    const n = qr.modules.size;
    const card = portrait ? Math.min(W - 2 * m, H * 0.42) : Math.min(H - y - m, W * 0.42);
    const cx = portrait ? (W - card) / 2 : m;
    const cy = y;
    const pad = card * 0.06;
    const cell = Math.floor((card - 2 * pad) / n);
    const qrSize = cell * n;
    ctx.fillStyle = '#ffffff';
    const r = card * 0.05;
    ctx.beginPath();
    ctx.roundRect(cx, cy, card, card, r);
    ctx.fill();
    const ox = cx + (card - qrSize) / 2;
    const oy = cy + (card - qrSize) / 2;
    ctx.fillStyle = '#000000';
    for (let row = 0; row < n; row++) {
        for (let col = 0; col < n; col++) {
            if (qr.modules.get(row, col)) ctx.fillRect(ox + col * cell, oy + row * cell, cell, cell);
        }
    }

    // informations en clair
    const fields = [];
    const open = data.value.security === 'open' || !data.value.passphrase;
    if (opts.showName && opts.nameText) fields.push([opts.nameLabel, opts.nameText, false]);
    if (opts.showSsid) fields.push([opts.ssidLabel, data.value.ssid, false]);
    if (opts.showKey) fields.push([opts.keyLabel, open ? 'Réseau ouvert (sans mot de passe)' : data.value.passphrase, !open]);

    let fx, fy, fw;
    if (portrait) {
        fx = W / 2; fy = cy + card + m * 0.8; fw = W - 2 * m;
        ctx.textAlign = 'center';
    } else {
        fx = cx + card + m; fw = W - fx - m;
        ctx.textAlign = 'left';
        const block = fields.length * unit * 0.13;
        fy = cy + Math.max(0, (card - block) / 2);
    }
    for (const [label, value, mono] of fields) {
        ctx.fillStyle = opts.accent;
        const ls = fit(ctx, label.toUpperCase(), fw, unit * 0.03, 600);
        ctx.fillText(label.toUpperCase(), fx, fy);
        fy += ls * 1.35;
        ctx.fillStyle = opts.fg;
        const family = mono ? 'ui-monospace, "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace' : undefined;
        const vs = fit(ctx, value, fw, unit * 0.06, 700, family);
        ctx.fillText(value, fx, fy);
        fy += vs * 1.9;
    }

    // pied de page
    if (opts.footer) {
        ctx.fillStyle = mutedColor();
        ctx.textAlign = portrait ? 'center' : 'right';
        ctx.textBaseline = 'bottom';
        fit(ctx, opts.footer, W - 2 * m, unit * 0.03, 400);
        ctx.fillText(opts.footer, portrait ? W / 2 : W - m, H - m * 0.6);
    }
}

function download() {
    canvas.value?.toBlob((blob) => {
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `wifi-${(data.value?.ssid || 'reseau').replace(/[^\w.-]+/g, '_')}-${opts.format}.png`;
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    }, 'image/png');
}

// formats papier : impression proposée (taille de page imposée, image pleine page)
const PRINT = {
    '2480x3508': 'A4 portrait', '3508x2480': 'A4 landscape',
    '3508x4961': 'A3 portrait', '4961x3508': 'A3 landscape',
};
const printable = computed(() => PRINT[opts.format] || null);

/** Impression via un cadre caché : pas de fenêtre surgissante bloquée, page au format exact, sans marges. */
function print() {
    if (!canvas.value || !printable.value) return;
    const url = canvas.value.toDataURL('image/png');
    const frame = document.createElement('iframe');
    frame.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden';
    document.body.appendChild(frame);
    const doc = frame.contentDocument;
    doc.open();
    doc.write(`<!doctype html><html><head><title>Wi-Fi ${data.value?.ssid || ''}</title><style>
        @page { size: ${printable.value}; margin: 0; }
        html, body { margin: 0; padding: 0; background: #fff; }
        img { display: block; width: 100vw; height: 100vh; object-fit: contain; }
        </style></head><body><img alt="" src="${url}"></body></html>`);
    doc.close();
    const img = doc.querySelector('img');
    const go = () => {
        frame.contentWindow.focus();
        frame.contentWindow.print();
        setTimeout(() => frame.remove(), 1000); // après la boîte de dialogue d'impression
    };
    img.complete ? go() : img.addEventListener('load', go, { once: true });
}

function fullscreen() {
    stage.value?.requestFullscreen?.();
}
</script>

<template>
    <Modal :open="!!network" :title="network ? `QR code de connexion — ${network.ssid}` : ''" width="max-w-5xl" @close="emit('close')">
        <p v-if="error" class="rounded-lg bg-bad/10 p-3 text-sm text-bad">{{ error }}</p>
        <p v-else-if="!data" class="text-sm text-muted">Chargement…</p>
        <div v-else class="grid gap-5 lg:grid-cols-[1fr_20rem]">
            <div class="space-y-2">
                <div ref="stage" class="grid place-items-center rounded-lg border border-line bg-black/80 [&:fullscreen]:rounded-none [&:fullscreen]:border-0 [&:fullscreen]:bg-black">
                    <canvas ref="canvas" class="max-h-[60vh] w-full object-contain [:fullscreen_&]:max-h-screen [:fullscreen_&]:h-screen" />
                </div>
                <p class="text-xs text-muted">
                    Compatible avec l'appareil photo des iPhone et Android récents. La clé apparaît en clair sur l'image :
                    à n'afficher que là où elle peut être vue.
                </p>
            </div>

            <div class="space-y-4 text-sm">
                <Field label="Format">
                    <select v-model="opts.format" class="nm-input">
                        <option v-for="(label, key) in FORMATS" :key="key" :value="key">{{ label }}</option>
                    </select>
                    <p v-if="printable && ['dark', 'contrast'].includes(opts.theme)" class="mt-1.5 text-xs text-muted">
                        Fond sombre : beaucoup d'encre à l'impression.
                        <button type="button" class="text-primary hover:underline" @click="setTheme('light')">Passer en thème clair</button>
                    </p>
                </Field>
                <Field label="Titre"><input v-model="opts.title" class="nm-input" /></Field>
                <Field label="Message"><input v-model="opts.message" class="nm-input" /></Field>

                <div class="space-y-2 rounded-lg border border-line p-3">
                    <Toggle v-model="opts.showName" label="Nom interne" />
                    <div v-if="opts.showName" class="grid grid-cols-2 gap-2">
                        <input v-model="opts.nameLabel" class="nm-input" placeholder="Libellé" />
                        <input v-model="opts.nameText" class="nm-input" placeholder="Texte affiché" />
                    </div>
                    <Toggle v-model="opts.showSsid" label="SSID" />
                    <input v-if="opts.showSsid" v-model="opts.ssidLabel" class="nm-input" placeholder="Libellé" />
                    <Toggle v-model="opts.showKey" label="Clé (mot de passe)" />
                    <input v-if="opts.showKey" v-model="opts.keyLabel" class="nm-input" placeholder="Libellé" />
                </div>

                <Field label="Pied de page (facultatif)"><input v-model="opts.footer" class="nm-input" placeholder="ex. nom du lieu, contact…" /></Field>

                <div>
                    <div class="nm-label">Couleurs</div>
                    <div class="flex flex-wrap gap-1.5">
                        <button v-for="(t, key) in THEMES" :key="key" type="button" @click="setTheme(key)"
                            :class="['rounded-md border px-2.5 py-1 text-xs', opts.theme === key ? 'border-primary text-primary' : 'border-line text-muted hover:text-fg']">
                            {{ t.label }}
                        </button>
                    </div>
                    <div class="mt-2 grid grid-cols-3 gap-2 text-xs text-muted">
                        <label class="flex items-center gap-1.5">Fond <input v-model="opts.bg" type="color" class="h-7 w-10" @input="opts.theme = 'custom'" /></label>
                        <label class="flex items-center gap-1.5">Texte <input v-model="opts.fg" type="color" class="h-7 w-10" @input="opts.theme = 'custom'" /></label>
                        <label class="flex items-center gap-1.5">Accent <input v-model="opts.accent" type="color" class="h-7 w-10" @input="opts.theme = 'custom'" /></label>
                    </div>
                </div>
            </div>
        </div>

        <template #footer>
            <Button variant="ghost" :icon="RotateCcw" :disabled="!data" @click="reset">Réinitialiser</Button>
            <div class="flex-1" />
            <Button v-if="printable" :icon="Printer" :disabled="!data" @click="print" :title="`Imprimer au format ${printable.replace('landscape', 'paysage')}`">Imprimer</Button>
            <Button v-else :icon="Maximize" :disabled="!data" @click="fullscreen">Plein écran</Button>
            <Button variant="primary" :icon="Download" :disabled="!data" @click="download">Télécharger le PNG</Button>
        </template>
    </Modal>
</template>
