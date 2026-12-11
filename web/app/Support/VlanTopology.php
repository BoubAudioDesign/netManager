<?php

namespace App\Support;

use App\Models\Device;
use App\Models\NetInterface;
use App\Models\Neighbor;

/**
 * Propagation sélective d'un VLAN le long de la topologie : depuis le routeur maître jusqu'aux équipements choisis,
 * en passant par les équipements intermédiaires (chaîne de switches). Les liaisons sont déduites des voisins
 * LLDP / CDP / MNDP, avec le port physique de chaque côté.
 */
class VlanTopology
{
    /**
     * Liaisons physiques entre équipements adoptés (routeurs, switches, bornes).
     *
     * @return array<string, array{a:int, b:int, ports: array<int, ?string>, guessed: array<int, bool>}>
     */
    public static function links(): array
    {
        // routeur isolé (NAT, réseau distinct) : hors du chemin des VLAN du réseau principal
        $devices = Device::where('adoption_state', 'managed')->where('isolated', false)->whereIn('role', ['router', 'switch', 'ap'])->get(['id', 'role']);
        $role = $devices->pluck('role', 'id')->all();
        $ids = array_keys($role);
        $physical = [];
        $uplinks = [];
        $seenOn = []; // [device][autre équipement] => ports où ses adresses MAC sont apprises
        foreach (NetInterface::whereIn('device_id', $ids)->where('physical', true)->get(['device_id', 'name', 'is_uplink', 'mac_devices']) as $i) {
            $physical[$i->device_id][$i->name] = true;
            if ($i->is_uplink) {
                $uplinks[$i->device_id][] = $i->name;
            }
            foreach (json_decode($i->getRawOriginal('mac_devices') ?? 'null', true) ?: [] as $other) {
                $seenOn[$i->device_id][$other][] = $i->name;
            }
        }
        $rank = fn ($id) => ['switch' => 0, 'router' => 1][$role[$id] ?? ''] ?? 2;
        // « bridge-MAIN/ether6-WIFI » → « ether6-WIFI » ; un port virtuel (vlan130…) n'est pas une liaison physique
        $port = function (?string $name, int $dev) use ($physical): ?string {
            if (! $name) {
                return null;
            }
            $p = str_contains($name, '/') && ! isset($physical[$dev][$name]) ? substr($name, strrpos($name, '/') + 1) : $name;

            return isset($physical[$dev][$p]) ? $p : null;
        };

        $byPort = [];
        foreach (Neighbor::whereIn('device_id', $ids)->whereIn('remote_device_id', $ids)->get() as $n) {
            if ($n->device_id === $n->remote_device_id || ! ($p = $port($n->interface_name, $n->device_id))) {
                continue;
            }
            $byPort[$n->device_id.'|'.$p][] = [$n, $p];
        }

        $links = [];
        $rejected = [];
        $virtualRemote = [];
        foreach ($byPort as $rows) {
            $best = collect($rows)->min(fn ($r) => $rank($r[0]->remote_device_id));
            foreach ($rows as [$n, $p]) {
                $a = $n->device_id;
                $b = $n->remote_device_id;
                $key = min($a, $b).'-'.max($a, $b);
                $bothAps = ($role[$a] ?? '') === 'ap' && ($role[$b] ?? '') === 'ap';
                if ($bothAps || (count($rows) > 1 && $rank($b) > $best)) {
                    $rejected[$key] = true; // voisin vu à travers un autre équipement
                    continue;
                }
                $links[$key] ??= ['a' => min($a, $b), 'b' => max($a, $b), 'ports' => [], 'guessed' => []];
                $links[$key]['ports'][$a] = $p;
                if ($n->remote_interface) {
                    $rp = $port($n->remote_interface, $b);
                    $rp ? ($links[$key]['ports'][$b] ??= $rp) : ($virtualRemote[$key][$b] = true);
                }
            }
        }
        $links = array_diff_key($links, $rejected);

        // port inconnu d'un côté (pas de LLDP en retour) : le port où les adresses MAC de l'autre équipement sont
        // apprises (table MAC), à défaut le seul port montant de l'équipement
        foreach ($links as &$l) {
            foreach ([[$l['a'], $l['b']], [$l['b'], $l['a']]] as [$d, $other]) {
                if (isset($l['ports'][$d]) || ! empty($virtualRemote[$l['a'].'-'.$l['b']][$d])) {
                    continue;
                }
                $byMac = array_values(array_unique($seenOn[$d][$other] ?? []));
                if (count($byMac) > 1) {
                    $byMac = array_values(array_intersect($byMac, $uplinks[$d] ?? []));
                }
                if (count($byMac) === 1) {
                    $l['ports'][$d] = $byMac[0];
                    $l['guessed'][$d] = true;
                } elseif (count($uplinks[$d] ?? []) === 1 && ($role[$d] ?? '') !== 'router') {
                    $l['ports'][$d] = $uplinks[$d][0];
                    $l['guessed'][$d] = true;
                }
            }
        }
        unset($l);

        return $links;
    }

