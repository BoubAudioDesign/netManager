/**
 * Disposition de la carte réseau, calculée sans dépendre de la taille de l'écran :
 * arbre hiérarchique depuis le routeur principal (routeurs → switches → bornes), les bornes nombreuses
 * d'un même équipement sur plusieurs rangées, les groupes non reliés côte à côte.
 */
const COL = 150; // espacement horizontal
const ROW = 170; // espacement entre niveaux
const LEAF_ROW = 110; // espacement des rangées de bornes / feuilles
const MAX_LEAVES_PER_ROW = 6;
const ROLE_ORDER = { router: 0, switch: 1, other: 2, ap: 3 };

function byRoleThenName(a, b) {
    return (ROLE_ORDER[a.role] ?? 2) - (ROLE_ORDER[b.role] ?? 2) || String(a.name).localeCompare(String(b.name), 'fr', { numeric: true });
}

/** Positions {id: {x, y}} de tous les équipements. */
export function treeLayout(devices, links) {
    const byId = new Map(devices.map((d) => [d.id, d]));
    const adj = new Map(devices.map((d) => [d.id, new Set()]));
    for (const l of links) {
        if (adj.has(l.source) && adj.has(l.target) && l.source !== l.target) {
            adj.get(l.source).add(l.target);
            adj.get(l.target).add(l.source);
        }
    }

    // racines : routeur principal, puis pour chaque groupe non relié l'équipement le plus « central »
    const seen = new Set();
    const order = [...devices].sort((a, b) =>
        (b.is_seed ? 1 : 0) - (a.is_seed ? 1 : 0) || (ROLE_ORDER[a.role] ?? 2) - (ROLE_ORDER[b.role] ?? 2) || adj.get(b.id).size - adj.get(a.id).size);
    const trees = [];
    for (const root of order) {
        if (seen.has(root.id)) continue;
        // parcours en largeur : chaque équipement est rattaché au premier voisin qui l'atteint
        const children = new Map();
        const queue = [root.id];
        seen.add(root.id);
        while (queue.length) {
            const id = queue.shift();
            const kids = [...adj.get(id)].filter((k) => !seen.has(k)).map((k) => byId.get(k)).sort(byRoleThenName);
            kids.forEach((k) => seen.add(k.id));
            children.set(id, kids.map((k) => k.id));
            queue.push(...kids.map((k) => k.id));
        }
        trees.push({ root: root.id, children });
    }

    const pos = {};
    let offset = 0;
    for (const { root, children } of trees) {
        const width = new Map();
        const isLeaf = (id) => !(children.get(id) || []).length;

        // largeur (en colonnes) : les feuilles d'un nœud sont rangées par lignes de MAX_LEAVES_PER_ROW
        const measure = (id) => {
            const kids = children.get(id) || [];
            if (!kids.length) return width.set(id, 1).get(id);
            const inner = kids.filter((k) => !isLeaf(k));
            const leaves = kids.length - inner.length;
            const w = inner.reduce((s, k) => s + measure(k), 0) + Math.min(leaves, MAX_LEAVES_PER_ROW);
            return width.set(id, Math.max(1, w)).get(id);
        };
        measure(root);

        const place = (id, left, depth, y0) => {
            const w = width.get(id);
            pos[id] = { x: (left + w / 2) * COL, y: y0 };
            const kids = children.get(id) || [];
            const inner = kids.filter((k) => !isLeaf(k));
            const leaves = kids.filter((k) => isLeaf(k));
            let x = left;
            for (const k of inner) {
                place(k, x, depth + 1, y0 + ROW);
                x += width.get(k);
            }
            // feuilles (bornes, petits switches) : grille sous le nœud
            const cols = Math.min(leaves.length, MAX_LEAVES_PER_ROW);
            leaves.forEach((k, i) => {
                const r = Math.floor(i / MAX_LEAVES_PER_ROW);
                const c = i % MAX_LEAVES_PER_ROW;
                const rowCount = Math.min(cols, leaves.length - r * MAX_LEAVES_PER_ROW);
                pos[k] = { x: (x + c + 0.5 + (cols - rowCount) / 2) * COL, y: y0 + ROW + r * LEAF_ROW };
            });
        };
        place(root, offset, 0, 0);
        offset += width.get(root) + 1;
    }
    return pos;
}

/**
 * Positions finales : celles mémorisées sont conservées ; les équipements sans position sont placés près
 * de leur voisin positionné (même décalage que dans l'arbre), sinon sous la carte existante.
 */
export function mergeLayout(devices, links) {
    const tree = treeLayout(devices, links);
    const saved = {};
    for (const d of devices) {
        if (d.map_x !== null && d.map_x !== undefined && d.map_y !== null && d.map_y !== undefined) {
            saved[d.id] = { x: Number(d.map_x), y: Number(d.map_y) };
        }
    }
    const savedIds = Object.keys(saved);
    if (!savedIds.length) return tree;

    const neighbors = new Map(devices.map((d) => [d.id, []]));
    for (const l of links) {
        neighbors.get(l.source)?.push(l.target);
        neighbors.get(l.target)?.push(l.source);
    }
    const out = { ...saved };
    const maxY = Math.max(...savedIds.map((id) => saved[id].y));
    const minX = Math.min(...savedIds.map((id) => saved[id].x));
    let pending = devices.filter((d) => !out[d.id]);
    // plusieurs passes : un nouvel équipement peut se rattacher à un autre tout juste placé
    for (let pass = 0; pass < 4 && pending.length; pass++) {
        pending = pending.filter((d) => {
            const anchor = neighbors.get(d.id).find((n) => out[n] && tree[n]);
            if (!anchor || !tree[d.id]) return true;
            out[d.id] = { x: out[anchor].x + (tree[d.id].x - tree[anchor].x), y: out[anchor].y + (tree[d.id].y - tree[anchor].y) };
            return false;
        });
    }
    pending.forEach((d, i) => {
        out[d.id] = { x: minX + i * COL, y: maxY + ROW };
    });
    return out;
}

/** Clients en couronne autour de leur équipement (non mémorisés). */
export function clientRing(center, count, index) {
    const ring = Math.floor(index / 16);
    const inRing = Math.min(16, count - ring * 16);
    const angle = (2 * Math.PI * (index % 16)) / inRing + ring * 0.2;
    const radius = 85 + ring * 45;
    return { x: center.x + radius * Math.cos(angle), y: center.y + radius * Math.sin(angle) };
}
