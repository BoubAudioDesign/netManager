<?php

namespace App\Http\Controllers;

use App\Models\ConfigExport;
use App\Models\Credential;
use App\Models\Device;
use App\Models\Endpoint;
use App\Models\NetJob;
use App\Models\Vlan;
use App\Support\Jobs;
use App\Support\Presenter;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;
use Inertia\Inertia;

class DeviceController extends Controller
{
    public const PLUGINS = ['mikrotik', 'procurve', 'comware', 'netgear', 'snmp'];

    public function index()
    {
        $devices = Device::with('credential:id,name')
            ->withCount([
                'clients as clients_count' => fn ($q) => $q->where('online', true),
                'interfaces as ports_total' => fn ($q) => $q->where('physical', true),
                'interfaces as ports_up' => fn ($q) => $q->where('physical', true)->where('oper_up', true),
            ])
            ->orderByRaw("FIELD(adoption_state, 'pending', 'adopting', 'managed', 'ignored')")
            ->orderByRaw("FIELD(role, 'router', 'switch', 'ap', 'other')")
            ->orderBy('name')
            ->get()
            ->map(fn (Device $d) => Presenter::device($d) + [
                'credential' => $d->credential?->name,
                'clients_count' => $d->clients_count,
                'ports_total' => $d->ports_total,
                'ports_up' => $d->ports_up,
            ]);

        return Inertia::render('Devices/Index', [
            'devices' => $devices,
            'credentials' => Credential::orderBy('name')->get(['id', 'name']),
            'plugins' => self::PLUGINS,
            'hasSeed' => Device::where('is_seed', true)->exists(),
        ]);
    }

    private function details(Device $device): array
    {
        $device->load(['interfaces', 'neighbors.remoteDevice:id,name,role', 'credential:id,name', 'controller:id,name']);
        $clients = $device->clients()->where('online', true)->orderBy('interface_name')->get();
        $active = self::activeVlans($device, $clients);
        $endpoints = self::endpointNames($device, $clients);

        return [
            'device' => Presenter::device($device) + [
                'credential' => $device->credential?->name,
                'controller' => $device->controller?->only('id', 'name'),
            ],
            'interfaces' => $device->interfaces
                ->map(fn ($i) => [
                    'active_vlans' => ! $i->mac_auth ? [] : ($i->active_vlans ?? $active[$i->name] ?? []),
                    'endpoint_names' => $endpoints[$i->name] ?? [],
                ] + Presenter::iface($i))
                ->values(),
            'neighbors' => $device->neighbors->map(fn ($n) => [
                'interface' => $n->interface_name, 'identity' => $n->remote_identity, 'address' => $n->remote_address,
                'mac' => $n->remote_mac, 'board' => $n->remote_board, 'platform' => $n->remote_platform,
                'remote_interface' => $n->remote_interface,
                'device' => $n->remoteDevice?->only('id', 'name', 'role'),
            ])->values(),
            'clients' => Presenter::clients($clients),
            'busy_ports' => self::busyPorts($device),
            'aps' => $device->isCapsmanController()
                ? $device->managedAps()->withCount(['clients as clients_count' => fn ($q) => $q->where('online', true)])
                    ->orderBy('name')->get(['id', 'name', 'status', 'model', 'host', 'os_version', 'adoption_state'])
                : [],
            'vlans' => Vlan::orderBy('vid')->get(['id', 'vid', 'name', 'color']),
            'exports' => ConfigExport::with('user:id,name')->where('device_id', $device->id)->orderByDesc('id')->limit(10)
                ->get(['id', 'format', 'extension', 'size', 'created_at', 'checked_at', 'user_id'])
                ->map(fn (ConfigExport $e) => $e->only('id', 'format', 'extension', 'size') + [
                    'created_at' => $e->created_at?->toIso8601String(), 'checked_at' => $e->checked_at?->toIso8601String(),
                    'user' => $e->user?->name,
                ]),
        ];
    }

    /**
     * Ports concernés par une modification en attente ou en cours (tâches non simulées) :
     * nom du port → queued | running. La clé « * » signale une tâche sans port précis.
     */
    public static function busyPorts(Device $device): object
    {
        $busy = [];
        $jobs = NetJob::where('device_id', $device->id)->whereIn('status', ['queued', 'running'])
            ->whereIn('type', ['apply', 'port_bounce'])->get(['id', 'type', 'status', 'payload']);
        foreach ($jobs as $job) {
            if ($job->payload['dry_run'] ?? false) {
                continue;
            }
            $names = $job->type === 'port_bounce' ? [$job->payload['interface'] ?? null] : [];
            foreach ($job->payload['ops'] ?? [] as $op) {
                $names[] = $op['interface'] ?? null;
                foreach (['interfaces', 'ports'] as $key) {
                    foreach ((array) ($op[$key] ?? []) as $n) {
                        $names[] = $n;
                    }
                }
            }
            $names = array_filter($names, 'is_string') ?: ['*'];
            foreach ($names as $n) {
                if (($busy[$n] ?? null) !== 'running') {
                    $busy[$n] = $job->status;
                }
            }
        }

        return (object) $busy;
    }

