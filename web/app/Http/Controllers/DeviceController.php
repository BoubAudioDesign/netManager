<?php

namespace App\Http\Controllers;

use App\Models\Credential;
use App\Models\Device;
use App\Models\NetJob;
use App\Models\Vlan;
use App\Support\Jobs;
use App\Support\Presenter;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;
use Inertia\Inertia;

class DeviceController extends Controller
{
    public const PLUGINS = ['mikrotik', 'procurve', 'comware', 'snmp'];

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

        return [
            'device' => Presenter::device($device) + [
                'credential' => $device->credential?->name,
                'controller' => $device->controller?->only('id', 'name'),
            ],
            'interfaces' => $device->interfaces->map(fn ($i) => Presenter::iface($i))->values(),
            'neighbors' => $device->neighbors->map(fn ($n) => [
                'interface' => $n->interface_name, 'identity' => $n->remote_identity, 'address' => $n->remote_address,
                'mac' => $n->remote_mac, 'board' => $n->remote_board, 'platform' => $n->remote_platform,
                'remote_interface' => $n->remote_interface,
                'device' => $n->remoteDevice?->only('id', 'name', 'role'),
            ])->values(),
            'clients' => $device->clients()->where('online', true)->orderBy('interface_name')->get(),
            'aps' => $device->isCapsmanController()
                ? $device->managedAps()->withCount(['clients as clients_count' => fn ($q) => $q->where('online', true)])
                    ->orderBy('name')->get(['id', 'name', 'status', 'model', 'host', 'os_version', 'adoption_state'])
                : [],
            'vlans' => Vlan::orderBy('vid')->get(['id', 'vid', 'name', 'color']),
        ];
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

    public function ignore(Device $device)
    {
        $device->update(['adoption_state' => 'ignored']);
        Jobs::audit('device.ignore', $device->name);

        return back()->with('success', "« {$device->name} » ignoré.");
    }

    public function position(Request $request, Device $device)
    {
        $data = $request->validate(['x' => ['required', 'numeric'], 'y' => ['required', 'numeric']]);
        $device->update(['map_x' => $data['x'], 'map_y' => $data['y']]);

        return response()->noContent();
    }
}
