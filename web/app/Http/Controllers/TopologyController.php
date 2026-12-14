<?php

namespace App\Http\Controllers;

use App\Models\Client;
use App\Models\Device;
use App\Models\Neighbor;
use App\Models\NetInterface;
use Illuminate\Http\Request;
use Inertia\Inertia;

class TopologyController extends Controller
{
    public function index()
    {
        $devices = Device::where('adoption_state', '!=', 'ignored')
            ->get(['id', 'name', 'role', 'status', 'model', 'host', 'adoption_state', 'is_seed', 'map_x', 'map_y', 'map_parent_id', 'managed_by_device_id']);
        $ids = $devices->pluck('id')->all();

        $links = $this->physicalLinks($devices, $ids);

        // Bornes gérées par CAPsMAN sans lien LLDP/MNDP connu : rattachement logique au contrôleur
        $linked = collect($links)->flatMap(fn ($l) => [$l['source'], $l['target']])->unique()->all();
        foreach ($devices as $d) {
            if ($d->role === 'ap' && $d->managed_by_device_id && ! in_array($d->id, $linked)) {
                $key = 'capsman-'.$d->id;
                $links[$key] = ['id' => $key, 'source' => $d->managed_by_device_id, 'target' => $d->id,
                    'ends' => [null, null], 'ports' => [null, null], 'note' => 'CAPsMAN', 'logical' => true];
            }
        }

        $links += $this->macLinks($devices, $ids, $links);
        $links = $this->orient($links, $devices);
        [$links, $wans] = $this->usage($links, $devices);

        $clients = Client::where('online', true)->whereNotNull('device_id')->whereIn('device_id', $ids)
            ->limit(500)
            ->get(['id', 'mac', 'ip', 'hostname', 'alias', 'connection', 'device_id', 'interface_name', 'ssid', 'via_uplink']);

        // Client vu derrière un port montant menant (LLDP) à un switch / routeur non adopté : il est branché sur
        // celui-ci ou plus loin, pas sur l'équipement qui l'observe → rattaché sur la carte à ce voisin
        $adoption = $devices->pluck('adoption_state', 'id');
        foreach ($clients as $c) {
            $peer = $c->via_uplink ? ($this->portPeer[$c->device_id.'|'.self::portName($c->interface_name)] ?? null) : null;
            if ($peer && ($adoption[$peer] ?? null) !== 'managed') {
                $c->interface_name = 'derrière '.self::portName($c->interface_name);
                $c->device_id = $peer;
            }
        }

        return Inertia::render('Topology', [
            'devices' => $devices,
            'links' => array_values($links),
            'wans' => $wans,
            'clients' => \App\Support\Presenter::clients($clients),
        ]);
    }