    /**
     * Plan de propagation : ports à tagger par équipement.
     *
     * @param  int[]  $targets  équipements où le VLAN doit être disponible
     * @param  bool  $redundant  tagger aussi les liaisons redondantes entre équipements concernés (boucles sous
     *                           spanning-tree : le chemin actif peut ne pas être le plus court)
     * @return array{devices: array<int, array>, warnings: string[]}
     */
    public static function plan(Device $root, array $targets, bool $redundant = true): array
    {
        $links = self::links();
        $adj = [];
        foreach ($links as $key => $l) {
            $adj[$l['a']][] = [$l['b'], $key];
            $adj[$l['b']][] = [$l['a'], $key];
        }
        $names = Device::whereIn('id', array_unique([...$targets, $root->id, ...array_keys($adj)]))->get(['id', 'name', 'role', 'plugin'])->keyBy('id');

        // plus court chemin depuis le routeur maître (BFS), les bornes ne servent jamais de transit
        $parent = [$root->id => null];
        $queue = [$root->id];
        while ($queue) {
            $cur = array_shift($queue);
            if ($cur !== $root->id && ($names[$cur]->role ?? '') === 'ap') {
                continue;
            }
            foreach ($adj[$cur] ?? [] as [$next, $key]) {
                if (! array_key_exists($next, $parent)) {
                    $parent[$next] = [$cur, $key];
                    $queue[] = $next;
                }
            }
        }

        $warnings = [];
        $set = [$root->id => true];
        $used = [];
        $isTarget = array_fill_keys($targets, true);
        foreach ($targets as $t) {
            if (! array_key_exists($t, $parent)) {
                $warnings[] = ($names[$t]->name ?? "#{$t}").' : aucune liaison connue depuis '.$root->name.' (voisins LLDP/MNDP), à configurer manuellement.';
                continue;
            }
            for ($n = $t; $parent[$n] !== null; $n = $parent[$n][0]) {
                $set[$n] = true;
                $used[$parent[$n][1]] = true;
            }
        }
        if ($redundant) {
            foreach ($links as $key => $l) {
                if (isset($set[$l['a']], $set[$l['b']])) {
                    $used[$key] = true;
                }
            }
        }

        $devices = [];
        foreach (array_keys($set) as $id) {
            $d = $names[$id] ?? null;
            $devices[$id] = [
                'id' => $id, 'name' => $d?->name, 'role' => $d?->role, 'plugin' => $d?->plugin,
                'root' => $id === $root->id, 'target' => isset($isTarget[$id]) || $id === $root->id,
                'ports' => [], 'links' => [],
            ];
        }
        foreach (array_keys($used) as $key) {
            $l = $links[$key];
            foreach ([[$l['a'], $l['b']], [$l['b'], $l['a']]] as [$d, $other]) {
                $p = $l['ports'][$d] ?? null;
                $devices[$d]['links'][] = ['port' => $p, 'to' => $names[$other]->name ?? "#{$other}",
                    'guessed' => ! empty($l['guessed'][$d]), 'redundant' => ! self::onTree($parent, $d, $other)];
                if ($p) {
                    $devices[$d]['ports'][] = $p;
                } elseif (($names[$d]->role ?? '') !== 'ap') {
                    $warnings[] = "Liaison {$devices[$d]['name']} ↔ ".($names[$other]->name ?? "#{$other}").
                        " : port inconnu côté {$devices[$d]['name']}, à configurer manuellement.";
                }
            }
        }
        foreach ($devices as &$d) {
            $d['ports'] = array_values(array_unique($d['ports']));
            if ($d['role'] === 'ap') {
                $d['note'] = 'Borne : le VLAN est transmis jusqu\'à son port (configuration wifi via CAPsMAN).';
            } elseif (! $d['plugin']) {
                $warnings[] = "{$d['name']} : équipement sans plug-in, à configurer manuellement.";
            }
        }
        unset($d);

        return ['devices' => array_values($devices), 'warnings' => array_values(array_unique($warnings))];
    }

    private static function onTree(array $parent, int $a, int $b): bool
    {
        return (isset($parent[$a]) && $parent[$a] !== null && $parent[$a][0] === $b)
            || (isset($parent[$b]) && $parent[$b] !== null && $parent[$b][0] === $a);
    }
}