    public function show(Device $device)
    {
        $jobs = NetJob::where('device_id', $device->id)->with('user:id,name')->latest('id')->limit(15)->get()
            ->map(fn ($j) => [
                'id' => $j->id, 'type' => $j->type, 'status' => $j->status, 'error' => $j->error,
                'user' => $j->user?->name, 'dry_run' => (bool) ($j->payload['dry_run'] ?? false),
                'created_at' => $j->created_at?->toIso8601String(),
            ]);

        return Inertia::render('Devices/Show', $this->details($device) + [
            'jobs' => $jobs,
            'credentials' => Credential::orderBy('name')->get(['id', 'name']),
            'plugins' => self::PLUGINS,
        ]);
    }

    public function panel(Device $device)
    {
        return response()->json($this->details($device));
    }

    private function rules(?Device $device = null): array
    {
        return [
            'name' => ['required', 'string', 'max:255'],
            'host' => ['required', 'string', 'max:255'],
            'plugin' => ['nullable', Rule::in(self::PLUGINS)],
            'driver' => ['nullable', 'string', 'max:64'],
            'role' => ['required', Rule::in(['router', 'switch', 'ap', 'other'])],
            'credential_id' => ['nullable', 'exists:credentials,id'],
            'is_seed' => ['boolean'],
        ];
    }

    public function store(Request $request)
    {
        $data = $request->validate($this->rules());
        if (! empty($data['is_seed'])) {
            Device::where('is_seed', true)->update(['is_seed' => false]);
        }
        $device = Device::create($data + ['adoption_state' => 'managed', 'status' => 'unknown']);
        Jobs::audit('device.create', $device->name, $data);
        if ($device->plugin) {
            Jobs::dispatch('collect', $device);
        }

        return back()->with('success', "Équipement « {$device->name} » ajouté, synchronisation lancée.");
    }

    public function update(Request $request, Device $device)
    {
        $data = $request->validate($this->rules($device));
        if (! empty($data['is_seed'])) {
            Device::where('is_seed', true)->where('id', '!=', $device->id)->update(['is_seed' => false]);
        }
        $device->update($data);
        Jobs::audit('device.update', $device->name, $data);

        return back()->with('success', 'Équipement mis à jour.');
    }

    public function destroy(Device $device)
    {
        Jobs::audit('device.delete', $device->name);
        $device->delete();

        return redirect('/devices')->with('success', 'Équipement supprimé.');
    }

    public function sync(Device $device)
    {
        return response()->json(['job' => Jobs::dispatch('collect', $device)]);
    }

    public function test(Device $device)
    {
        return response()->json(['job' => Jobs::dispatch('test', $device)]);
    }

    public function discover()
    {
        $seed = Device::where('is_seed', true)->first();
        if (! $seed) {
            return response()->json(['message' => 'Définissez d\'abord le routeur principal (Paramètres → Découverte).'], 422);
        }

        return response()->json(['job' => Jobs::dispatch('discover', $seed)]);
    }

    public function adopt(Request $request, Device $device)
    {
        $data = $request->validate(['credential_id' => ['nullable', 'exists:credentials,id']]);
        if (! empty($data['credential_id'])) {
            $device->credential_id = $data['credential_id'];
        } elseif (! $device->credential_id && $device->plugin && $device->role !== 'ap') {
            // identifiant le plus utilisé par les équipements adoptés du même type (ex. autre switch ProCurve)
            $device->credential_id = Device::where('adoption_state', 'managed')->where('plugin', $device->plugin)
                ->whereNotNull('credential_id')->where('id', '!=', $device->id)
                ->selectRaw('credential_id, COUNT(*) n')->groupBy('credential_id')->orderByDesc('n')
                ->value('credential_id');
        }

        if ($device->role === 'ap') {
            $controller = Device::where('adoption_state', 'managed')->get()->first(fn ($d) => $d->isCapsmanController())
                ?? Device::where('is_seed', true)->first();
            if (! $controller) {
                return response()->json(['message' => 'Aucun contrôleur CAPsMAN disponible.'], 422);
            }
            $device->adoption_state = 'adopting';
            $device->save();
            $job = Jobs::dispatch('adopt', $device, [
                'controller_device_id' => $controller->id,
                'credential_id' => $data['credential_id'] ?? null,
            ]);
        } else {
            $device->adoption_state = 'managed';
            $device->save();
            Jobs::audit('device.adopt', $device->name);
            $job = Jobs::dispatch('collect', $device);
        }

        return response()->json(['job' => $job]);
    }

