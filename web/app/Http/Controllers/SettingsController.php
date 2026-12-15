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
                'client_offline_minutes' => (int) Setting::read('client_offline_minutes', 10),
                'client_retention_days' => (int) Setting::read('client_retention_days', 7),
                'skip_preview' => (bool) Setting::read('skip_preview', false),
                'skip_config_save' => (bool) Setting::read('skip_config_save', false),
            ],
            'snmp' => [
                'snmp_community' => (string) Setting::read('snmp_community', ''),
                'snmp_trap_host' => (string) (Setting::read('snmp_trap_host') ?: Setting::read('radius_server_ip', '')),
                'snmp_poll_interval' => (int) Setting::read('snmp_poll_interval', 10),
                'stats_raw_hours' => \App\Support\Traffic::rawHours(),
                'poll_interval_snmp' => (int) Setting::read('poll_interval_snmp', 900),
                'link_check_seconds' => (int) Setting::read('link_check_seconds', 30),
            ],
            'snmpDevices' => Device::where('adoption_state', 'managed')->whereNotNull('plugin')->where('role', '!=', 'ap')
                ->orderBy('name')->get()->map(fn (Device $d) => [
                    'id' => $d->id, 'name' => $d->name, 'host' => $d->host, 'plugin' => $d->plugin, 'status' => $d->status,
                    'snmp_state' => $d->snmp_state, 'poll_interval' => $d->poll_interval,
                    'snmp_error' => $d->snmp_error, 'snmp_polled_at' => $d->snmp_polled_at?->toIso8601String(),
                    'configurable' => (bool) ($d->facts['snmp_configurable'] ?? false),
                ]),
            'devices' => Device::whereIn('role', ['router', 'switch'])->orderBy('name')->get(['id', 'name', 'host', 'role']),
            'credentials' => Credential::orderBy('name')->get(),
            'users' => User::orderBy('name')->get(['id', 'name', 'email', 'role', 'group_id', 'created_at']),
            'groups' => \App\Models\Group::withCount(['users', 'networkUsers', 'endpoints'])->orderBy('name')->get(),
            'networkUsers' => \App\Models\NetworkUser::orderBy('name')->get(['id', 'name', 'group_id']),
            'endpoints' => \App\Models\Endpoint::orderBy('name')->get(['id', 'name', 'mac', 'group_id']),
            'vlans' => \App\Models\Vlan::orderBy('vid')->get(['id', 'vid', 'name']),
            'scopeDevices' => Device::where('adoption_state', 'managed')->orderBy('name')->get(['id', 'name', 'role']),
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
            'client_offline_minutes' => ['required', 'integer', 'min:2', 'max:1440'],
            'client_retention_days' => ['required', 'integer', 'min:0', 'max:3650'],
            'skip_preview' => ['boolean'],
            'skip_config_save' => ['boolean'],
        ]);
        $data['skip_preview'] = (bool) ($data['skip_preview'] ?? false);
        $data['skip_config_save'] = (bool) ($data['skip_config_save'] ?? false);

        Device::where('is_seed', true)->update(['is_seed' => false]);
        if ($data['seed_device_id']) {
            Device::whereKey($data['seed_device_id'])->update(['is_seed' => true]);
        }
        foreach (['default_credential_id', 'ap_default_credential_id', 'poll_interval', 'discovery_interval',
            'client_offline_minutes', 'client_retention_days', 'skip_preview', 'skip_config_save'] as $key) {
            Setting::put($key, $data[$key]);
        }
        Jobs::audit('settings.update', null, $data);

        return back()->with('success', 'Paramètres enregistrés.');
    }

    /** Supervision temps réel (SNMP) : communauté, destinataire des traps, cadences. */
    public function snmp(Request $request)
    {
        $data = $request->validate([
            'snmp_community' => ['required', 'string', 'min:8', 'max:32', 'regex:/^[A-Za-z0-9_.-]+$/'],
            'snmp_trap_host' => ['required', 'ip'],
            'snmp_poll_interval' => ['required', 'integer', 'min:10', 'max:300'],
            'stats_raw_hours' => ['required', 'integer', 'min:1', 'max:168'],
            'poll_interval_snmp' => ['required', 'integer', 'min:300', 'max:86400'],
            'link_check_seconds' => ['required', 'integer', 'min:10', 'max:3600'],
        ], ['snmp_community.regex' => 'Lettres, chiffres, « . », « - » et « _ » uniquement.']);

        $changed = $data['snmp_community'] !== Setting::read('snmp_community')
            || $data['snmp_trap_host'] !== Setting::read('snmp_trap_host');
        foreach ($data as $key => $value) {
            Setting::put($key, $value);
        }
        Jobs::audit('settings.snmp', null, collect($data)->except('snmp_community')->all());

        return back()->with('success', $changed
            ? 'Paramètres enregistrés. Reconfigurez les équipements pour appliquer la nouvelle communauté / adresse.'
            : 'Paramètres enregistrés.');
    }

    /** Intervalle de sondage propre à un équipement (10 à 300 s) ; vide = réglage global. */
    public function pollInterval(Request $request, Device $device)
    {
        $data = $request->validate(['poll_interval' => ['nullable', 'integer', 'min:10', 'max:300']]);
        $device->update(['poll_interval' => $data['poll_interval'] ?? null]);
        Jobs::audit('settings.poll_interval', $device->name, $data);

        return back()->with('success', $device->poll_interval
            ? "{$device->name} : sondage toutes les {$device->poll_interval} s."
            : "{$device->name} : intervalle de sondage par défaut.");
    }

    /** Configure la supervision SNMP sur tous les équipements compatibles non encore suivis. */
    public function snmpConfigureAll(Request $request)
    {
        $all = $request->boolean('all');
        $count = 0;
        foreach (Device::where('adoption_state', 'managed')->whereNotNull('host')->get() as $d) {
            if (! ($d->facts['snmp_configurable'] ?? false) || (! $all && $d->snmp_state === 'ok')) {
                continue;
            }
            Jobs::dispatch('apply', $d, ['ops' => [['op' => 'snmp.configure']], 'dry_run' => false]);
            $count++;
        }

        return back()->with('success', $count
            ? "Configuration SNMP lancée sur {$count} équipement(s)."
            : 'Tous les équipements compatibles sont déjà suivis en temps réel.');
    }
}
