<?php

namespace App\Http\Controllers;

use App\Models\Device;
use App\Models\MonitoredLink;
use App\Models\NetInterface;
use App\Support\Jobs;
use App\Support\Traffic;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;
use Inertia\Inertia;

/** Trafic des interfaces : liaisons suivies, valeurs instantanées et historique. */
class TrafficController extends Controller
{
    public function index(Request $request)
    {
        $canEdit = $request->user()->hasRole('operator');

        return Inertia::render('Traffic/Index', [
            'links' => fn () => Traffic::links(),
            'devices' => fn () => self::devices(),
            'suggestions' => fn () => $canEdit ? Traffic::suggestions() : [],
            'kinds' => Traffic::KINDS,
            'rawHours' => Traffic::rawHours(),
        ]);
    }

    /** Liaisons et équipements, pour les widgets du tableau de bord (choix et affichage). */
    public function catalog()
    {
        return response()->json(['links' => Traffic::links(), 'devices' => self::devices(), 'kinds' => Traffic::KINDS]);
    }

    /** Interfaces d'un équipement, avec les valeurs instantanées. */
    public function interfaces(Device $device)
    {
        return response()->json(NetInterface::with('device:id,name,status')->where('device_id', $device->id)
            ->orderBy('physical', 'desc')->orderBy('position')->orderBy('name')->get()
            ->map(fn (NetInterface $i) => Traffic::describe($i) + ['rx_bps' => $i->rx_bps, 'tx_bps' => $i->tx_bps])->values());
    }

    /** Ce qui est branché sur le port (nom et IP), pour l'en-tête de la fenêtre de trafic. */
    public function attached(NetInterface $interface)
    {
        return response()->json(Traffic::attached($interface->load('device')));
    }

    public function series(Request $request, NetInterface $interface)
    {
        $data = $request->validate([
            'from' => ['required', 'integer', 'min:0'],
            'to' => ['nullable', 'integer', 'gt:from'],
        ]);

        return response()->json(Traffic::series($interface->id, (int) $data['from'], (int) ($data['to'] ?? time())));
    }

    public function live(Request $request)
    {
        $data = $request->validate(['ids' => ['required', 'array', 'max:200'], 'ids.*' => ['integer']]);

        return response()->json(['at' => now()->toIso8601String(), 'interfaces' => Traffic::live($data['ids'])]);
    }

    // ---- liaisons (opérateurs)

    public function store(Request $request)
    {
        $data = $this->validated($request);
        $data['position'] = (int) MonitoredLink::max('position') + 1;
        $link = MonitoredLink::create($data);
        Jobs::audit('traffic.link.create', $link->name, $link->only('id', 'name', 'kind', 'interface_id'));

        return back()->with('success', "Liaison « {$link->name} » ajoutée.");
    }

    public function update(Request $request, MonitoredLink $link)
    {
        $link->update($this->validated($request));
        Jobs::audit('traffic.link.update', $link->name, $link->only('id', 'name', 'kind', 'interface_id'));

        return back()->with('success', "Liaison « {$link->name} » modifiée.");
    }

    public function destroy(MonitoredLink $link)
    {
        $link->delete();
        Jobs::audit('traffic.link.delete', $link->name, $link->only('id', 'name'));

        return back()->with('success', "Liaison « {$link->name} » retirée (l'historique de l'interface est conservé).");
    }

    private function validated(Request $request): array
    {
        $data = $request->validate([
            'name' => ['required', 'string', 'max:64'],
            'kind' => ['required', Rule::in(array_keys(Traffic::KINDS))],
            'interface_id' => ['required', 'integer', 'exists:interfaces,id'],
            'invert' => ['boolean'],
            'capacity_in_mbps' => ['nullable', 'integer', 'min:1', 'max:1000000'],
            'capacity_out_mbps' => ['nullable', 'integer', 'min:1', 'max:1000000'],
        ]);

        return $data + ['invert' => false, 'capacity_in_mbps' => null, 'capacity_out_mbps' => null];
    }

    public static function devices(): array
    {
        return Device::where('adoption_state', 'managed')->orderBy('name')->get(['id', 'name', 'role', 'status', 'poll_interval', 'snmp_state'])
            ->map(fn (Device $d) => $d->only('id', 'name', 'role', 'status') + ['realtime' => $d->snmp_state === 'ok'])->all();
    }
}
