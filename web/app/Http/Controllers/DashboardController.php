<?php

namespace App\Http\Controllers;

use App\Models\Client;
use App\Models\Device;
use App\Models\InterfaceStat;
use App\Models\NetInterface;
use App\Models\NetJob;
use Inertia\Inertia;

class DashboardController extends Controller
{
    public function index()
    {
        $managed = Device::where('adoption_state', 'managed')->get(['id', 'status']);

        $stats = [
            'devices_total' => $managed->count(),
            'devices_online' => $managed->where('status', 'online')->count(),
            'devices_offline' => $managed->where('status', 'offline')->count(),
            'pending' => Device::where('adoption_state', 'pending')->count(),
            'clients_wired' => Client::where('online', true)->where('connection', 'wired')->count(),
            'clients_wifi' => Client::where('online', true)->where('connection', 'wifi')->count(),
            'poe_watts' => round((float) NetInterface::sum('poe_power_w'), 1),
            'jobs_failed' => NetJob::where('status', 'failed')->where('created_at', '>=', now()->subDay())->count(),
        ];

        $wan = null;
        $seed = Device::where('is_seed', true)->first();
        $wanName = $seed?->facts['wan_interface'] ?? null;
        if ($seed && $wanName) {
            $iface = NetInterface::where('device_id', $seed->id)->where('name', $wanName)->first();
            if ($iface) {
                $wan = [
                    'device' => $seed->name,
                    'interface' => $iface->name,
                    'rx_bps' => $iface->rx_bps,
                    'tx_bps' => $iface->tx_bps,
                    'points' => InterfaceStat::where('interface_id', $iface->id)
                        ->where('ts', '>=', now()->subDay())
                        ->orderBy('ts')
                        ->get(['ts', 'rx_bps', 'tx_bps'])
                        ->map(fn ($s) => [$s->ts->toIso8601String(), $s->rx_bps, $s->tx_bps]),
                ];
            }
        }

        $busiest = NetInterface::with('device:id,name')
            ->where('physical', true)
            ->whereNotNull('rx_bps')
            ->orderByRaw('(COALESCE(rx_bps,0) + COALESCE(tx_bps,0)) DESC')
            ->limit(6)
            ->get()
            ->map(fn ($i) => [
                'id' => $i->id, 'name' => $i->name, 'number' => \App\Support\PortName::number($i->name, $i->default_name), 'device' => $i->device?->name, 'device_id' => $i->device_id,
                'rx_bps' => $i->rx_bps, 'tx_bps' => $i->tx_bps, 'speed_mbps' => $i->speed_mbps,
            ]);

        $aps = Device::where('role', 'ap')
            ->where('adoption_state', '!=', 'ignored')
            ->withCount(['clients as clients_count' => fn ($q) => $q->where('online', true)])
            ->orderBy('name')
            ->get(['id', 'name', 'status', 'model', 'adoption_state']);

        $jobs = NetJob::with(['device:id,name', 'user:id,name'])->latest('id')->limit(8)->get()
            ->map(fn ($j) => [
                'id' => $j->id, 'type' => $j->type, 'status' => $j->status, 'error' => $j->error,
                'device' => $j->device?->name, 'user' => $j->user?->name,
                'dry_run' => (bool) ($j->payload['dry_run'] ?? false),
                'created_at' => $j->created_at?->toIso8601String(),
            ]);

        return Inertia::render('Dashboard', compact('stats', 'wan', 'busiest', 'aps', 'jobs'));
    }
}
