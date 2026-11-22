<?php

namespace App\Http\Controllers;

use App\Models\Credential;
use App\Support\Crypto;
use App\Support\Jobs;
use Illuminate\Http\Request;

class CredentialController extends Controller
{
    private function validated(Request $request): array
    {
        $data = $request->validate([
            'name' => ['required', 'string', 'max:255'],
            'username' => ['nullable', 'string', 'max:255'],
            'secret' => ['nullable', 'string', 'max:255'],
            'port' => ['nullable', 'integer', 'between:1,65535'],
            'use_tls' => ['boolean'],
        ]);
        if (isset($data['secret']) && $data['secret'] !== '') {
            $data['secret'] = Crypto::encrypt($data['secret']);
        } else {
            unset($data['secret']);
        }

        return $data;
    }

    public function store(Request $request)
    {
        $credential = Credential::create($this->validated($request));
        Jobs::audit('credential.create', $credential->name);

        return back()->with('success', 'Identifiant enregistré.');
    }

    public function update(Request $request, Credential $credential)
    {
        $credential->update($this->validated($request));
        Jobs::audit('credential.update', $credential->name);

        return back()->with('success', 'Identifiant mis à jour.');
    }

    public function destroy(Credential $credential)
    {
        Jobs::audit('credential.delete', $credential->name);
        $credential->delete();

        return back()->with('success', 'Identifiant supprimé.');
    }
}
