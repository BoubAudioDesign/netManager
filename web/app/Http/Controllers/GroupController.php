<?php

namespace App\Http\Controllers;

use App\Models\Device;
use App\Models\Endpoint;
use App\Models\Group;
use App\Models\NetworkUser;
use App\Models\User;
use App\Support\Jobs;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\Rule;

/**
 * Groupes (administrateurs) : classement des comptes netManager, utilisateurs et devices RADIUS ; valeurs par
 * défaut servant de modèle aux nouveaux membres (rôle, VLAN, durée de validité) ; équipements que les comptes du
 * groupe peuvent modifier (vide = tous). Ajouter un membre existant ne change aucun de ses réglages.
 */
class GroupController extends Controller
{
    private function validated(Request $request, ?Group $group = null): array
    {
        $data = $request->validate([
            'name' => ['required', 'string', 'max:64', Rule::unique('groups', 'name')->ignore($group?->id)],
            'color' => ['nullable', 'string', 'regex:/^#[0-9a-fA-F]{6}$/'],
            'description' => ['nullable', 'string', 'max:255'],
            'default_vlan_vid' => ['nullable', 'integer', 'between:1,4094'],
            'default_role' => ['nullable', Rule::in(array_keys(User::ROLES))],
            'default_expiry_days' => ['nullable', 'integer', 'between:1,3650'],
            'devices' => ['array'],
            'devices.*' => ['integer'],
        ]);
        $data['devices'] = Device::whereIn('id', $data['devices'] ?? [])->pluck('id')->all() ?: null;
        $data['color'] ??= '#64748b';

        return $data;
    }

    public function store(Request $request)
    {
        $group = Group::create($this->validated($request));
        Jobs::audit('group.create', $group->name, $group->only('default_vlan_vid', 'default_role', 'default_expiry_days', 'devices'));

        return back()->with('success', "Groupe « {$group->name} » créé.");
    }

    public function update(Request $request, Group $group)
    {
        $group->update($this->validated($request, $group));
        Jobs::audit('group.update', $group->name, $group->only('default_vlan_vid', 'default_role', 'default_expiry_days', 'devices'));

        return back()->with('success', 'Groupe mis à jour (les valeurs par défaut s\'appliquent aux prochains membres créés).');
    }

    /**
     * Membres du groupe : listes complètes cochées (comptes, utilisateurs RADIUS, devices RADIUS). Seule
     * l'appartenance change ; VLAN, rôle, validité… des membres restent tels qu'enregistrés.
     */
    public function members(Request $request, Group $group)
    {
        $data = $request->validate([
            'users' => ['array'], 'users.*' => ['integer'],
            'network_users' => ['array'], 'network_users.*' => ['integer'],
            'endpoints' => ['array'], 'endpoints.*' => ['integer'],
        ]);
        $changes = [];
        DB::transaction(function () use ($data, $group, &$changes) {
            foreach (['users' => User::class, 'network_users' => NetworkUser::class, 'endpoints' => Endpoint::class] as $key => $model) {
                if (! array_key_exists($key, $data)) {
                    continue;
                }
                $ids = array_map('intval', $data[$key]);
                $removed = $model::where('group_id', $group->id)->whereNotIn('id', $ids ?: [0])->update(['group_id' => null]);
                $added = $model::whereIn('id', $ids ?: [0])->where(fn ($q) => $q->whereNull('group_id')->orWhere('group_id', '!=', $group->id))
                    ->update(['group_id' => $group->id]);
                $changes[$key] = ['added' => $added, 'removed' => $removed];
            }
        });
        Jobs::audit('group.members', $group->name, $changes);
        $added = array_sum(array_column($changes, 'added'));
        $removed = array_sum(array_column($changes, 'removed'));

        return back()->with('success', "Membres de « {$group->name} » : {$added} ajouté(s), {$removed} retiré(s).");
    }

    public function destroy(Group $group)
    {
        Jobs::audit('group.delete', $group->name);
        $group->delete(); // membres conservés, sans groupe

        return back()->with('success', 'Groupe supprimé (ses membres sont conservés).');
    }
}
