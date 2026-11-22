<?php

namespace App\Http\Controllers;

use App\Models\Credential;
use App\Models\Device;
use App\Models\Setting;
use App\Models\User;
use App\Support\Jobs;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Http;
use Inertia\Inertia;

class SettingsController extends Controller
{
    public function index(Request $request)
    {
        $plugins = ['plugins' => [], 'errors' => [], 'unreachable' => true];
        try {
            $response = Http::timeout(2)->get(rtrim(config('netmanager.engine_url'), '/').'/plugins');
            if ($response->ok()) {
                $plugins = $response->json() + ['unreachable' => false];
            }
        } catch (\Throwable) {
            // moteur arrêté : l'interface reste utilisable
        }

        return Inertia::render('Settings/Index', [
            'tab' => $request->query('tab', 'general'),
            'settings' => [
                'seed_device_id' => Device::where('is_seed', true)->value('id'),
                'default_credential_id' => Setting::read('default_credential_id'),
                'ap_default_credential_id' => Setting::read('ap_default_credential_id'),
                'poll_interval' => (int) Setting::read('poll_interval', 300),
                'discovery_interval' => (int) Setting::read('discovery_interval', 3600),
            ],
            'devices' => Device::whereIn('role', ['router', 'switch'])->orderBy('name')->get(['id', 'name', 'host', 'role']),
            'credentials' => Credential::orderBy('name')->get(),
            'users' => User::orderBy('name')->get(['id', 'name', 'email', 'role', 'created_at']),
            'plugins' => $plugins,
        ]);
    }

    public function update(Request $request)
    {
        $data = $request->validate([
            'seed_device_id' => ['nullable', 'exists:devices,id'],
            'default_credential_id' => ['nullable', 'exists:credentials,id'],
            'ap_default_credential_id' => ['nullable', 'exists:credentials,id'],
            'poll_interval' => ['required', 'integer', 'min:30', 'max:86400'],
            'discovery_interval' => ['required', 'integer', 'min:0', 'max:604800'],
        ]);

        Device::where('is_seed', true)->update(['is_seed' => false]);
        if ($data['seed_device_id']) {
            Device::whereKey($data['seed_device_id'])->update(['is_seed' => true]);
        }
        foreach (['default_credential_id', 'ap_default_credential_id', 'poll_interval', 'discovery_interval'] as $key) {
            Setting::put($key, $data[$key]);
        }
        Jobs::audit('settings.update', null, $data);

        return back()->with('success', 'Paramètres enregistrés.');
    }
}
