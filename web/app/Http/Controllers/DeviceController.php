<?php

namespace App\Http\Controllers;

use App\Models\Client;
use App\Models\ConfigExport;
use App\Models\Credential;
use App\Models\Device;
use App\Models\Endpoint;
use App\Models\NetJob;
use App\Models\Vlan;
use App\Support\Jobs;
use App\Support\Plugins;
use App\Support\Presenter;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Http;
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

    /** Fenêtre « Journal en direct » (ouverte à part, sans le menu) ; équipements dont le plug-in a la capacité « log ». */
    public function logWindow(Device $device)
    {
        abort_unless(Plugins::supports($device->plugin, 'log'), 404, 'Cet équipement ne propose pas de journal en temps réel.');

        return Inertia::render('Devices/Log', ['device' => $device->only('id', 'name', 'host', 'plugin', 'model')]);
    }

    /** Nouvelles entrées du journal de l'équipement, lues par le moteur (connexion gardée ouverte entre deux lectures). */
    public function logFeed(Request $request, Device $device)
    {
        abort_unless(Plugins::supports($device->plugin, 'log'), 404);
        try {
            $response = Http::timeout(20)->get(rtrim(config('netmanager.engine_url'), '/')."/devices/{$device->id}/log", array_filter([
                'cursor' => $request->query('cursor'),
                'limit' => min(1000, max(1, (int) $request->query('limit', 200))),
            ], fn ($v) => $v !== null && $v !== ''));
        } catch (\Throwable $e) {
            return response()->json(['message' => 'Moteur injoignable : '.$e->getMessage()], 502);
        }
        if (! $response->ok()) {
            return response()->json(['message' => $response->json('detail') ?: 'Lecture du journal impossible'], $response->status() >= 500 ? 502 : 422);
        }

        return response()->json($response->json());
    }

    private function details(Device $device): array
    {
        $device->load(['interfaces', 'neighbors.remoteDevice:id,name,role', 'credential:id,name', 'controller:id,name']);
        // voisin sur un port déconnecté depuis la dernière synchronisation (trap / sondage) : périmé, masqué
        $down = $device->interfaces->where('oper_up', false)->pluck('name')->all();
        $device->setRelation('neighbors', $device->neighbors->reject(fn ($n) => in_array($n->interface_name, $down, true))->values());
        $neighborIps = Client::whereIn('mac', $device->neighbors->pluck('remote_mac')->filter()->all())->pluck('ip', 'mac');
        $clients = $device->clients()->where('online', true)->orderBy('interface_name')->get();
        $active = self::activeVlans($device, $clients);
        $endpoints = self::endpointNames($device, $clients);
        $connected = self::connected($device, $clients, $neighborIps);
        $internet = \App\Support\InternetLinks::of($device);

        return [
            'device' => Presenter::device($device) + [
                'capabilities' => Plugins::capabilities($device->plugin),
                'credential' => $device->credential?->name,
                'controller' => $device->controller?->only('id', 'name'),
            ],
            'interfaces' => $device->interfaces
                ->map(fn ($i) => [
                    'active_vlans' => ! $i->mac_auth ? [] : ($i->active_vlans ?? $active[$i->name] ?? []),
                    'endpoint_names' => $endpoints[$i->name] ?? [],
                    'connected' => $connected[$i->name] ?? ['items' => [], 'total' => 0],
                    // liaison Internet (routeur) : mode manuel ou détection automatique
                    'internet' => $internet[$i->name] ?? null,
                    // couleur de bordure de la face avant : VLAN auquel le port est raccordé
                ] + \App\Support\PortVlan::of($i, ! $i->mac_auth ? [] : ($i->active_vlans ?? $active[$i->name] ?? [])) + Presenter::iface($i))
                ->values(),
            'neighbors' => $device->neighbors->map(fn ($n) => [
                'interface' => $n->interface_name, 'identity' => $n->remoteDevice?->name ?: $n->remote_identity, 'address' => $n->remote_address,
                'mac' => $n->remote_mac, 'board' => $n->remote_board, 'platform' => $n->remote_platform,
                'client_ip' => $n->remote_mac ? ($neighborIps[$n->remote_mac] ?? null) : null,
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
            ->whereIn('type', ['apply', 'port_bounce', ...\App\Support\Jobs::FIRMWARE])->get(['id', 'type', 'status', 'payload']);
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
            // routeur isolé (NAT) : ce qui est derrière lui n'est pas intégré au reste du réseau
            'isolated' => ['boolean'],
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
        $isolating = ! empty($data['isolated']) && ! $device->isolated;
        $device->update($data);
        Jobs::audit('device.update', $device->name, $data);
        if ($isolating) {
            $purged = \App\Support\RouterIsolation::purge($device);
            Jobs::audit('device.isolate', $device->name, $purged);
            if ($device->plugin) {
                Jobs::dispatch('collect', $device);
            }

            return back()->with('success', "Équipement isolé : {$purged['clients']} client(s) et "
                .count($purged['vlans_deleted'])." VLAN propre(s) à ce routeur retirés.");
        }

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

    /**
     * Ajoute à l'inventaire un équipement vu en voisin (LLDP / CDP / MNDP) sur un port de $device.
     * Avec un plug-in : fiche « à adopter » (identifiants testés à l'adoption). Sans plug-in : simple
     * fiche d'inventaire, suivie par la carte et le test de joignabilité.
     */
    public function addNeighbor(Request $request, Device $device)
    {
        $data = $request->validate([
            'interface' => ['required', 'string', 'max:64'],
            'mac' => ['nullable', 'string', 'max:17'],
            'name' => ['required', 'string', 'max:255'],
            'host' => ['required', 'string', 'max:255'],
            'role' => ['required', Rule::in(['router', 'switch', 'ap', 'other'])],
            'plugin' => ['nullable', Rule::in(self::PLUGINS)],
        ]);
        $mac = ! empty($data['mac']) ? strtoupper($data['mac']) : null;
        $existing = Device::when($mac, fn ($q) => $q->where('mac', $mac)->orWhere('host', $data['host']), fn ($q) => $q->where('host', $data['host']))->first();
        if ($existing) {
            return response()->json(['message' => "Déjà dans l'inventaire : « {$existing->name} ».", 'device' => $existing->only('id', 'name')], 422);
        }
        $neighbor = $device->neighbors()->where('interface_name', $data['interface'])
            ->when($mac, fn ($q) => $q->where('remote_mac', $mac))->first();

        $new = Device::create([
            'name' => $data['name'], 'host' => $data['host'], 'mac' => $mac, 'role' => $data['role'],
            'plugin' => $data['plugin'] ?? null, 'model' => $neighbor?->remote_board, 'os_version' => $neighbor?->remote_version,
            'adoption_state' => ! empty($data['plugin']) ? 'pending' : 'managed', 'status' => 'unknown',
        ]);
        $neighbor?->update(['remote_device_id' => $new->id]);
        Jobs::audit('device.create', $new->name, $data + ['from_neighbor_of' => $device->name]);

        return response()->json([
            'device' => $new->only('id', 'name', 'adoption_state'),
            'message' => $new->adoption_state === 'pending'
                ? "« {$new->name} » ajouté, à adopter pour le gérer."
                : "« {$new->name} » ajouté à l'inventaire.",
        ]);
    }

    public function ignore(Device $device)
    {
        $device->update(['adoption_state' => 'ignored']);
        Jobs::audit('device.ignore', $device->name);

        return back()->with('success', "« {$device->name} » ignoré.");
    }

    /** Acquitte la panne d'un équipement hors ligne : il sort de la synthèse jusqu'à son retour en ligne. */
    public function offlineAck(Request $request, Device $device)
    {
        abort_if($device->status === 'online', 422, "« {$device->name} » est en ligne : rien à acquitter.");
        $device->update([
            'offline_ack_at' => now(),
            'offline_ack_seen_at' => $device->getRawOriginal('last_seen_at'),
            'offline_ack_by' => $request->user()->name,
        ]);
        Jobs::audit('device.offline_ack', $device->name);

        return response()->json(['offline_ack' => Presenter::device($device->fresh())['offline_ack']]);
    }

    public function offlineUnack(Device $device)
    {
        $device->update(['offline_ack_at' => null, 'offline_ack_seen_at' => null, 'offline_ack_by' => null]);
        Jobs::audit('device.offline_unack', $device->name);

        return response()->json(['offline_ack' => null]);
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

    /**
     * Rétablit les réglages globaux de l'authentification MAC (activation globale, domaine, schéma RADIUS),
     * signalés manquants par le plug-in (facts.mac_auth_issue). Aucun port n'est modifié.
     */
    public function macAuth(Request $request, Device $device)
    {
        abort_unless($device->facts['mac_auth_supported'] ?? false, 422, 'Authentification MAC non prise en charge pour cet équipement.');
        $job = Jobs::dispatch('apply', $device, [
            'ops' => [['op' => 'mac_auth.ensure']],
            'dry_run' => $request->boolean('dry_run', true),
        ]);

        return response()->json(['job' => $job]);
    }

    public function position(Request $request, Device $device)
    {
        // parent_id : position relative à l'équipement amont (décalage), sinon absolue (équipement racine)
        $data = $request->validate([
            'x' => ['required', 'numeric'], 'y' => ['required', 'numeric'],
            'parent_id' => ['nullable', 'integer', 'exists:devices,id', 'not_in:'.$device->id],
        ]);
        $device->update(['map_x' => $data['x'], 'map_y' => $data['y'], 'map_parent_id' => $data['parent_id'] ?? null]);

        return response()->noContent();
    }

    /** Position figée à la main oubliée : l'équipement reprend sa place automatique sous son équipement amont. */
    public function resetPosition(Device $device)
    {
        $device->update(['map_x' => null, 'map_y' => null, 'map_parent_id' => null]);

        return response()->noContent();
    }

    /**
     * Appareils branchés sur chaque port : adresses MAC apprises (clients en ligne) et voisins LLDP / CDP,
     * avec leur enregistrement éventuel dans Authentification réseau. Au plus 30 par port (ports montants).
     *
     * @return array<string, array{items: list<array<string, mixed>>, total: int}>
     */
    private static function connected(Device $device, $clients, $neighborIps): array
    {
        $rows = [];
        foreach ($clients->where('connection', 'wired') as $c) {
            if ($c->interface_name) {
                $rows[$c->interface_name][$c->mac] = [
                    'client_id' => $c->id, 'mac' => $c->mac, 'name' => $c->alias ?: $c->hostname, 'ip' => $c->ip,
                    'vlan' => $c->vlan, 'source' => 'mac', 'via_uplink' => (bool) $c->via_uplink,
                ];
            }
        }
        foreach ($device->neighbors as $n) {
            if ($n->remote_mac && ! isset($rows[$n->interface_name][$n->remote_mac])) {
                $rows[$n->interface_name][$n->remote_mac] = [
                    'client_id' => null, 'mac' => $n->remote_mac, 'name' => $n->remoteDevice?->name ?: $n->remote_identity, 'ip' => $n->remote_address ?: ($neighborIps[$n->remote_mac] ?? null),
                    'vlan' => null, 'source' => 'lldp', 'via_uplink' => false,
                ];
            }
        }
        $norms = collect($rows)->flatten(1)->map(fn ($r) => Endpoint::normalizeMac($r['mac']))->filter()->unique()->values()->all();
        $known = $norms ? Endpoint::whereIn('mac_norm', $norms)->get()->keyBy('mac_norm') : collect();

        $out = [];
        foreach ($rows as $port => $list) {
            $items = array_map(function ($r) use ($known) {
                $e = $known[Endpoint::normalizeMac($r['mac'])] ?? null;

                return $r + ['endpoint' => $e ? ['id' => $e->id, 'name' => $e->name, 'status' => $e->status(), 'vlan' => $e->effectiveVlan()] : null];
            }, array_values($list));
            $out[$port] = ['items' => array_slice($items, 0, 30), 'total' => count($items)];
        }

        return $out;
    }

    /**
     * Noms des devices déclarés dans « Authentification réseau » vus sur chaque port d'accès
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
     * VLAN appris dans la table MAC du switch, à défaut le VLAN attribué au device autorisé (Authentification réseau).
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
