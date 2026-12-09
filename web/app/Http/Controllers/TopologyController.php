<?php

namespace App\Http\Controllers;

use App\Models\Client;
use App\Models\Device;
use App\Models\Neighbor;
use Illuminate\Http\Request;
use Inertia\Inertia;

class TopologyController extends Controller
{
    public function index()
    {
        $devices = Device::where('adoption_state', '!=', 'ignored')
            ->get(['id', 'name', 'role', 'status', 'model', 'host', 'adoption_state', 'is_seed', 'map_x', 'map_y', 'managed_by_device_id']);
        $ids = $devices->pluck('id')->all();

        $links = $this->physicalLinks($devices, $ids);

        // Bornes gérées par CAPsMAN sans lien LLDP/MNDP connu : rattachement logique au contrôleur
        $linked = collect($links)->flatMap(fn ($l) => [$l['source'], $l['target']])->unique()->all();
        foreach ($devices as $d) {
            if ($d->role === 'ap' && $d->managed_by_device_id && ! in_array($d->id, $linked)) {
                $key = 'capsman-'.$d->id;
                $links[$key] = ['id' => $key, 'source' => $d->managed_by_device_id, 'target' => $d->id,
                    'label' => 'CAPsMAN', 'logical' => true];
            }
        }

        $clients = Client::where('online', true)->whereNotNull('device_id')->whereIn('device_id', $ids)
            ->limit(500)
            ->get(['id', 'mac', 'ip', 'hostname', 'alias', 'connection', 'device_id', 'interface_name', 'ssid']);

        return Inertia::render('Topology', [
            'devices' => $devices,
            'links' => array_values($links),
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
     */
    private function physicalLinks($devices, array $ids): array
    {
        $role = $devices->pluck('role', 'id');
        $rank = fn ($id) => ['switch' => 0, 'router' => 1][$role[$id] ?? ''] ?? 2;
        // « bridge-MAIN/ether6-WIFI » → port physique « ether6-WIFI »
        $port = fn (?string $name) => $name ? (str_contains($name, '/') ? substr($name, strrpos($name, '/') + 1) : $name) : '';

        $byPort = [];
        foreach (Neighbor::whereNotNull('remote_device_id')->get() as $n) {
            if (! in_array($n->device_id, $ids) || ! in_array($n->remote_device_id, $ids) || $n->device_id === $n->remote_device_id) {
                continue;
            }
            $byPort[$n->device_id.'|'.$port($n->interface_name)][] = $n;
        }

        $kept = [];
        $rejected = [];
        foreach ($byPort as $neighbors) {
            $best = collect($neighbors)->min(fn ($n) => $rank($n->remote_device_id));
            foreach ($neighbors as $n) {
                $key = min($n->device_id, $n->remote_device_id).'-'.max($n->device_id, $n->remote_device_id);
                $bothAps = ($role[$n->device_id] ?? '') === 'ap' && ($role[$n->remote_device_id] ?? '') === 'ap';
                if ($bothAps || (count($neighbors) > 1 && $rank($n->remote_device_id) > $best)) {
                    $rejected[$key] = true;  // voisin vu à travers un autre équipement
                    continue;
                }
                $kept[$key] ??= [
                    'id' => $key,
                    'source' => $n->device_id,
                    'target' => $n->remote_device_id,
                    'label' => $port($n->interface_name).($n->remote_interface ? ' ↔ '.$port($n->remote_interface) : ''),
                ];
            }
        }

        return array_diff_key($kept, $rejected);
    }

    /** Positions de la carte enregistrées en une fois (réorganisation automatique). */
    public function positions(Request $request)
    {
        $data = $request->validate([
            'positions' => ['required', 'array', 'max:2000'],
            'positions.*.id' => ['required', 'integer'],
            'positions.*.x' => ['required', 'numeric'],
            'positions.*.y' => ['required', 'numeric'],
        ]);
        foreach ($data['positions'] as $p) {
            Device::whereKey($p['id'])->update(['map_x' => $p['x'], 'map_y' => $p['y']]);
        }

        return response()->noContent();
    }
}
