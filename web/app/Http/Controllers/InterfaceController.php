<?php

namespace App\Http\Controllers;

use App\Models\Device;
use App\Models\NetInterface;
use App\Support\Jobs;
use App\Support\PortOps;
use Illuminate\Http\Request;

class InterfaceController extends Controller
{
    public function update(Request $request, Device $device, NetInterface $interface)
    {
        $data = $request->validate([
            'admin_up' => ['sometimes', 'boolean'],
            'mode' => ['nullable', 'in:access,trunk'],
            'pvid' => ['nullable', 'integer', 'between:1,4094'],
            'tagged_vlans' => ['array'],
            'tagged_vlans.*' => ['integer', 'between:1,4094'],
            'poe_mode' => ['nullable', 'in:auto-on,forced-on,off'],
            'force' => ['boolean'],
            'dry_run' => ['boolean'],
        ]);

        $ops = PortOps::fromForm($interface, $data);
        if (! $ops) {
            return response()->json(['message' => 'Aucune modification à appliquer.'], 422);
        }

        $job = Jobs::dispatch('apply', $device, ['ops' => $ops, 'dry_run' => (bool) ($data['dry_run'] ?? true)]);

        return response()->json(['job' => $job]);
    }

    public function poeCycle(Device $device, NetInterface $interface)
    {
        abort_unless($interface->poe_supported, 422, 'PoE non disponible sur ce port.');
        $job = Jobs::dispatch('apply', $device, [
            'ops' => [['op' => 'poe.cycle', 'interface' => $interface->name, 'duration' => 5]],
            'dry_run' => false,
        ]);

        return response()->json(['job' => $job]);
    }
}
