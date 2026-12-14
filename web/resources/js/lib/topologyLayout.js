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
    return buildTree(devices, links).pos;
}

/**
 * Arbre de la carte : positions automatiques `pos`, équipement amont de chaque équipement `parent` (racines
 * absentes), ordre de parcours `order` (un équipement après son amont), racines `roots`.
 */
export function buildTree(devices, links) {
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
    const parent = {};
    const visit = [];
    for (const root of order) {
        if (seen.has(root.id)) continue;
        // parcours en largeur : chaque équipement est rattaché au premier voisin qui l'atteint
        const children = new Map();
        const queue = [root.id];
        seen.add(root.id);
        while (queue.length) {
            const id = queue.shift();
            visit.push(id);
            const kids = [...adj.get(id)].filter((k) => !seen.has(k)).map((k) => byId.get(k)).sort(byRoleThenName);
            kids.forEach((k) => { seen.add(k.id); parent[k.id] = id; });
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
    return { pos, parent, order: visit, roots: trees.map((t) => t.root) };
}

const has = (v) => v !== null && v !== undefined;

/**
 * Positions finales {pos, parent, convert}, calculées de l'amont vers l'aval :
 * - racine : position mémorisée (absolue), sinon celle de l'arbre, décalée comme la première racine mémorisée ;
 * - équipement figé à la main (`map_parent_id`) : décalage mémorisé par rapport à cet équipement amont, qu'il suit ;
 * - sinon : placement automatique, même décalage que dans l'arbre par rapport à son amont.
 * `convert` : anciennes positions absolues d'équipements non racines, à réenregistrer en relatif (décalage
 * figé, ou placement automatique si elles correspondent déjà à l'arbre, après une réorganisation).
 */
export function mergeLayout(devices, links) {
    const { pos: tree, parent, order, roots } = buildTree(devices, links);
    const byId = new Map(devices.map((d) => [d.id, d]));
    const out = {};
    const convert = [];
    const firstSaved = roots.find((r) => has(byId.get(r)?.map_x) && !has(byId.get(r)?.map_parent_id));
    const shift = firstSaved
        ? { x: Number(byId.get(firstSaved).map_x) - tree[firstSaved].x, y: Number(byId.get(firstSaved).map_y) - tree[firstSaved].y }
        : { x: 0, y: 0 };
    for (const id of order) {
        const d = byId.get(id);
        const p = parent[id];
        const auto = () => (p !== undefined
            ? { x: out[p].x + tree[id].x - tree[p].x, y: out[p].y + tree[id].y - tree[p].y }
            : { x: tree[id].x + shift.x, y: tree[id].y + shift.y });
        if (!has(d.map_x) || !has(d.map_y)) {
            out[id] = auto();
        } else if (has(d.map_parent_id) && out[d.map_parent_id]) {
            const a = out[d.map_parent_id];
            out[id] = { x: a.x + Number(d.map_x), y: a.y + Number(d.map_y) };
        } else if (p === undefined) {
            out[id] = { x: Number(d.map_x), y: Number(d.map_y) }; // racine : position absolue
        } else {
            // ancienne position absolue (ou amont figé disparu) : conservée à l'écran, convertie en relatif
            const abs = has(d.map_parent_id) ? auto() : { x: Number(d.map_x), y: Number(d.map_y) };
            const rel = { x: Math.round(abs.x - out[p].x), y: Math.round(abs.y - out[p].y) };
            const matchesTree = Math.abs(rel.x - (tree[id].x - tree[p].x)) < 2 && Math.abs(rel.y - (tree[id].y - tree[p].y)) < 2;
            out[id] = abs;
            convert.push(matchesTree || has(d.map_parent_id) ? { id, x: null, y: null, parent_id: null } : { id, ...rel, parent_id: p });
        }
    }
    return { pos: out, parent, convert };
}

/** Clients en couronne autour de leur équipement (non mémorisés). */
export function clientRing(center, count, index) {
    const ring = Math.floor(index / 16);
    const inRing = Math.min(16, count - ring * 16);
    const angle = (2 * Math.PI * (index % 16)) / inRing + ring * 0.2;
    const radius = 85 + ring * 45;
    return { x: center.x + radius * Math.cos(angle), y: center.y + radius * Math.sin(angle) };
}