    /**
     * Liaisons physiques déduites des voisins LLDP / CDP / MNDP.
     *
     * MNDP (MikroTik) traverse les switches : une borne voit le routeur et toutes les autres bornes par son seul
     * port, comme s'ils y étaient branchés. On ne garde donc, pour chaque port voyant plusieurs voisins, que
     * l'équipement le plus « proche » (switch, sinon routeur) ; deux bornes ne sont jamais reliées directement ;
     * une liaison écartée par l'un des deux côtés n'est pas affichée.
     *
     * Une annonce reçue ou émise par une interface logique (VLAN, bridge…) a traversé le réseau de niveau 2 :
     * elle ne dit rien du câblage (ex. GW-BAD-1 vu par SW-WiFi sur « vlan130 ») et n'est pas retenue ; la table
     * MAC situe alors l'équipement (macLinks). Parmi plusieurs voisins d'un même port, ceux que l'autre côté
     * confirme (il voit cet équipement en retour) l'emportent : les autres ont été vus à travers eux. Un équipement
     * non adopté, non collecté, ne peut rien confirmer et n'est pas écarté pour cette raison.
     */
    private function physicalLinks($devices, array $ids): array
    {
        $role = $devices->pluck('role', 'id');
        $state = $devices->pluck('adoption_state', 'id');
        $rank = fn ($id) => ['switch' => 0, 'router' => 1][$role[$id] ?? ''] ?? 2;
        // « bridge-MAIN/ether6-WIFI » → port physique « ether6-WIFI »
        $port = fn (?string $name) => \App\Support\PortName::physical($name);

        $logical = NetInterface::whereIn('device_id', $ids)->where('physical', false)->get(['device_id', 'name'])
            ->mapWithKeys(fn ($i) => [$i->device_id.'|'.$i->name => true]);

        $byPort = [];
        foreach (Neighbor::whereNotNull('remote_device_id')->get() as $n) {
            if (! in_array($n->device_id, $ids) || ! in_array($n->remote_device_id, $ids) || $n->device_id === $n->remote_device_id) {
                continue;
            }
            if (isset($logical[$n->device_id.'|'.$port($n->interface_name)]) || isset($logical[$n->remote_device_id.'|'.$port($n->remote_interface)])) {
                continue;  // annonce vue à travers une interface VLAN / bridge : pas un câble
            }
            $byPort[$n->device_id.'|'.$port($n->interface_name)][] = $n;
        }

        $sees = [];  // « a|b » : a voit b par un port physique
        foreach ($byPort as $neighbors) {
            foreach ($neighbors as $n) {
                $sees[$n->device_id.'|'.$n->remote_device_id] = true;
            }
        }

        $kept = [];
        $rejected = [];
        $ends = [];
        foreach ($byPort as $neighbors) {
            $best = collect($neighbors)->min(fn ($n) => $rank($n->remote_device_id));
            // un équipement non adopté n'est pas collecté : il ne peut rien confirmer, il n'est pas écarté pour autant
            $confirmed = fn ($n) => isset($sees[$n->remote_device_id.'|'.$n->device_id]) || ($state[$n->remote_device_id] ?? null) !== 'managed';
            $anyConfirmed = count($neighbors) > 1 && collect($neighbors)->contains($confirmed);
            foreach ($neighbors as $n) {
                $key = min($n->device_id, $n->remote_device_id).'-'.max($n->device_id, $n->remote_device_id);
                $bothAps = ($role[$n->device_id] ?? '') === 'ap' && ($role[$n->remote_device_id] ?? '') === 'ap';
                if ($bothAps || (count($neighbors) > 1 && $rank($n->remote_device_id) > $best) || ($anyConfirmed && ! $confirmed($n))) {
                    $rejected[$key] = true;  // voisin vu à travers un autre équipement
                    continue;
                }
                $ends[$key][$n->device_id.'|'.$port($n->interface_name)] = $n->remote_device_id;
                // port distant annoncé par sa seule adresse MAC (LLDP) : sans intérêt sur la carte
                $remote = $n->remote_interface && ! preg_match('/^([0-9a-f]{2}[:-]){5}[0-9a-f]{2}$/i', $n->remote_interface);
                // libellé le plus complet des deux extrémités (l'une n'annonce pas toujours son port)
                if (! isset($kept[$key]) || ($remote && $kept[$key]['ports'][1] === null)) {
                    $ports = [$port($n->interface_name), $remote ? $port($n->remote_interface) : null];
                    $kept[$key] = [
                        'id' => $key,
                        'source' => $n->device_id,
                        'target' => $n->remote_device_id,
                        'ends' => $ports,  // libellé de chaque extrémité (source, cible)
                        'ports' => $ports, // port physique de chaque extrémité, pour la mesure de charge
                        'note' => '',
                    ];
                }
            }
        }

        $kept = array_diff_key($kept, $rejected);
        foreach (array_intersect_key($ends, $kept) as $byEnd) {
            $this->portPeer += $byEnd;
        }

        return $kept;
    }

    /** « équipement|port » → équipement relié par une liaison LLDP / MNDP gardée sur la carte. */
    private array $portPeer = [];

    /** « bridge-MAIN/ether6-WIFI » → port physique « ether6-WIFI » ; « GigabitEthernet1/0/48 » reste entier. */
    private static function portName(?string $name): string
    {
        return \App\Support\PortName::physical($name);
    }