    /** Annule « Ignorer » : l'équipement revient en attente d'adoption. */
    public function restore(Device $device)
    {
        abort_unless($device->adoption_state === 'ignored', 422, "Cet équipement n'est pas ignoré.");
        $device->update(['adoption_state' => 'pending']);
        Jobs::audit('device.restore', $device->name);

        return back()->with('success', "« {$device->name} » remis en attente d'adoption.");
    }

    public function ignore(Device $device)
    {
        $device->update(['adoption_state' => 'ignored']);
        Jobs::audit('device.ignore', $device->name);

        return back()->with('success', "« {$device->name} » ignoré.");
    }

    /** Enregistre la configuration courante de l'équipement comme configuration de démarrage. */
    public function saveConfig(Device $device)
    {
        abort_unless($device->facts['config_save'] ?? false, 422, "Enregistrement de la configuration non pris en charge pour cet équipement.");
        $job = Jobs::dispatch('apply', $device, ['ops' => [['op' => 'config.save']], 'dry_run' => false]);

        return response()->json(['job' => $job]);
    }

    /** Supervision temps réel : configure l'agent SNMP et les traps sur l'équipement (prévisualisation puis application). */
    public function snmp(Request $request, Device $device)
    {
        abort_unless($device->facts['snmp_configurable'] ?? false, 422, 'Configuration SNMP non prise en charge pour cet équipement.');
        $job = Jobs::dispatch('apply', $device, [
            'ops' => [['op' => 'snmp.configure']],
            'dry_run' => $request->boolean('dry_run', true),
        ]);

        return response()->json(['job' => $job]);
    }

    public function position(Request $request, Device $device)
    {
        $data = $request->validate(['x' => ['required', 'numeric'], 'y' => ['required', 'numeric']]);
        $device->update(['map_x' => $data['x'], 'map_y' => $data['y']]);

        return response()->noContent();
    }

    /**
     * Noms des devices déclarés dans « Accès réseau » vus sur chaque port d'accès
     * (clients de la table MAC et voisins LLDP/CDP), par port.
     *
     * @return array<string, list<string>>
     */
    private static function endpointNames(Device $device, $clients): array
    {
        // ports montants exclus (trop de MAC), sauf en authentification MAC : chaque MAC y est un device authentifié
        $uplinks = $device->interfaces->where('is_uplink', true)->where('mac_auth', false)->pluck('name')->all();
        $seen = []; // [port, mac_norm]
        foreach ($clients as $c) {
            if ($c->interface_name && ! in_array($c->interface_name, $uplinks, true) && ($n = Endpoint::normalizeMac($c->mac))) {
                $seen[] = [$c->interface_name, $n];
            }
        }
        foreach ($device->neighbors as $nb) {
            if ($n = Endpoint::normalizeMac($nb->remote_mac)) {
                $seen[] = [$nb->interface_name, $n];
            }
        }
        if (! $seen) {
            return [];
        }
        $names = Endpoint::whereIn('mac_norm', array_unique(array_column($seen, 1)))->pluck('name', 'mac_norm');

        $out = [];
        foreach ($seen as [$port, $norm]) {
            if (isset($names[$norm]) && ! in_array($names[$norm], $out[$port] ?? [], true)) {
                $out[$port][] = $names[$norm];
            }
        }

        return $out;
    }

    /**
     * VLAN actifs par port en authentification MAC, quand le plug-in ne lit pas les sessions de l'équipement :
     * VLAN appris dans la table MAC du switch, à défaut le VLAN attribué au device autorisé (Accès réseau).
     *
     * @return array<string, list<int>>
     */
    private static function activeVlans(Device $device, $clients): array
    {
        $ports = $device->interfaces->where('mac_auth', true)->pluck('name')->all();
        $onPorts = $clients->where('connection', 'wired')->whereIn('interface_name', $ports);
        if ($onPorts->isEmpty()) {
            return [];
        }
        $norms = $onPorts->map(fn ($c) => Endpoint::normalizeMac($c->mac))->filter()->values();
        $endpoints = Endpoint::with('networkUser')->whereIn('mac_norm', $norms)->get()->keyBy('mac_norm');

        $out = [];
        foreach ($onPorts as $c) {
            $vlan = $c->vlan ?: $endpoints->get(Endpoint::normalizeMac($c->mac))?->effectiveVlan();
            if ($vlan) {
                $out[$c->interface_name][] = (int) $vlan;
            }
        }

        return array_map(fn ($v) => array_values(array_unique($v)), $out);
    }
}
