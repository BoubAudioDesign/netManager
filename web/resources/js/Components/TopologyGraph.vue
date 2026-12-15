<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import cytoscape from 'cytoscape';
import { isDark, token } from '../lib/theme';
import { colorsVersion } from '../lib/colors';
import { bps } from '../lib/format';
import { buildTree, clientRing, mergeLayout } from '../lib/topologyLayout';

const props = defineProps({
    devices: { type: Array, required: true },
    links: { type: Array, required: true },
    clients: { type: Array, default: () => [] },
    wans: { type: Array, default: () => [] },
    showClients: Boolean,
});
const emit = defineEmits(['select', 'select-client', 'move', 'convert']);
const el = ref(null);
let cy = null;

// Clients placés à la main : décalage par rapport à leur équipement {rx, ry}, mémorisé dans le navigateur (les autres
// restent en couronne automatique). Ancien format {x, y} (absolu) converti au premier affichage.
const MANUAL_KEY = 'nm.topology.clientPositions';
let manual = {};
try { manual = JSON.parse(localStorage.getItem(MANUAL_KEY) || '{}') || {}; } catch { manual = {}; }
function saveManual() {
    try { localStorage.setItem(MANUAL_KEY, JSON.stringify(manual)); } catch { /* stockage indisponible */ }
}