    /**
     * Équipements sans aucune liaison LLDP / MNDP (switch muet, ou branché derrière un switch non adopté) :
     * rattachement déduit de la table MAC, en pointillés. On retient le port qui voit ses adresses MAC avec le
     * moins d'autres équipements derrière lui (le plus proche) ; si ce port mène, par LLDP, à un équipement qui
     * ne voit pas lui-même ces adresses (non adopté, non collecté), l'équipement est placé derrière ce dernier.
     * Liaison sûre (trait plein) quand l'observateur ne voit que cet équipement sur son port et que celui-ci le voit en retour.
     */
    private function macLinks($devices, array $ids, array $links): array
    {
        $linked = collect($links)->flatMap(fn ($l) => [$l['source'], $l['target']])->flip();
        $names = $devices->pluck('name', 'id');
        $seen = [];  // [équipement] => [[observateur, port, nb d'équipements vus sur ce port]]
        $sees = [];  // [observateur][équipement] => port
        $rows = NetInterface::whereIn('device_id', $ids)->whereNotNull('mac_devices')->get(['device_id', 'name', 'mac_devices']);
        foreach ($rows as $i) {
            $list = array_values(array_intersect(json_decode($i->getRawOriginal('mac_devices') ?? 'null', true) ?: [], $ids));
            foreach ($list as $o) {
                if ($o !== $i->device_id) {
                    $seen[$o][] = [$i->device_id, $i->name, count($list)];
                    $sees[$i->device_id][$o] ??= $i->name;
                }
            }
        }

        $out = [];
        foreach ($devices as $d) {
            if (isset($linked[$d->id]) || empty($seen[$d->id])) {
                continue;
            }
            $obs = $seen[$d->id];
            usort($obs, fn ($a, $b) => $a[2] <=> $b[2]);
            [$x, $p, $count] = $obs[0];
            $label = self::portName($p);
            $peered = false;
            $peer = $this->portPeer[$x.'|'.self::portName($p)] ?? null;
            if ($peer && $peer !== $d->id && ! isset($sees[$peer][$d->id])) {
                $label = 'vu par '.($names[$x] ?? '?').' '.self::portName($p);
                $x = $peer;
                $peered = true;
            }
            $own = $sees[$d->id][$x] ?? $sees[$d->id][$obs[0][0]] ?? null; // port de l'équipement vers l'amont
            $sure = ! $peered && $count === 1 && $own !== null;
            $key = 'mac-'.$d->id;
            $own = $own ? self::portName($own) : null;
            $out[$key] = ['id' => $key, 'source' => $x, 'target' => $d->id, 'logical' => ! $sure,
                'ends' => [$peered ? null : $label, $own], 'ports' => [$peered ? null : self::portName($p), $own],
                'note' => ($peered ? $label.' · ' : '').'table MAC'];
        }

        return $out;
    }

    /**
     * Oriente chaque liaison de l'amont vers l'aval : la source est l'extrémité la plus proche du routeur principal
     * (nombre de liaisons), à égalité le routeur avant le switch, le switch avant la borne. `source_label` / `target_label` :
     * port de chaque extrémité, affiché à côté de son équipement.
     */
    private function orient(array $links, $devices): array
    {
        $seed = $devices->firstWhere('is_seed', true)?->id;
        $role = $devices->pluck('role', 'id');
        $rank = fn ($id) => ['router' => 0, 'switch' => 1, 'ap' => 2][$role[$id] ?? ''] ?? 3;
        $adj = [];
        foreach ($links as $l) {
            $adj[$l['source']][] = $l['target'];
            $adj[$l['target']][] = $l['source'];
        }
        $dist = [];
        if ($seed !== null) {
            $dist[$seed] = 0;
            $queue = [$seed];
            while ($queue) {
                $id = array_shift($queue);
                foreach ($adj[$id] ?? [] as $n) {
                    if (! isset($dist[$n])) {
                        $dist[$n] = $dist[$id] + 1;
                        $queue[] = $n;
                    }
                }
            }
        }
        foreach ($links as $k => $l) {
            $ds = $dist[$l['source']] ?? PHP_INT_MAX;
            $dt = $dist[$l['target']] ?? PHP_INT_MAX;
            if ($dt < $ds || ($dt === $ds && $rank($l['target']) < $rank($l['source']))) {
                $l = ['source' => $l['target'], 'target' => $l['source'], 'ends' => array_reverse($l['ends']),
                    'ports' => array_reverse($l['ports'])] + $l;
            }
            // nom de chaque port affiché à son extrémité de la liaison ; au milieu, seulement les remarques
            [$l['source_label'], $l['target_label']] = $l['ends'];
            $l['label'] = $l['note'];
            $links[$k] = $l;
        }

        return $links;
    }

