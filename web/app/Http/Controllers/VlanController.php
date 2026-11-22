<?php

namespace App\Http\Controllers;

use App\Models\Device;
use App\Models\NetInterface;
use App\Models\Vlan;
use App\Support\Jobs;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;
use Inertia\Inertia;

class VlanController extends Controller
{
    public function index()
    {
        $ifaces = NetInterface::where('physical', true)->get(['device_id', 'mode', 'pvid', 'tagged_vlans']);
        $vlans = Vlan::orderBy('vid')->get()->map(function (Vlan $v) use ($ifaces) {
            $access = $ifaces->where('mode', 'access')->where('pvid', $v->vid);
            $trunk = $ifaces->filter(fn ($i) => in_array($v->vid, $i->tagged_vlans ?? []));

            return $v->toArray() + [
                'access_ports' => $access->count(),
                'trunk_ports' => $trunk->count(),
                'devices' => $access->merge($trunk)->pluck('device_id')->unique()->count(),
            ];
        });

        $devices = Device::where('adoption_state', 'managed')->whereIn('role', ['router', 'switch'])
            ->whereNotNull('plugin')->orderBy('name')->get(['id', 'name', 'role', 'model', 'plugin']);

        return Inertia::render('Vlans/Index', ['vlans' => $vlans, 'devices' => $devices]);
    }

    private function rules(?Vlan $vlan = null): array
    {
        return [
            'vid' => ['required', 'integer', 'between:1,4094', Rule::unique('vlans', 'vid')->ignore($vlan?->id)],
            'name' => ['required', 'string', 'max:64'],
            'description' => ['nullable', 'string', 'max:255'],
            'color' => ['nullable', 'string', 'max:16'],
            'propagate' => ['boolean'],
        ];
    }

    public function store(Request $request)
    {
        $vlan = Vlan::create($request->validate($this->rules()));
        Jobs::audit('vlan.create', "VLAN {$vlan->vid}", $vlan->toArray());

        return back()->with('success', "VLAN {$vlan->vid} créé. Utilisez « Propager » pour le déployer sur les trunks.");
    }

    public function update(Request $request, Vlan $vlan)
    {
        $vlan->update($request->validate($this->rules($vlan)));
        Jobs::audit('vlan.update', "VLAN {$vlan->vid}", $vlan->toArray());

        return back()->with('success', 'VLAN mis à jour.');
    }

    public function destroy(Vlan $vlan)
    {
        Jobs::audit('vlan.delete', "VLAN {$vlan->vid}");
        $vlan->delete();

        return back()->with('success', 'VLAN supprimé de netManager (la configuration des équipements est inchangée).');
    }

    public function propagate(Request $request)
    {
        $data = $request->validate([
            'device_id' => ['required', 'exists:devices,id'],
            'vids' => ['array'],
            'vids.*' => ['integer'],
            'dry_run' => ['boolean'],
        ]);
        $device = Device::findOrFail($data['device_id']);
        $query = Vlan::query();
        empty($data['vids']) ? $query->where('propagate', true) : $query->whereIn('vid', $data['vids']);
        $vlans = $query->orderBy('vid')->get(['vid', 'name'])->map(fn ($v) => ['vid' => $v->vid, 'name' => $v->name])->values()->all();

        if (! $vlans) {
            return response()->json(['message' => 'Aucun VLAN à propager.'], 422);
        }

        $job = Jobs::dispatch('apply', $device, [
            'ops' => [['op' => 'vlan.propagate', 'vlans' => $vlans, 'include_cpu' => $device->role === 'router']],
            'dry_run' => (bool) ($data['dry_run'] ?? true),
        ]);

        return response()->json(['job' => $job]);
    }
}
