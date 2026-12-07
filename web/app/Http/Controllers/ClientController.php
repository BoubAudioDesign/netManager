<?php

namespace App\Http\Controllers;

use App\Models\Client;
use App\Models\NetInterface;
use Inertia\Inertia;

class ClientController extends Controller
{
    public function index()
    {
        $clients = Client::with('device:id,name,role')
            ->orderByDesc('online')
            ->orderByDesc('last_seen_at')
            ->limit(2000)
            ->get();

        // clients situés derrière un port montant : nom de l'équipement (non adopté) raccordé à ce port
        $behind = NetInterface::whereIn('device_id', $clients->where('via_uplink', true)->pluck('device_id')->unique())
            ->whereNotNull('neighbor_name')->get(['device_id', 'name', 'neighbor_name'])
            ->mapWithKeys(fn ($i) => ["{$i->device_id}|{$i->name}" => $i->neighbor_name]);
        $clients->each(fn ($c) => $c->setAttribute('behind', $c->via_uplink ? $behind["{$c->device_id}|{$c->interface_name}"] ?? null : null));

        return Inertia::render('Clients/Index', ['clients' => $clients]);
    }
}
