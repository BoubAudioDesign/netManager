<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import cytoscape from 'cytoscape';
import { isDark, token } from '../lib/theme';

const props = defineProps({
    devices: { type: Array, required: true },
    links: { type: Array, required: true },
    clients: { type: Array, default: () => [] },
    showClients: Boolean,
});
const emit = defineEmits(['select', 'move']);
const el = ref(null);
let cy = null;

// Pictogrammes (tracés Lucide) encodés en SVG pour les nœuds
const PATHS = {
    router: '<rect width="20" height="8" x="2" y="14" rx="2"/><path d="M6.01 18H6"/><path d="M10.01 18H10"/><path d="M15 10v4"/><path d="M17.84 7.17a4 4 0 0 0-5.66 0"/><path d="M20.66 4.34a8 8 0 0 0-11.31 0"/>',
    switch: '<rect width="20" height="8" x="2" y="2" rx="2"/><rect width="20" height="8" x="2" y="14" rx="2"/><path d="M6 6h.01"/><path d="M6 18h.01"/>',
    ap: '<path d="M12 20h.01"/><path d="M2 8.82a15 15 0 0 1 20 0"/><path d="M5 12.86a10 10 0 0 1 14 0"/><path d="M8.5 16.43a5 5 0 0 1 7 0"/>',
    client: '<path d="M20 16V7a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v9m16 0H4m16 0 1.28 2.55a1 1 0 0 1-.9 1.45H3.62a1 1 0 0 1-.9-1.45L4 16"/>',
    other: '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/>',
};
function icon(role, color) {
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${PATHS[role] || PATHS.other}</svg>`;
    return 'data:image/svg+xml;utf8,' + encodeURIComponent(svg);
}

function elements() {
    const primary = token('primary');
    const muted = token('muted');
    const nodes = props.devices.map((d) => ({
        data: {
            id: `d${d.id}`, deviceId: d.id, label: d.name, role: d.role,
            status: d.adoption_state === 'pending' ? 'pending' : d.status,
            img: icon(d.role, d.adoption_state === 'pending' ? muted : primary),
        },
        position: d.map_x !== null && d.map_y !== null ? { x: d.map_x, y: d.map_y } : undefined,
    }));
    const edges = props.links.map((l) => ({
        data: { id: `l${l.id}`, source: `d${l.source}`, target: `d${l.target}`, label: l.label, logical: l.logical ? 1 : 0 },
    }));
    if (props.showClients) {
        for (const c of props.clients) {
            nodes.push({ data: { id: `c${c.id}`, label: c.alias || c.hostname || c.ip || c.mac, role: 'client', status: 'client', img: icon('client', muted) } });
            edges.push({ data: { id: `cl${c.id}`, source: `d${c.device_id}`, target: `c${c.id}`, label: c.connection === 'wifi' ? (c.ssid || 'wifi') : c.interface_name, client: 1 } });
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
        { selector: 'node:selected', style: { 'border-color': token('primary'), 'border-width': 3 } },
        { selector: 'edge', style: {
            width: 2, 'line-color': line, 'curve-style': 'bezier', label: 'data(label)', 'font-size': 9, color: muted,
            'text-background-color': token('bg'), 'text-background-opacity': 1, 'text-background-padding': 2, 'text-rotation': 'autorotate',
        } },
        { selector: 'edge[logical = 1]', style: { 'line-style': 'dashed' } },
        { selector: 'edge[client = 1]', style: { width: 1, label: '' } },
    ];
}

function build() {
    const allPositioned = props.devices.length && props.devices.every((d) => d.map_x !== null && d.map_y !== null);
    const roots = props.devices.filter((d) => d.is_seed).map((d) => `#d${d.id}`);
    cy?.destroy();
    cy = cytoscape({
        container: el.value,
        elements: elements(),
        style: style(),
        minZoom: 0.2,
        maxZoom: 2.5,
        wheelSensitivity: 0.3,
        layout: allPositioned && !props.showClients
            ? { name: 'preset', fit: true, padding: 40 }
            : { name: 'breadthfirst', directed: false, spacingFactor: 1.3, padding: 40, roots: roots.length ? roots : undefined },
    });
    cy.on('tap', 'node', (e) => {
        const id = e.target.data('deviceId');
        if (id) emit('select', id);
    });
    cy.on('dragfree', 'node', (e) => {
        const id = e.target.data('deviceId');
        if (id) emit('move', { id, ...e.target.position() });
    });
}

onMounted(build);
onBeforeUnmount(() => cy?.destroy());
watch(() => [props.devices, props.links, props.showClients], build);
watch(isDark, () => cy?.style(style()) && cy.nodes().forEach((n) => {
    const d = props.devices.find((x) => `d${x.id}` === n.id());
    n.data('img', icon(n.data('role'), d && d.adoption_state !== 'pending' ? token('primary') : token('muted')));
}));

defineExpose({ fit: () => cy?.fit(undefined, 40) });
</script>

<template>
    <div ref="el" class="size-full" />
</template>
