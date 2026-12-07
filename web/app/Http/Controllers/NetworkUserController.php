<?php

namespace App\Http\Controllers;

use App\Models\NetworkUser;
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
        $networkUser->update($this->validated($request));
        Jobs::audit('network_user.update', $networkUser->name, $networkUser->only('default_vlan_vid'));
        MacVlanSync::dispatch();

        return back()->with('success', 'Utilisateur mis à jour.');
    }

    public function destroy(NetworkUser $networkUser)
    {
        Jobs::audit('network_user.delete', $networkUser->name);
        $networkUser->delete(); // les devices restent, sans propriétaire

        return back()->with('success', 'Utilisateur supprimé (ses devices sont conservés).');
    }
}
