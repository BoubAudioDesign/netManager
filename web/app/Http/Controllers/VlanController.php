<?php

namespace App\Http\Controllers;

use App\Models\Client;
use App\Models\Device;
use App\Models\FirewallZone;
use App\Models\NetInterface;
use App\Models\Vlan;
use App\Support\Jobs;
use App\Support\LeaseNames;
use App\Support\VlanTopology;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;
use Inertia\Inertia;

class VlanController extends Controller
{
    public function index()
    {
        $ifaces = NetInterface::where('physical', true)->get(['device_id', 'mode', 'pvid', 'tagged_vlans', 'is_uplink']);
        $vlans = Vlan::orderBy('vid')->get()->map(function (Vlan $v) use ($ifaces) {
            $access = $ifaces->where('mode', 'access')->where('pvid', $v->vid);
            $trunk = $ifaces->filter(fn ($i) => in_array($v->vid, $i->tagged_vlans ?? []));

            // identifiants fusionnés, pas les modèles : chargées sans `id`, deux collections Eloquent fusionnées
            // (clés = getKey(), toutes nulles) ne gardaient aucune ligne, d'où 0 équipement partout
            $present = $access->pluck('device_id')->merge($trunk->pluck('device_id'))->unique()->values();

            return $v->toArray() + [
                'access_ports' => $access->count(),
                'trunk_ports' => $trunk->count(),
                'devices' => $present->count(),
                'device_ids' => $present->all(),
            ];
        });

        $devices = Device::where('adoption_state', 'managed')->whereIn('role', ['router', 'switch'])
            ->whereNotNull('plugin')->orderBy('name')->get(['id', 'name', 'role', 'model', 'plugin']);
        // routeurs MikroTik pouvant porter la couche 3 (routeur principal en premier)
        $routers = Device::where('adoption_state', 'managed')->where('isolated', false)->where('role', 'router')->where('plugin', 'mikrotik')
            ->orderByDesc('is_seed')->orderBy('name')->get(['id', 'name', 'is_seed', 'facts'])
            ->map(fn ($d) => ['id' => $d->id, 'name' => $d->name, 'is_seed' => (bool) $d->is_seed, 'firewall' => (bool) ($d->facts['firewall'] ?? false),
                // bridges du routeur, le bridge par défaut en premier (choix proposé s'il y en a plusieurs)
                'bridges' => collect($d->facts['bridges'] ?? [])->pluck('name')->filter()->values()]);
        // cibles de propagation : routeurs, switches et bornes adoptés
        $targets = Device::where('adoption_state', 'managed')->whereIn('role', ['router', 'switch', 'ap'])
            ->orderByRaw("FIELD(role, 'router', 'switch', 'ap')")->orderBy('name')->get(['id', 'name', 'role', 'model', 'plugin', 'status']);
        $zones = FirewallZone::whereIn('device_id', $routers->pluck('id'))->where('kind', 'custom')->orderBy('position')
            ->get(['id', 'device_id', 'name', 'color', 'interfaces']);

        return Inertia::render('Vlans/Index', ['vlans' => $vlans, 'devices' => $devices, 'routers' => $routers,
            'targets' => $targets, 'zones' => $zones]);
    }

