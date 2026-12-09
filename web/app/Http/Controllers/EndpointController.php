<?php

namespace App\Http\Controllers;

use App\Models\Endpoint;
use App\Support\Jobs;
use App\Support\EndpointPorts;
use App\Support\MacVlanSync;
use Illuminate\Http\Request;
use Illuminate\Validation\ValidationException;

class EndpointController extends Controller
{
    private function validated(Request $request, ?Endpoint $endpoint = null): array
    {
        $data = $request->validate([
            'name' => ['required', 'string', 'max:255'],
            'mac' => ['required', 'string', 'max:20'],
            'network_user_id' => ['nullable', 'exists:network_users,id'],
            'group_id' => ['nullable', 'exists:groups,id'],
            'vlan_vid' => ['nullable', 'integer', 'between:1,4094'],
            'enabled' => ['boolean'],
            'expires_at' => ['nullable', 'date'],
            'description' => ['nullable', 'string', 'max:255'],
        ]);

        $norm = Endpoint::normalizeMac($data['mac']);
        if (! $norm) {
            throw ValidationException::withMessages(['mac' => 'Adresse MAC invalide (12 chiffres hexadécimaux).']);
        }
        $exists = Endpoint::where('mac_norm', $norm)->when($endpoint, fn ($q) => $q->where('id', '!=', $endpoint->id))->first();
        if ($exists) {
            throw ValidationException::withMessages(['mac' => "Cette adresse MAC est déjà enregistrée (« {$exists->name} »)."]);
        }

        return $data;
    }

    public function store(Request $request)
    {
        $endpoint = Endpoint::create($this->validated($request));
        Jobs::audit('endpoint.create', $endpoint->name, $endpoint->only('mac', 'vlan_vid', 'network_user_id'));
        MacVlanSync::dispatch();

        return back()->with('success', "Device « {$endpoint->name} » autorisé.");
    }

    public function update(Request $request, Endpoint $endpoint)
    {
        $before = $endpoint->effectiveVlan();
        $endpoint->update($this->validated($request, $endpoint));
        $endpoint->load('networkUser');
        Jobs::audit('endpoint.update', $endpoint->name, $endpoint->only('mac', 'vlan_vid', 'enabled', 'network_user_id'));
        MacVlanSync::dispatch();

        // VLAN changé et device déjà connecté : proposer de redémarrer son port pour appliquer le changement
        $bounce = $endpoint->effectiveVlan() !== $before && $endpoint->enabled ? EndpointPorts::locate([$endpoint]) : [];

        return back()->with('success', 'Device mis à jour.')->with('bounce', $bounce ?: null);
    }

    public function destroy(Endpoint $endpoint)
    {
        Jobs::audit('endpoint.delete', $endpoint->name, ['mac' => $endpoint->mac]);
        $endpoint->delete();
        MacVlanSync::dispatch();

        return back()->with('success', 'Device supprimé.');
    }
}
