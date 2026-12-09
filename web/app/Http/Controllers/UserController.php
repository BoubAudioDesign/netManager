<?php

namespace App\Http\Controllers;

use App\Models\User;
use App\Support\Jobs;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

class UserController extends Controller
{
    private function rules(?User $user = null): array
    {
        return [
            'name' => ['required', 'string', 'max:255'],
            'email' => ['required', 'email', Rule::unique('users', 'email')->ignore($user?->id)],
            'role' => ['required', Rule::in(array_keys(User::ROLES))],
            'group_id' => ['nullable', 'exists:groups,id'],
            'password' => [$user ? 'nullable' : 'required', 'nullable', 'string', 'min:8'],
        ];
    }

    public function store(Request $request)
    {
        $user = User::create($request->validate($this->rules()));
        Jobs::audit('user.create', $user->email, ['role' => $user->role]);

        return back()->with('success', 'Utilisateur créé.');
    }

    public function update(Request $request, User $user)
    {
        $data = $request->validate($this->rules($user));
        if (empty($data['password'])) {
            unset($data['password']);
        }
        if ($user->id === $request->user()->id && $data['role'] !== 'admin') {
            return back()->with('error', 'Vous ne pouvez pas retirer vos propres droits d\'administration.');
        }
        $user->update($data);
        Jobs::audit('user.update', $user->email, ['role' => $user->role, 'group' => $user->group?->name]);

        return back()->with('success', 'Utilisateur mis à jour.');
    }

    public function destroy(Request $request, User $user)
    {
        if ($user->id === $request->user()->id) {
            return back()->with('error', 'Vous ne pouvez pas supprimer votre propre compte.');
        }
        Jobs::audit('user.delete', $user->email);
        $user->delete();

        return back()->with('success', 'Utilisateur supprimé.');
    }
}