// Pictogrammes (tracés Lucide) encodés en SVG pour les nœuds
const PATHS = {
    router: '<rect width="20" height="8" x="2" y="14" rx="2"/><path d="M6.01 18H6"/><path d="M10.01 18H10"/><path d="M15 10v4"/><path d="M17.84 7.17a4 4 0 0 0-5.66 0"/><path d="M20.66 4.34a8 8 0 0 0-11.31 0"/>',
    switch: '<rect width="20" height="8" x="2" y="2" rx="2"/><rect width="20" height="8" x="2" y="14" rx="2"/><path d="M6 6h.01"/><path d="M6 18h.01"/>',
    ap: '<path d="M12 20h.01"/><path d="M2 8.82a15 15 0 0 1 20 0"/><path d="M5 12.86a10 10 0 0 1 14 0"/><path d="M8.5 16.43a5 5 0 0 1 7 0"/>',
    client: '<path d="M20 16V7a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v9m16 0H4m16 0 1.28 2.55a1 1 0 0 1-.9 1.45H3.62a1 1 0 0 1-.9-1.45L4 16"/>',
    wan: '<path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/>',
    other: '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/>',
};
function icon(role, color) {
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${PATHS[role] || PATHS.other}</svg>`;
    return 'data:image/svg+xml;utf8,' + encodeURIComponent(svg);
}

// Charge d'un sens de la liaison : couleur selon le taux d'utilisation du port (vitesse connue), sinon neutre
function loadColor(v, speed) {
    if (!speed) return token('primary');
    const r = v / (speed * 1e6);
    return r >= 0.7 ? token('load-crit') : r >= 0.3 ? token('load-warn') : token('load-ok');
}
const pct = (v, speed) => (speed ? ` (${Math.round((100 * v) / (speed * 1e6))} %)` : '');

const rate = (v, speed) => `${bps(v)}${pct(v, speed)}`;

/**
 * Données d'une liaison (ou d'un lien WAN) : ports des deux extrémités, remarque, charge (`down` vers la cible,
 * `up` vers la source). Le libellé est composé par `decorate` selon la position des équipements à l'écran.
 */
function edgeData(srcLabel, tgtLabel, note, usage, cut = null) {
    return {
        srcLabel: srcLabel || '', tgtLabel: tgtLabel || '', note: note || '', cut: cut ? 1 : 0, usage: usage && !cut ? 1 : 0,
        down: usage?.down ?? null, up: usage?.up ?? null, speed: usage?.speed ?? null,
        downColor: usage ? loadColor(usage.down, usage.speed) : token('line'),
        upColor: usage ? loadColor(usage.up, usage.speed) : token('line'),
        tip: cut ? `Port coupé : ${cut}` : usage ? `Mesuré sur ${usage.on}${usage.speed ? ` (${usage.speed} Mbit/s)` : ''}` : '',
    };
}

/**
 * Libellé centré, écrit dans le sens de lecture à l'écran : port de l'équipement de gauche, puis celui de droite ;
 * débits « ◂ vers la gauche » et « vers la droite ▸ ». Les deux flèches de charge (liaison superposée `a…`) sont
 * placées de part et d'autre du libellé. Recalculé quand un équipement bouge.
 */
function decorate(edge) {
    const d = edge.data();
    const s = edge.source().position();
    const t = edge.target().position();
    const srcLeft = s.x < t.x || (s.x === t.x && s.y <= t.y);
    const ports = (srcLeft ? [d.srcLabel, d.tgtLabel] : [d.tgtLabel, d.srcLabel]).filter(Boolean).join(' ↔ ');
    const lines = [[ports, d.note].filter(Boolean).join(' · ')];
    if (d.cut) lines.push('port coupé');
    else if (d.usage) {
        const [toLeft, toRight] = srcLeft ? [d.up, d.down] : [d.down, d.up];
        lines.push(`◂ ${rate(toLeft, d.speed)}     ${rate(toRight, d.speed)} ▸`);
    }
    const label = lines.filter(Boolean).join('\n');
    if (label !== d.label) edge.data('label', label);
    const arrows = cy.getElementById(`a${edge.id()}`);
    if (arrows.length) {
        const width = Math.max(...label.split('\n').map((x) => x.length)) * 4.9; // largeur approchée (police 9 px)
        const half = Math.hypot(t.x - s.x, t.y - s.y) / 2;
        arrows.data({ dist: Math.max(0, half - 23 - (width / 2 + 12)), downColor: d.downColor, upColor: d.upColor });
    }
}
const WAN_OFFSET = { x: 0, y: -120 };
let parents = {}; // équipement amont de chaque équipement (arbre de la carte)

/** Équipements en aval de `id` (sous-arbre), qui le suivent quand on le déplace. */
function descendants(id) {
    const out = [];
    const queue = [id];
    while (queue.length) {
        const cur = queue.shift();
        for (const [child, p] of Object.entries(parents)) {
            if (p === cur) { out.push(Number(child)); queue.push(Number(child)); }
        }
    }
    return out;
}

function elements() {
    const primary = token('primary');
    const muted = token('muted');
    const { pos, parent, convert } = mergeLayout(props.devices, props.links);
    parents = parent;
    if (convert.length) emit('convert', convert);
    const nodes = props.devices.map((d) => ({
        data: {
            id: `d${d.id}`, deviceId: d.id, label: d.name, role: d.role,
            status: d.adoption_state === 'pending' ? 'pending' : d.status,
            img: icon(d.role, d.adoption_state === 'pending' ? muted : primary),
        },
        position: pos[d.id],
    }));
    const edges = props.links.map((l) => ({
        data: { id: `l${l.id}`, source: `d${l.source}`, target: `d${l.target}`, logical: l.logical ? 1 : 0,
            ...edgeData(l.source_label, l.target_label, l.label, l.usage, l.cut) },
    }));
    // liens WAN (Internet) : nuage au-dessus du routeur, qui le suit quand on le déplace
    for (const w of props.wans) {
        if (!pos[w.device_id]) continue;
        nodes.push({ position: { x: pos[w.device_id].x + WAN_OFFSET.x, y: pos[w.device_id].y + WAN_OFFSET.y },
            data: { id: `w${w.device_id}`, parentDevice: w.device_id, label: 'Internet', role: 'wan', status: 'wan', img: icon('wan', muted) } });
        edges.push({ data: { id: `lw${w.device_id}`, source: `w${w.device_id}`, target: `d${w.device_id}`, wan: 1,
            ...edgeData('', w.interface, 'WAN', w.usage, w.cut) } });
    }
    // flèches de charge : liaison superposée, même tracé, raccourcie pour que ses deux pointes encadrent le libellé
    for (const e of [...edges]) {
        if (e.data.usage) {
            edges.push({ data: { id: `a${e.data.id}`, source: e.data.source, target: e.data.target, arrow: 1, dist: 0,
                logical: e.data.logical || 0, wan: e.data.wan || 0, downColor: e.data.downColor, upColor: e.data.upColor } });
        }
    }
    if (props.showClients) {
        const perDevice = {};
        for (const c of props.clients) (perDevice[c.device_id] ||= []).push(c);
        for (const c of props.clients) {
            const group = perDevice[c.device_id];
            const center = pos[c.device_id];
            let m = manual[c.id];
            if (m && m.rx === undefined && center) { // ancien format absolu → décalage relatif
                m = manual[c.id] = { rx: m.x - center.x, ry: m.y - center.y };
                saveManual();
            }
            const position = center ? (m ? { x: center.x + m.rx, y: center.y + m.ry } : clientRing(center, group.length, group.indexOf(c))) : undefined;
            // device connu (Authentification réseau) : pictogramme et bordure à la couleur de son groupe
            const color = c.known ? c.known.color || primary : null;
            nodes.push({ position, data: {
                id: `c${c.id}`, clientId: c.id, parentDevice: c.device_id, label: c.alias || c.known?.name || c.hostname || c.ip || c.mac, role: 'client', status: 'client',
                img: icon('client', color || muted), ...(color ? { color } : {}),
            } });
            edges.push({ data: { id: `cl${c.id}`, source: `d${c.device_id}`, target: `c${c.id}`, label: c.connection === 'wifi' ? (c.ssid || 'wifi') : (c.port_number ?? c.interface_name), client: 1 } });
        }
    }
    return [...nodes, ...edges];
}

function style() {
    const surface = token('surface');
    const line = token('line');
    const fg = token('fg');
    const muted = token('muted');
    return [
        { selector: 'node', style: {
            width: 46, height: 46, shape: 'round-rectangle', 'background-color': surface,
            'background-image': 'data(img)', 'background-width': '55%', 'background-height': '55%',
            'border-width': 2, 'border-color': line, label: 'data(label)', color: fg, 'font-size': 11,
            'text-valign': 'bottom', 'text-margin-y': 6, 'font-family': 'Inter, system-ui, sans-serif',
        } },
        { selector: 'node[status = "online"]', style: { 'border-color': token('ok') } },
        { selector: 'node[status = "offline"]', style: { 'border-color': token('bad') } },
        { selector: 'node[status = "pending"]', style: { 'border-style': 'dashed', 'border-color': token('primary') } },
        { selector: 'node[role = "client"]', style: { width: 28, height: 28, shape: 'ellipse', 'font-size': 9, color: muted, 'border-width': 1 } },
        { selector: 'node[role = "client"][color]', style: { 'border-color': 'data(color)', 'border-width': 2, color: fg } },
        { selector: 'node:selected', style: { 'border-color': token('primary'), 'border-width': 3 } },
        { selector: 'edge', style: {
            width: 2, 'line-color': line, 'curve-style': 'straight', label: 'data(label)', 'font-size': 9, color: muted,
            'text-background-color': token('bg'), 'text-background-opacity': 1, 'text-background-padding': 2, 'text-rotation': 'autorotate',
            'text-wrap': 'wrap', 'z-index': 2,
        } },
        { selector: 'edge[logical = 1]', style: { 'line-style': 'dashed' } },
        { selector: 'node[role = "wan"]', style: { shape: 'ellipse', 'border-style': 'dotted', 'border-color': muted, color: muted } },
        { selector: 'edge[wan = 1]', style: { 'line-style': 'dotted' } },
        // charge mesurée : deux flèches de part et d'autre du libellé, vers la cible (aval) et vers la source (amont),
        // couleur selon le taux d'utilisation ; tracé identique à la liaison, sous son libellé
        { selector: 'edge[arrow = 1]', style: {
            label: '', 'z-index': 1, events: 'no', 'arrow-scale': 1.5,
            'source-distance-from-node': 'data(dist)', 'target-distance-from-node': 'data(dist)',
            'target-arrow-shape': 'triangle', 'target-arrow-color': 'data(downColor)',
            'source-arrow-shape': 'triangle', 'source-arrow-color': 'data(upColor)',
        } },
        { selector: 'edge[cut = 1]', style: { 'line-color': token('bad'), 'line-style': 'dashed', color: token('bad') } },
        { selector: 'edge[client = 1]', style: { width: 1, label: '' } },
    ];
}

function build() {
    const viewport = cy && !cy.destroyed() ? { zoom: cy.zoom(), pan: cy.pan() } : null;
    cy?.destroy();
    cy = cytoscape({
        container: el.value,
        elements: elements(),
        style: style(),
        minZoom: 0.2,
        maxZoom: 2.5,
        wheelSensitivity: 0.3,
        // positions calculées par lib/topologyLayout (mémorisées ou arbre hiérarchique) : jamais recalculées ici
        layout: { name: 'preset', fit: !viewport, padding: 40 },
    });
    if (viewport) cy.viewport(viewport); // rafraîchissement : on garde le zoom et le cadrage de l'utilisateur
    else requestAnimationFrame(() => cy?.fit(undefined, 40)); // conteneur dimensionné après le premier rendu
    const links = () => cy.edges('[!client][!arrow]');
    links().forEach(decorate);
    // libellé et flèches suivent les équipements déplacés (glisser, réorganisation animée)
    cy.on('position', 'node', (e) => e.target.connectedEdges('[!client][!arrow]').forEach(decorate));
    cy.on('mouseover', 'edge[tip]', (e) => { el.value.title = e.target.data('tip'); });
    cy.on('mouseout', 'edge', () => { el.value.title = ''; });
    cy.on('tap', 'node', (e) => {
        const id = e.target.data('deviceId');
        if (id) emit('select', id);
        else if (e.target.data('clientId')) emit('select-client', e.target.data('clientId'));
    });
    // un équipement déplacé entraîne tout ce qui est en aval : équipements (placés à la main ou non, leurs positions
    // sont relatives à l'amont), clients et nuage Internet
    const last = new Map();
    cy.on('grab', 'node[deviceId]', (e) => last.set(e.target.id(), { ...e.target.position() }));
    cy.on('drag', 'node[deviceId]', (e) => {
        const n = e.target;
        const p = n.position();
        const prev = last.get(n.id()) || p;
        const dx = p.x - prev.x;
        const dy = p.y - prev.y;
        last.set(n.id(), { ...p });
        if (!dx && !dy) return;
        const ids = [n.data('deviceId'), ...descendants(n.data('deviceId'))];
        const moved = cy.collection();
        for (const id of ids) {
            if (id !== n.data('deviceId')) moved.merge(cy.getElementById(`d${id}`));
            moved.merge(cy.nodes(`[parentDevice = ${id}]`));
        }
        moved.filter((x) => !x.grabbed()).forEach((x) => { x.position({ x: x.position('x') + dx, y: x.position('y') + dy }); });
    });
    cy.on('dragfree', 'node', (e) => {
        const id = e.target.data('deviceId');
        const p = e.target.position();
        if (id) {
            // position figée relative à l'équipement amont (absolue pour une racine)
            const up = parents[id];
            const a = up !== undefined ? cy.getElementById(`d${up}`).position() : null;
            return emit('move', a ? { id, x: Math.round(p.x - a.x), y: Math.round(p.y - a.y), parent_id: up }
                : { id, x: Math.round(p.x), y: Math.round(p.y), parent_id: null });
        }
        const clientId = e.target.data('clientId');
        const center = clientId ? cy.getElementById(`d${e.target.data('parentDevice')}`) : null;
        if (center?.length) {
            manual[clientId] = { rx: p.x - center.position('x'), ry: p.y - center.position('y') };
            saveManual();
        }
    });
}

onMounted(build);
onBeforeUnmount(() => cy?.destroy());
watch(() => [props.devices, props.showClients], build);
// mesures rafraîchies : mêmes liaisons → libellés et couleurs mis à jour sur place (sans redessiner ni déplacer)
watch(() => [props.links, props.wans, colorsVersion.value], () => {
    const wanted = [
        ...props.links.flatMap((l) => [`l${l.id}`, ...(l.usage && !l.cut ? [`al${l.id}`] : [])]),
        ...props.wans.flatMap((w) => [`lw${w.device_id}`, ...(w.usage && !w.cut ? [`alw${w.device_id}`] : [])]),
    ];
    const current = cy ? cy.edges('[!client]').map((e) => e.id()) : [];
    if (!cy || wanted.length !== current.length || wanted.some((id) => !cy.getElementById(id).length)) return build();
    for (const l of props.links) {
        const e = cy.getElementById(`l${l.id}`);
        if (e.source().id() !== `d${l.source}`) return build(); // liaison réorientée
        e.data(edgeData(l.source_label, l.target_label, l.label, l.usage, l.cut));
        decorate(e);
    }
    for (const w of props.wans) {
        const e = cy.getElementById(`lw${w.device_id}`);
        e.data(edgeData('', w.interface, 'WAN', w.usage, w.cut));
        decorate(e);
    }
});
watch(isDark, () => cy?.style(style()) && cy.nodes().forEach((n) => {
    const d = props.devices.find((x) => `d${x.id}` === n.id());
    n.data('img', icon(n.data('role'), d && d.adoption_state !== 'pending' ? token('primary') : token('muted')));
}));

/**
 * Réorganisation automatique : positions de l'arbre hiérarchique, animées. Renvoie les positions à enregistrer :
 * racines en absolu, autres équipements en placement automatique (positions figées oubliées).
 */
function autoLayout() {
    const { pos, parent } = buildTree(props.devices, props.links);
    cy?.nodes('[deviceId]').forEach((n) => {
        const p = pos[n.data('deviceId')];
        if (p) n.animate({ position: p }, { duration: 400 });
    });
    // clients : retour en couronne automatique autour de leur équipement, positions manuelles oubliées
    manual = {};
    saveManual();
    const perDevice = {};
    cy?.nodes('[clientId]').forEach((n) => (perDevice[n.data('parentDevice')] ||= []).push(n));
    for (const [deviceId, group] of Object.entries(perDevice)) {
        if (!pos[deviceId]) continue;
        group.forEach((n, i) => n.animate({ position: clientRing(pos[deviceId], group.length, i) }, { duration: 400 }));
    }
    cy?.nodes('[role = "wan"]').forEach((n) => {
        const p = pos[n.data('parentDevice')];
        if (p) n.animate({ position: { x: p.x + WAN_OFFSET.x, y: p.y + WAN_OFFSET.y } }, { duration: 400 });
    });
    setTimeout(() => cy?.fit(undefined, 40), 450);
    return Object.entries(pos).map(([id, p]) => (parent[id] === undefined
        ? { id: Number(id), x: Math.round(p.x), y: Math.round(p.y), parent_id: null }
        : { id: Number(id), x: null, y: null, parent_id: null }));
}

defineExpose({ fit: () => cy?.fit(undefined, 40), autoLayout });
</script>

<template>
    <div ref="el" class="size-full" />
</template>
