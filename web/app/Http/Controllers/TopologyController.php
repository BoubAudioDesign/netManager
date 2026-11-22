<?php

namespace App\Http\Controllers;

use App\Models\Client;
use App\Models\Device;
use App\Models\Neighbor;
use Inertia\Inertia;

class TopologyController extends Controller
{
    public function index()
    {
        $devices = Device::where('adoption_state', '!=', 'ignored')
            ->get(['id', 'name', 'role', 'status', 'model', 'host', 'adoption_state', 'is_seed', 'map_x', 'map_y', 'managed_by_device_id']);
        $ids = $devices->pluck('id')->all();

        $links = [];
        foreach (Neighbor::whereNotNull('remote_device_id')->get() as $n) {
            if (! in_array($n->device_id, $ids) || ! in_array($n->remote_device_id, $ids)) {
                continue;
            }
            $key = min($n->device_id, $n->remote_device_id).'-'.max($n->device_id, $n->remote_device_id);
            $links[$key] ??= [
                'id' => $key,
                'source' => $n->device_id,
                'target' => $n->remote_device_id,
                'label' => $n->interface_name.($n->remote_interface ? ' ↔ '.$n->remote_interface : ''),
            ];
        }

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
            'clients' => $clients,
        ]);
    }
}