    /**
     * Baux DHCP actifs du VLAN : baux « bound » des serveurs DHCP de son interface sur le routeur maître, lus à la
     * dernière collecte (`facts.ip`). Chaque bail est complété par le client connu (emplacement : équipement, port).
     */
    public function leases(Vlan $vlan)
    {
        $router = $vlan->l3_device_id ? Device::find($vlan->l3_device_id, ['id', 'name', 'facts', 'last_sync_at']) : null;
        $iface = $vlan->l3['interface'] ?? null;
        $ip = $router?->facts['ip'] ?? [];
        $servers = collect($ip['dhcp_servers'] ?? [])->filter(fn ($s) => $iface && ($s['interface'] ?? null) === $iface);
        $names = $servers->pluck('name')->all();
        $items = collect($ip['leases']['items'] ?? [])
            ->filter(fn ($l) => in_array($l['server'] ?? null, $names, true) && ($l['status'] ?? null) === 'bound' && empty($l['disabled']))
            ->values();
        $clients = Client::with('device:id,name')->whereIn('mac', $items->pluck('mac')->filter()->unique()->values())
            ->get(['id', 'mac', 'connection', 'device_id', 'interface_name', 'ssid', 'via_uplink', 'online'])->keyBy('mac');
        $known = LeaseNames::of($items->all());

        $rows = $items->map(function ($l) use ($clients, $known) {
            $c = $l['mac'] ? $clients->get($l['mac']) : null;

            return [
                'address' => $l['active_address'] ?? $l['address'] ?? null,
                'mac' => $l['mac'] ?? null,
                'name' => $known[$l['mac'] ?? ''] ?? ($l['host'] ?? null),
                'host' => $l['host'] ?? null,
                'static' => empty($l['dynamic']),
                'expires_after' => $l['expires_after'] ?? null,
                'last_seen' => $l['last_seen'] ?? null,
                'comment' => $l['comment'] ?? null,
                'client' => $c ? [
                    'id' => $c->id, 'online' => (bool) $c->online, 'connection' => $c->connection,
                    'device' => $c->device?->only('id', 'name'), 'interface_name' => $c->interface_name,
                    'ssid' => $c->ssid, 'via_uplink' => (bool) $c->via_uplink,
                ] : null,
            ];
        })->sortBy(fn ($r) => ip2long((string) $r['address']) ?: PHP_INT_MAX)->values();

        return response()->json([
            'router' => $router?->only('id', 'name'),
            'read_at' => $router?->last_sync_at?->toIso8601String(),
            'interface' => $iface,
            'servers' => $servers->map(fn ($s) => ['name' => $s['name'], 'disabled' => (bool) ($s['disabled'] ?? false)])->values(),
            'truncated' => (bool) ($ip['leases']['truncated'] ?? false),
            'items' => $rows,
        ]);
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

    // ------------------------------------------------------------ déploiement (routeur maître → switches)
    private function root(?int $routerId): Device
    {
        $root = $routerId ? Device::findOrFail($routerId)
            : Device::where('adoption_state', 'managed')->where('role', 'router')->orderByDesc('is_seed')->orderBy('name')->first();
        abort_unless($root && $root->role === 'router', 422, 'Routeur maître introuvable.');

        return $root;
    }

    private function planInput(Request $request): array
    {
        return $request->validate([
            'router_id' => ['nullable', 'integer', 'exists:devices,id'],
            'devices' => ['array'],
            'devices.*' => ['integer'],
            'redundant' => ['boolean'],
        ]);
    }

    /** Plan de propagation : équipements traversés et ports taggés (sans rien modifier). */
    public function plan(Request $request, Vlan $vlan)
    {
        $data = $this->planInput($request);

        return response()->json(VlanTopology::plan($this->root($data['router_id'] ?? null), $data['devices'] ?? [], (bool) ($data['redundant'] ?? true)));
    }

    /**
     * Prévisualisation du déploiement : une tâche (dry-run) par équipement — couche 3 et DHCP sur le routeur maître,
     * VLAN déclaré, nommé et taggé sur les ports de la topologie partout ailleurs. Chaque tâche est ensuite confirmée.
     */
    public function deploy(Request $request, Vlan $vlan)
    {
        $data = $this->planInput($request) + $request->validate([
            'l3' => ['nullable', 'array'],
            'l3.address' => ['nullable', 'string', 'max:43', 'regex:/^\d{1,3}(\.\d{1,3}){3}\/\d{1,2}$/'],
            'l3.dhcp_enabled' => ['boolean'],
            'l3.ranges' => ['nullable', 'string', 'max:255'],
            'l3.dns' => ['nullable', 'string', 'max:255'],
            'l3.domain' => ['nullable', 'string', 'max:64'],
            'l3.lease_time' => ['nullable', 'string', 'max:16'],
            'l3.ntp' => ['nullable', 'string', 'max:255'],
            'bridge' => ['nullable', 'string', 'max:64'],
        ]);
        $root = $this->root($data['router_id'] ?? null);
        $plan = VlanTopology::plan($root, $data['devices'] ?? [], (bool) ($data['redundant'] ?? true));
        $l3 = $data['l3'] ?? null;
        $routed = ($l3['address'] ?? null) || $vlan->l3_device_id === $root->id;
        $item = ['vid' => $vlan->vid, 'name' => $vlan->name];

        $jobs = [];
        foreach ($plan['devices'] as $d) {
            if ($d['role'] === 'ap' || ! $d['plugin']) {
                continue;
            }
            $ops = [];
            if ($d['root'] && ($l3['address'] ?? null)) {
                abort_unless($root->plugin === 'mikrotik', 422, 'Couche 3 et DHCP : routeur MikroTik uniquement.');
                $ops[] = ['op' => 'vlan.l3', 'vid' => $vlan->vid, 'name' => $vlan->name, 'address' => $l3['address'], 'ports' => $d['ports'],
                    'bridge' => $data['bridge'] ?? null,
                    'dhcp' => ['enabled' => (bool) ($l3['dhcp_enabled'] ?? false), 'ranges' => $l3['ranges'] ?? '',
                        'dns' => $l3['dns'] ?? '', 'domain' => $l3['domain'] ?? '', 'lease_time' => $l3['lease_time'] ?? '1d',
                        'ntp' => $l3['ntp'] ?? '']];
            }
            if ($d['ports'] || $d['root']) {
                $ops[] = ['op' => 'vlan.propagate', 'vlans' => [$item], 'ports' => $d['ports'], 'rename' => true,
                    'include_cpu' => $d['root'] && $routed] + ($d['root'] && ($data['bridge'] ?? null) ? ['bridge' => $data['bridge']] : []);
            }
            if ($ops) {
                $device = Device::find($d['id']);
                $jobs[] = ['device' => ['id' => $device->id, 'name' => $device->name, 'root' => $d['root']],
                    'job' => Jobs::dispatch('apply', $device, ['ops' => $ops, 'dry_run' => true])];
            }
        }
        abort_unless($jobs, 422, 'Rien à déployer : aucun équipement géré sur le chemin.');

        return response()->json(['jobs' => $jobs, 'plan' => $plan]);
    }

    /** Range l'interface du VLAN (routeur maître) dans une zone du pare-feu, existante ou nouvelle. */
    public function zone(Request $request, Vlan $vlan)
    {
        $data = $request->validate(['zone' => ['required']]);
        $vlan->refresh();
        $iface = $vlan->l3['interface'] ?? null;
        $device = $vlan->l3_device_id ? Device::find($vlan->l3_device_id) : null;
        abort_unless($iface && $device, 422, "Interface du VLAN pas encore relue sur le routeur : synchroniser puis réessayer.");
        abort_unless($device->facts['firewall'] ?? false, 422, 'Pare-feu non pris en charge sur ce routeur.');
        // retirée des autres zones du routeur (une interface n'appartient qu'à une zone)
        foreach (FirewallZone::where('device_id', $device->id)->get() as $z) {
            if (in_array($iface, $z->interfaces ?? [], true)) {
                $z->update(['interfaces' => array_values(array_diff($z->interfaces, [$iface]))]);
            }
        }
        if ($data['zone'] === 'new') {
            $count = FirewallZone::where('device_id', $device->id)->where('kind', 'custom')->count();
            $zone = FirewallZone::create(['device_id' => $device->id, 'name' => mb_substr($vlan->name, 0, 64), 'kind' => 'custom',
                'color' => $vlan->color ?: '#64748b', 'interfaces' => [$iface], 'position' => $count + 1]);
        } else {
            $zone = FirewallZone::where('device_id', $device->id)->where('kind', 'custom')->findOrFail((int) $data['zone']);
            $zone->update(['interfaces' => array_values(array_unique([...($zone->interfaces ?? []), $iface]))]);
        }
        $device->forceFill(['firewall_changed_at' => now()])->save();
        Jobs::audit('firewall.zone.update', $device->name, ['zone' => $zone->id, 'interface' => $iface, 'vlan' => $vlan->vid]);

        return response()->json(['zone' => $zone->only('id', 'name'), 'device_id' => $device->id]);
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