    /**
     * Charge des liaisons, mesurée sur le port amont (à défaut sur le port aval, sens inversés) : `down` (vers l'aval)
     * et `up` (vers l'amont) en bit/s, `speed` du port en Mbit/s. Mesure ignorée si elle date de plus de 10 minutes.
     * Liens WAN : interface WAN d'un routeur qui ne mène pas déjà à un équipement de la carte (Internet) ;
     * `down` = téléchargement (reçu sur le WAN), `up` = envoi.
     *
     * @return array{0: array, 1: array<int, array>}
     */
    private function usage(array $links, $devices): array
    {
        $ids = $devices->pluck('id')->all();
        $all = NetInterface::whereIn('device_id', $ids)->where('updated_at', '>=', now()->subMinutes(10))
            ->get(['device_id', 'name', 'physical', 'rx_bps', 'tx_bps', 'speed_mbps', 'oper_up']);
        $rows = $all->keyBy(fn ($i) => $i->device_id.'|'.$i->name);
        $physical = $all->where('physical', true)->groupBy('device_id');
        $names = $devices->pluck('name', 'id');
        $measure = function ($dev, $port, bool $upstream) use ($rows, $physical, $names) {
            $i = $port ? ($rows[$dev.'|'.$port] ?? self::resolvePort($physical[$dev] ?? collect(), $port)) : null;
            if (! $i || $i->rx_bps === null || $i->tx_bps === null) {
                return null;
            }
            if (! $i->oper_up) {
                return ['cut' => ($names[$dev] ?? '?').' '.$i->name];
            }

            return ['down' => (int) ($upstream ? $i->tx_bps : $i->rx_bps), 'up' => (int) ($upstream ? $i->rx_bps : $i->tx_bps),
                'speed' => $i->speed_mbps ?: null, 'on' => ($names[$dev] ?? '?').' '.$port];
        };
        $endpoints = [];
        foreach ($links as $k => $l) {
            $u = $measure($l['source'], $l['ports'][0], true) ?? $measure($l['target'], $l['ports'][1], false);
            // port coupé à une extrémité : liaison affichée coupée (annonce LLDP pas encore périmée), sans mesure
            $links[$k]['cut'] = $u['cut'] ?? null;
            $links[$k]['usage'] = isset($u['cut']) ? null : $u;
            foreach ([0 => 'source', 1 => 'target'] as $i => $side) {
                if ($l['ports'][$i]) {
                    $endpoints[$l[$side].'|'.$l['ports'][$i]] = true;
                }
            }
            unset($links[$k]['ends'], $links[$k]['note']);
        }

        $wans = [];
        $routers = Device::whereIn('id', $ids)->where('role', 'router')->where('adoption_state', 'managed')->get(['id', 'facts']);
        $wanPeers = Neighbor::whereIn('device_id', $routers->pluck('id'))->whereIn('remote_device_id', $ids)
            ->get(['device_id', 'interface_name'])->map(fn ($n) => $n->device_id.'|'.self::portName($n->interface_name))->flip();
        foreach ($routers as $r) {
            $wan = $r->facts['wan_interface'] ?? null;
            // l'interface WAN mène à un équipement de la carte (routeur derrière un autre) : la liaison existe déjà
            if (! $wan || isset($endpoints[$r->id.'|'.$wan]) || isset($wanPeers[$r->id.'|'.$wan])) {
                continue;
            }
            $u = $measure($r->id, $wan, false);
            $wans[] = ['device_id' => $r->id, 'interface' => $wan, 'cut' => $u['cut'] ?? null,
                'usage' => $u && ! isset($u['cut']) ? $u : null];
        }

        return [$links, $wans];
    }

    /**
     * Port annoncé sous un nom court par le voisin LLDP (« g7 », « 47 », « 48 Interface ») → interface physique de
     * l'équipement (« GigabitEthernet7 », « GigabitEthernet1/0/47 »).
     */
    private static function resolvePort($interfaces, string $label): ?NetInterface
    {
        $label = trim(preg_replace('/\s+interface$/i', '', $label));
        if ($i = $interfaces->first(fn ($i) => strcasecmp($i->name, $label) === 0)) {
            return $i;
        }
        if (preg_match('/^(?:g|gi|ge|port\s*)?(\d+)$/i', $label, $m)) {
            $hits = $interfaces->filter(fn ($i) => preg_match('/(^|\D)'.$m[1].'$/', $i->name));

            return $hits->count() === 1 ? $hits->first() : null;
        }

        return null;
    }

    /**
     * Positions de la carte enregistrées en une fois (réorganisation automatique, conversion des anciennes
     * positions absolues). x / y vides : placement automatique ; parent_id : position relative à cet équipement.
     */
    public function positions(Request $request)
    {
        $data = $request->validate([
            'positions' => ['required', 'array', 'max:2000'],
            'positions.*.id' => ['required', 'integer'],
            'positions.*.x' => ['nullable', 'numeric'],
            'positions.*.y' => ['nullable', 'numeric'],
            'positions.*.parent_id' => ['nullable', 'integer'],
        ]);
        foreach ($data['positions'] as $p) {
            $auto = ! isset($p['x'], $p['y']);
            Device::whereKey($p['id'])->update([
                'map_x' => $auto ? null : $p['x'], 'map_y' => $auto ? null : $p['y'],
                'map_parent_id' => $auto || ($p['parent_id'] ?? null) === $p['id'] ? null : ($p['parent_id'] ?? null),
            ]);
        }

        return response()->noContent();
    }
}
