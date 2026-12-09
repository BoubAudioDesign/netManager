<?php

namespace App\Http\Controllers;

use App\Models\Endpoint;
use App\Models\NetworkUser;
use App\Support\EndpointPorts;
use App\Support\Jobs;
use App\Support\MacVlanSync;
use Illuminate\Http\Request;

class NetworkUserController extends Controller
{
    private function validated(Request $request): array
    {
        return $request->validate([
            'name' => ['required', 'string', 'max:255'],
            'email' => ['nullable', 'email', 'max:255'],
            'phone' => ['nullable', 'string', 'max:32'],
            'default_vlan_vid' => ['nullable', 'integer', 'between:1,4094'],
            'group_id' => ['nullable', 'exists:groups,id'],
            'notes' => ['nullable', 'string', 'max:2000'],
        ]);
    }

    public function store(Request $request)
    {
        $user = NetworkUser::create($this->validated($request));
        Jobs::audit('network_user.create', $user->name);

        return back()->with('success', "Utilisateur « {$user->name} » créé.");
    }

    public function update(Request $request, NetworkUser $networkUser)
    {
        $before = $networkUser->default_vlan_vid;
        $networkUser->update($this->validated($request));
        Jobs::audit('network_user.update', $networkUser->name, $networkUser->only('default_vlan_vid'));
        MacVlanSync::dispatch();

        // VLAN par défaut changé : ses devices sans VLAN propre et déjà connectés changent de VLAN
        $bounce = [];
        if ($networkUser->default_vlan_vid !== $before) {
            $bounce = EndpointPorts::locate(Endpoint::where('network_user_id', $networkUser->id)
                ->whereNull('vlan_vid')->where('enabled', true)->get());
        }

        return back()->with('success', 'Utilisateur mis à jour.')->with('bounce', $bounce ?: null);
    }

    public function destroy(NetworkUser $networkUser)
    {
        Jobs::audit('network_user.delete', $networkUser->name);
        $networkUser->delete(); // les devices restent, sans propriétaire

        return back()->with('success', 'Utilisateur supprimé (ses devices sont conservés).');
    }
}
