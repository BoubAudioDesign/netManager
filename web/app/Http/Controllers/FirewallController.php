<?php

namespace App\Http\Controllers;

use App\Models\Client;
use App\Models\ConfigExport;
use App\Models\Device;
use App\Models\FirewallAddressGroup;
use App\Models\FirewallPortGroup;
use App\Models\FirewallRule;
use App\Models\FirewallZone;
use App\Models\NetJob;
use App\Models\NetInterface;
use App\Support\Jobs;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\ValidationException;
use Inertia\Inertia;

/**
 * Pare-feu simplifié : règles netManager par routeur (filtrage / autorisation par interface), groupes d'adresses
 * et de ports partagés, verrouillage de règles, lecture des règles en place, application avec sauvegarde préalable.
 * Générique : tout équipement dont le plug-in annonce facts.firewall (MikroTik pour l'instant).
 *
 * Zones (façon UniFi) : regroupement d'interfaces (VLAN, bridge, ports) d'un routeur ; la zone « Routeur » (kind
 * gateway) désigne le routeur lui-même (chaîne input). Chaque paire source → destination a une politique par défaut
 * (comportement actuel du routeur / tout autoriser / tout bloquer) stockée comme règle is_zone_default, appliquée
 * après les règles spécifiques.
 */
class FirewallController extends Controller
{
    private const ADDRESS_RE = '/^(\d{1,3}(\.\d{1,3}){3})(\/\d{1,2}|-\d{1,3}(\.\d{1,3}){3})?$/';
    private const PORTS_RE = '/^\d{1,5}(-\d{1,5})?(,\d{1,5}(-\d{1,5})?)*$/';

    private function routers()
    {
        // routeur principal (is_seed) en premier, puis ordre alphabétique
        return Device::where('adoption_state', 'managed')->whereNotNull('host')->orderByDesc('is_seed')->orderBy('name')->get()
            ->filter(fn (Device $d) => (bool) ($d->facts['firewall'] ?? false))->values();
    }

    private const ZONE_COLORS = ['#2563eb', '#16a34a', '#ea580c', '#9333ea', '#0891b2', '#db2777', '#ca8a04', '#4f46e5', '#059669', '#dc2626'];

    /** Zone virtuelle « Routeur » (le routeur lui-même), créée à la demande. */
    private function gatewayZone(Device $device): FirewallZone
    {
        return FirewallZone::firstOrCreate(
            ['device_id' => $device->id, 'kind' => 'gateway'],
            ['name' => 'Routeur', 'color' => '#475569', 'interfaces' => [], 'position' => 1000],
        );
    }

    public function index(Request $request)
    {
        $routers = $this->routers();
        $device = $routers->firstWhere('id', (int) $request->query('device')) ?? $routers->first();

        $props = [
            'routers' => $routers->map(fn ($d) => $d->only('id', 'name', 'host', 'model'))->values(),
            'addressGroups' => FirewallAddressGroup::orderBy('name')->get(),
            'portGroups' => FirewallPortGroup::orderBy('name')->get(),
            'device' => null,
        ];
        if ($device) {
            $snapshot = DB::table('firewall_snapshots')->where('device_id', $device->id)->first();
            $props['device'] = $device->only('id', 'name', 'host', 'model') + [
                'pending' => $device->firewall_changed_at && (! $device->firewall_synced_at
                    || $device->firewall_changed_at->gt($device->firewall_synced_at)),
                'synced_at' => $device->firewall_synced_at?->toIso8601String(),
            ];
            $this->gatewayZone($device);
            $props['rules'] = FirewallRule::with('lockedBy:id,name')->where('device_id', $device->id)
                ->where('is_zone_default', false)->orderBy('position')->orderBy('id')->get();
            $props['zones'] = FirewallZone::where('device_id', $device->id)
                ->orderByRaw("kind = 'gateway'")->orderBy('position')->orderBy('id')->get();
            $props['zonePolicies'] = FirewallRule::where('device_id', $device->id)->where('is_zone_default', true)
                ->get(['id', 'src_zone_id', 'dst_zone_id', 'action', 'services', 'enabled', 'locked']);
            $props['interfaces'] = NetInterface::where('device_id', $device->id)
                ->where(fn ($q) => $q->where('physical', true)->orWhereIn('type', ['vlan', 'bridge', 'bond']))
                ->orderBy('physical', 'desc')->orderBy('position')->get(['name', 'type', 'comment', 'physical']);
            $props['snapshot'] = $snapshot ? ['data' => json_decode($snapshot->data, true), 'read_at' => $snapshot->read_at] : null;
            $props['backups'] = ConfigExport::with('user:id,name')->where('device_id', $device->id)->where('kind', 'firewall')
                ->orderByDesc('id')->limit(10)->get(['id', 'size', 'created_at', 'user_id'])
                ->map(fn ($e) => ['id' => $e->id, 'size' => $e->size, 'created_at' => $e->created_at?->toIso8601String(), 'user' => $e->user?->name]);
        }

        return Inertia::render('Firewall/Index', $props);
    }

    // ------------------------------------------------------------------ règles
    private function ruleData(Request $request, Device $device): array
    {
        $data = $request->validate([
            'enabled' => ['boolean'],
            'scope' => ['nullable', 'in:interfaces,zones'],
            'src_zone_id' => ['nullable', 'integer'],
            'dst_zone_id' => ['nullable', 'integer'],
            'chain' => ['required', 'in:forward,input'],
            'action' => ['required', 'in:accept,drop,reject'],
            'in_interface' => ['nullable', 'string', 'max:64'],
            'out_interface' => ['nullable', 'string', 'max:64'],
            'src_type' => ['required', 'in:any,address,group'],
            'src_value' => ['nullable', 'string', 'max:255'],
            'dst_type' => ['required', 'in:any,address,group'],
            'dst_value' => ['nullable', 'string', 'max:255'],
            'protocol' => ['required', 'in:any,tcp,udp,tcp-udp,icmp'],
            'port_type' => ['required', 'in:any,ports,group'],
            'port_value' => ['nullable', 'string', 'max:255'],
            'comment' => ['nullable', 'string', 'max:120'],
        ]);
        $errors = [];
        foreach (['src', 'dst'] as $side) {
            $type = $data["{$side}_type"];
            $value = trim((string) ($data["{$side}_value"] ?? ''));
            if ($type === 'address' && ! preg_match(self::ADDRESS_RE, $value)) {
                $errors["{$side}_value"] = 'Adresse IP, réseau (CIDR) ou plage attendu.';
            } elseif ($type === 'group' && ! FirewallAddressGroup::whereKey($value)->exists()) {
                $errors["{$side}_value"] = "Groupe d'adresses à choisir.";
            }
            $data["{$side}_value"] = $type === 'any' ? null : $value;
        }
        if ($data['port_type'] === 'ports') {
            $ports = str_replace(' ', '', (string) $data['port_value']);
            if (! preg_match(self::PORTS_RE, $ports) || collect(preg_split('/[,-]/', $ports))->contains(fn ($p) => $p < 1 || $p > 65535)) {
                $errors['port_value'] = 'Ports 1 à 65535, séparés par des virgules (ex. 80,443,8000-8100).';
            }
            if (! in_array($data['protocol'], ['tcp', 'udp', 'tcp-udp'], true)) {
                $errors['protocol'] = 'Un port demande le protocole TCP et/ou UDP.';
            }
            $data['port_value'] = $ports;
        } elseif ($data['port_type'] === 'group') {
            if (! FirewallPortGroup::whereKey($data['port_value'])->exists()) {
                $errors['port_value'] = 'Groupe de ports à choisir.';
            }
        } else {
            $data['port_value'] = null;
        }
        // Portée « zones » : interfaces vides, chaîne déduite de la destination (zone Routeur → input)
        $scope = $data['scope'] ?? 'interfaces';
        unset($data['scope']);
        if ($scope === 'zones') {
            $zones = FirewallZone::where('device_id', $device->id)->get()->keyBy('id');
            foreach (['src', 'dst'] as $side) {
                $id = $data["{$side}_zone_id"] ?? null;
                if ($id && ! $zones->has($id)) {
                    $errors["{$side}_zone_id"] = 'Zone inconnue pour ce routeur.';
                }
            }
            $src = $zones->get($data['src_zone_id'] ?? 0);
            $dst = $zones->get($data['dst_zone_id'] ?? 0);
            if ($src?->kind === 'gateway') {
                $errors['src_zone_id'] = 'Le trafic émis par le routeur lui-même n\'est pas filtré : choisir une autre zone source.';
            }
            if (! $src && ! $dst) {
                $errors['src_zone_id'] = 'Choisir au moins une zone (source ou destination).';
            }
            $data['chain'] = $dst?->kind === 'gateway' ? 'input' : 'forward';
            $data['in_interface'] = $data['out_interface'] = null;
            $data['src_zone_id'] = $src?->id;
            $data['dst_zone_id'] = $dst?->id;
        } else {
            $data['src_zone_id'] = $data['dst_zone_id'] = null;
        }
        if ($errors) {
            throw ValidationException::withMessages($errors);
        }

        return $data;
    }

    private function touch(Device $device): void
    {
        $device->forceFill(['firewall_changed_at' => now()])->save();
    }

    private function guardLocked(FirewallRule $rule): void
    {
        abort_if($rule->locked, 423, 'Règle verrouillée : la déverrouiller d\'abord (administrateur).');
    }

    public function store(Request $request, Device $device)
    {
        abort_unless($device->facts['firewall'] ?? false, 422, 'Pare-feu non pris en charge pour cet équipement.');
        $data = $this->ruleData($request, $device);
        $data['position'] = (int) FirewallRule::where('device_id', $device->id)->where('is_zone_default', false)->max('position') + 1;
        $rule = $device->hasMany(FirewallRule::class)->create($data);
        $this->touch($device);
        Jobs::audit('firewall.rule.create', $device->name, ['rule' => $rule->id] + $data);

        return back()->with('success', 'Règle ajoutée (à appliquer sur le routeur).');
    }

    /**
     * Bloque un client (page Clients) : règle(s) netManager « adresse source = IP du client », placées avant les
     * autres règles non verrouillées pour ne pas être contournées par une autorisation plus large. À appliquer.
     */
    public function blockClient(Request $request, Device $device)
    {
        abort_unless($device->facts['firewall'] ?? false, 422, 'Pare-feu non pris en charge pour cet équipement.');
        $data = $request->validate([
            'client_id' => ['required', 'integer', 'exists:clients,id'],
            'action' => ['required', 'in:drop,reject'],
            'input' => ['boolean'],
        ]);
        $client = Client::findOrFail($data['client_id']);
        abort_unless($client->ip && preg_match(self::ADDRESS_RE, $client->ip), 422, 'Adresse IP du client inconnue : blocage impossible.');
        $name = $client->alias ?: ($client->hostname ?: $client->mac);
        $chains = ! empty($data['input']) ? ['forward', 'input'] : ['forward'];
        $existing = self::clientBlocks($device->id, $client)->whereIn('chain', $chains)->pluck('chain')->all();
        $chains = array_values(array_diff($chains, $existing));
        abort_if(! $chains, 409, "Une règle de blocage existe déjà pour {$client->ip} sur {$device->name}.");
        $otherPending = $this->hasPending($device);

        DB::transaction(function () use ($device, $chains, $client, $data, $name) {
            $rules = FirewallRule::where('device_id', $device->id)->where('is_zone_default', false);
            $first = (clone $rules)->where('locked', false)->min('position');
            $first = $first === null ? (int) (clone $rules)->max('position') + 1 : (int) $first;
            (clone $rules)->where('position', '>=', $first)->increment('position', count($chains));
            foreach ($chains as $i => $chain) {
                $rule = FirewallRule::create([
                    'device_id' => $device->id, 'enabled' => true, 'chain' => $chain, 'action' => $data['action'],
                    'src_type' => 'address', 'src_value' => $client->ip, 'dst_type' => 'any', 'dst_value' => null,
                    'protocol' => 'any', 'port_type' => 'any', 'port_value' => null, 'position' => $first + $i,
                    'comment' => mb_substr("Blocage client {$name} ({$client->mac})".($chain === 'input' ? ' → routeur' : ''), 0, 120),
                    'client_mac' => $client->mac,
                ]);
                Jobs::audit('firewall.rule.create', $device->name, ['rule' => $rule->id, 'client' => $client->mac, 'ip' => $client->ip, 'chain' => $chain]);
            }
        });
        $this->touch($device);

        return response()->json([
            'job' => $this->pushRules($device),
            'other_pending' => $otherPending,
            'message' => "Règle de blocage de {$client->ip} créée : application sur {$device->name} en cours…",
        ]);
    }

    /** Modifications du pare-feu de netManager pas encore appliquées sur le routeur. */
    private function hasPending(Device $device): bool
    {
        return $device->firewall_changed_at && (! $device->firewall_synced_at
            || $device->firewall_changed_at->gt($device->firewall_synced_at));
    }

    /**
     * Application immédiate des règles netManager sur le routeur (blocage / déblocage d'un client) : même tâche que
     * le bouton « Appliquer » de la page Pare-feu, sans prévisualisation (sauvegarde des règles et annulation
     * automatique en cas d'erreur côté moteur). Une application déjà en attente est réutilisée : elle lit les règles
     * au moment où elle s'exécute.
     */
    private function pushRules(Device $device): NetJob
    {
        $queued = NetJob::where('device_id', $device->id)->where('type', 'firewall_apply')->where('status', 'queued')
            ->get()->first(fn (NetJob $j) => empty($j->payload['dry_run']));

        return $queued ?? Jobs::dispatch('firewall_apply', $device, ['dry_run' => false, 'reason' => 'client_block']);
    }

    /** Règles de blocage d'un client : liées par sa MAC, ou blocage de son adresse IP. */
    public static function clientBlocks(int $deviceId, Client $client)
    {
        return FirewallRule::where('device_id', $deviceId)->where('is_zone_default', false)
            ->where(fn ($q) => $q->where('client_mac', $client->mac)
                ->when($client->ip, fn ($q) => $q->orWhere(fn ($w) => $w->whereNull('client_mac')->where('src_type', 'address')
                    ->where('src_value', $client->ip)->whereIn('action', ['drop', 'reject']))));
    }

    /** Retire le blocage d'un client (règles netManager, à appliquer ensuite sur le routeur). */
    public function unblockClient(Device $device, Client $client)
    {
        $rules = self::clientBlocks($device->id, $client)->get();
        abort_if($rules->isEmpty(), 404, "Aucune règle de blocage pour ce client sur {$device->name}.");
        abort_if($rules->contains('locked', true), 423, 'Une règle de blocage est verrouillée : la déverrouiller depuis la page Pare-feu.');
        $otherPending = $this->hasPending($device);
        DB::transaction(function () use ($rules, $device, $client) {
            foreach ($rules as $rule) {
                Jobs::audit('firewall.rule.delete', $device->name, ['rule' => $rule->id, 'client' => $client->mac, 'unblock' => true]);
                $rule->delete();
            }
        });
        $this->touch($device);

        return response()->json([
            'job' => $this->pushRules($device),
            'other_pending' => $otherPending,
            'message' => "Blocage retiré : application sur {$device->name} en cours…",
        ]);
    }

    public function update(Request $request, FirewallRule $rule)
    {
        $this->guardLocked($rule);
        abort_if($rule->is_zone_default, 422, 'Politique de zones : la modifier depuis la matrice des zones.');
        $data = $this->ruleData($request, $rule->device);
        $rule->update($data);
        $this->touch($rule->device);
        Jobs::audit('firewall.rule.update', $rule->device->name, ['rule' => $rule->id] + $data);

        return back()->with('success', 'Règle modifiée (à appliquer sur le routeur).');
    }

    public function destroy(FirewallRule $rule)
    {
        $this->guardLocked($rule);
        Jobs::audit('firewall.rule.delete', $rule->device->name, ['rule' => $rule->id]);
        $device = $rule->device;
        $rule->delete();
        $this->touch($device);

        return back()->with('success', 'Règle supprimée (à appliquer sur le routeur).');
    }

    public function toggle(FirewallRule $rule)
    {
        $this->guardLocked($rule);
        $rule->update(['enabled' => ! $rule->enabled]);
        $this->touch($rule->device);
        Jobs::audit('firewall.rule.toggle', $rule->device->name, ['rule' => $rule->id, 'enabled' => $rule->enabled]);

        return back();
    }

    /** Déplace une règle d'un rang (les règles verrouillées ne bougent pas et ne sont pas enjambées). */
    public function move(Request $request, FirewallRule $rule)
    {
        $dir = $request->validate(['direction' => ['required', 'in:up,down']])['direction'];
        $this->guardLocked($rule);
        $rules = FirewallRule::where('device_id', $rule->device_id)->where('is_zone_default', false)
            ->orderBy('position')->orderBy('id')->get()->values();
        $i = $rules->search(fn ($r) => $r->id === $rule->id);
        $j = $dir === 'up' ? $i - 1 : $i + 1;
        if ($j < 0 || $j >= $rules->count()) {
            return back();
        }
        abort_if($rules[$j]->locked, 423, 'Une règle verrouillée ne peut pas être déplacée ni enjambée.');
        DB::transaction(function () use ($rules, $i, $j) {
            [$rules[$i], $rules[$j]] = [$rules[$j], $rules[$i]];
            foreach ($rules as $pos => $r) {
                $r->update(['position' => $pos + 1]);
            }
        });
        $this->touch($rule->device);

        return back();
    }

    /** Nouvel ordre complet (glisser-déposer). Les règles verrouillées doivent garder leur rang. */
    public function reorder(Request $request, Device $device)
    {
        $ids = array_map('intval', $request->validate(['ids' => ['required', 'array'], 'ids.*' => ['integer']])['ids']);
        $rules = FirewallRule::where('device_id', $device->id)->where('is_zone_default', false)
            ->orderBy('position')->orderBy('id')->get()->values();
        abort_unless(collect($ids)->sort()->values()->all() === $rules->pluck('id')->sort()->values()->all(), 422,
            'Liste de règles incomplète : rechargez la page.');
        foreach ($rules as $i => $r) {
            abort_if($r->locked && $ids[$i] !== $r->id, 423, 'Une règle verrouillée ne peut pas être déplacée ni enjambée.');
        }
        if ($ids === $rules->pluck('id')->all()) {
            return back();
        }
        $byId = $rules->keyBy('id');
        DB::transaction(function () use ($ids, $byId) {
            foreach ($ids as $pos => $id) {
                $byId[$id]->update(['position' => $pos + 1]);
            }
        });
        $this->touch($device);
        Jobs::audit('firewall.rule.reorder', $device->name, ['ids' => $ids]);

        return back();
    }

    /** Verrouillage (administrateurs) : la règle ne peut plus être modifiée, désactivée, déplacée ni supprimée. */
    public function lock(Request $request, FirewallRule $rule)
    {
        $locked = $request->boolean('locked');
        $rule->update(['locked' => $locked, 'locked_by' => $locked ? $request->user()->id : null, 'locked_at' => $locked ? now() : null]);
        Jobs::audit($locked ? 'firewall.rule.lock' : 'firewall.rule.unlock', $rule->device->name, ['rule' => $rule->id]);

        return back()->with('success', $locked ? 'Règle verrouillée.' : 'Règle déverrouillée.');
    }

    // ------------------------------------------------------------------ zones
    private function zoneData(Request $request, Device $device, ?FirewallZone $zone = null): array
    {
        $data = $request->validate([
            'name' => ['required', 'string', 'max:64'],
            'color' => ['nullable', 'string', 'regex:/^#[0-9a-fA-F]{6}$/'],
            'interfaces' => ['array'],
            'interfaces.*' => ['string', 'max:64'],
        ]);
        $others = FirewallZone::where('device_id', $device->id)->when($zone, fn ($q) => $q->whereKeyNot($zone->id))->get();
        if ($others->contains(fn ($z) => mb_strtolower($z->name) === mb_strtolower(trim($data['name'])))) {
            throw ValidationException::withMessages(['name' => 'Une zone porte déjà ce nom sur ce routeur.']);
        }
        $interfaces = collect($data['interfaces'] ?? [])->map('trim')->filter()->unique()->values();
        if ($zone?->kind === 'gateway') {
            $interfaces = collect();
        }
        $taken = [];
        foreach ($others as $z) {
            foreach ($z->interfaces ?? [] as $i) {
                if ($interfaces->contains($i)) {
                    $taken[] = "{$i} (zone {$z->name})";
                }
            }
        }
        if ($taken) {
            throw ValidationException::withMessages(['interfaces' => 'Une interface ne peut appartenir qu\'à une zone : '.implode(', ', $taken)]);
        }

        return ['name' => trim($data['name']), 'color' => $data['color'] ?? null, 'interfaces' => $interfaces->all()];
    }

    public function saveZone(Request $request, Device $device)
    {
        abort_unless($device->facts['firewall'] ?? false, 422, 'Pare-feu non pris en charge pour cet équipement.');
        $data = $this->zoneData($request, $device);
        $count = FirewallZone::where('device_id', $device->id)->where('kind', 'custom')->count();
        $data['color'] ??= self::ZONE_COLORS[$count % count(self::ZONE_COLORS)];
        $zone = FirewallZone::create($data + ['device_id' => $device->id, 'kind' => 'custom', 'position' => $count + 1]);
        $this->touch($device);
        Jobs::audit('firewall.zone.create', $device->name, ['zone' => $zone->id] + $data);

        return back()->with('success', "Zone « {$zone->name} » créée (à appliquer sur le routeur).");
    }

    public function updateZone(Request $request, FirewallZone $zone)
    {
        $device = Device::findOrFail($zone->device_id);
        $data = $this->zoneData($request, $device, $zone);
        $data['color'] ??= $zone->color;
        $zone->update($data);
        $this->touch($device);
        Jobs::audit('firewall.zone.update', $device->name, ['zone' => $zone->id] + $data);

        return back()->with('success', "Zone « {$zone->name} » enregistrée (à appliquer sur le routeur).");
    }

    /** Une zone par VLAN pas encore rangé dans une zone (point de départ rapide). */
    public function zonesPerVlan(Device $device)
    {
        abort_unless($device->facts['firewall'] ?? false, 422, 'Pare-feu non pris en charge pour cet équipement.');
        $zones = FirewallZone::where('device_id', $device->id)->get();
        $used = $zones->flatMap(fn ($z) => $z->interfaces ?? [])->all();
        $names = $zones->map(fn ($z) => mb_strtolower($z->name))->all();
        $count = $zones->where('kind', 'custom')->count();
        $created = 0;
        foreach (NetInterface::where('device_id', $device->id)->where('type', 'vlan')->orderBy('name')->get() as $vlan) {
            if (in_array($vlan->name, $used, true)) {
                continue;
            }
            $name = trim($vlan->comment ?: $vlan->name);
            if (in_array(mb_strtolower($name), $names, true)) {
                $name = $vlan->name;
            }
            if (in_array(mb_strtolower($name), $names, true)) {
                continue;
            }
            FirewallZone::create(['device_id' => $device->id, 'kind' => 'custom', 'name' => mb_substr($name, 0, 64),
                'color' => self::ZONE_COLORS[$count % count(self::ZONE_COLORS)], 'interfaces' => [$vlan->name], 'position' => ++$count]);
            $names[] = mb_strtolower($name);
            $created++;
        }
        if ($created) {
            $this->touch($device);
            Jobs::audit('firewall.zone.per_vlan', $device->name, ['created' => $created]);
        }

        return back()->with('success', $created ? "{$created} zone(s) créée(s)." : 'Tous les VLAN sont déjà dans une zone.');
    }

    public function destroyZone(FirewallZone $zone)
    {
        abort_if($zone->kind === 'gateway', 422, 'La zone « Routeur » ne peut pas être supprimée.');
        $device = Device::findOrFail($zone->device_id);
        $rules = FirewallRule::where('is_zone_default', false)
            ->where(fn ($q) => $q->where('src_zone_id', $zone->id)->orWhere('dst_zone_id', $zone->id))->count();
        abort_if($rules > 0, 422, "Zone utilisée par {$rules} règle(s) : les modifier ou les supprimer d'abord.");
        $locked = FirewallRule::where('is_zone_default', true)->where('locked', true)
            ->where(fn ($q) => $q->where('src_zone_id', $zone->id)->orWhere('dst_zone_id', $zone->id))->exists();
        abort_if($locked, 423, 'Une politique verrouillée concerne cette zone.');
        DB::transaction(function () use ($zone) {
            FirewallRule::where('is_zone_default', true)
                ->where(fn ($q) => $q->where('src_zone_id', $zone->id)->orWhere('dst_zone_id', $zone->id))->delete();
            $zone->delete();
        });
        $this->touch($device);
        Jobs::audit('firewall.zone.delete', $device->name, ['zone' => $zone->id, 'name' => $zone->name]);

        return back()->with('success', "Zone « {$zone->name} » supprimée (à appliquer sur le routeur).");
    }

    /** Politique par défaut d'une paire de zones : router (rien), accept ou drop (après les règles spécifiques). */
    public function zonePolicy(Request $request, Device $device)
    {
        $data = $request->validate([
            'src_zone_id' => ['required', 'integer'],
            'dst_zone_id' => ['required', 'integer'],
            'policy' => ['required', 'in:router,accept,limited,drop'],
            'services' => ['array'],
            'services.*' => ['integer'],
        ]);
        $services = FirewallPortGroup::whereIn('id', $data['services'] ?? [])->orderBy('name')->get();
        if ($data['policy'] === 'limited' && $services->isEmpty()) {
            throw ValidationException::withMessages(['services' => 'Choisir au moins un service à laisser passer.']);
        }
        $zones = FirewallZone::where('device_id', $device->id)->whereIn('id', [$data['src_zone_id'], $data['dst_zone_id']])->get()->keyBy('id');
        $src = $zones->get($data['src_zone_id']);
        $dst = $zones->get($data['dst_zone_id']);
        abort_unless($src && $dst, 422, 'Zones inconnues pour ce routeur.');
        abort_if($src->kind === 'gateway', 422, 'Le trafic émis par le routeur n\'est pas filtré.');
        abort_if($src->id === $dst->id && count($src->interfaces ?? []) < 2 && $data['policy'] !== 'router', 422,
            'Zone à une seule interface : son trafic interne ne traverse pas le pare-feu.');
        $rule =FirewallRule::where('device_id', $device->id)->where('is_zone_default', true)
            ->where('src_zone_id', $src->id)->where('dst_zone_id', $dst->id)->first();
        if ($rule) {
            $this->guardLocked($rule);
        }
        if ($data['policy'] === 'router') {
            $rule?->delete();
        } else {
            $label = match ($data['policy']) {
                'accept' => 'tout autoriser',
                'drop' => 'tout bloquer',
                default => 'seulement '.$services->pluck('name')->implode(', '),
            };
            $values = [
                'enabled' => true, 'action' => $data['policy'], 'chain' => $dst->kind === 'gateway' ? 'input' : 'forward',
                'services' => $data['policy'] === 'limited' ? $services->pluck('id')->all() : null,
                'src_type' => 'any', 'dst_type' => 'any', 'protocol' => 'any', 'port_type' => 'any',
                'src_value' => null, 'dst_value' => null, 'port_value' => null, 'in_interface' => null, 'out_interface' => null,
                'comment' => mb_substr("Zones {$src->name} → {$dst->name} : {$label}", 0, 120),
            ];
            $rule ? $rule->update($values) : FirewallRule::create($values + [
                'device_id' => $device->id, 'is_zone_default' => true, 'position' => 0,
                'src_zone_id' => $src->id, 'dst_zone_id' => $dst->id,
            ]);
        }
        $this->touch($device);
        Jobs::audit('firewall.zone.policy', $device->name, ['src' => $src->name, 'dst' => $dst->name, 'policy' => $data['policy'],
            'services' => $services->pluck('name')->all()]);

        return back()->with('success', "Politique {$src->name} → {$dst->name} enregistrée (à appliquer sur le routeur).");
    }

    // ------------------------------------------------------------------ groupes
    public function saveAddressGroup(Request $request, ?FirewallAddressGroup $group = null)
    {
        $data = $request->validate([
            'name' => ['required', 'string', 'max:64', 'unique:firewall_address_groups,name'.($group?->id ? ','.$group->id : '')],
            'addresses' => ['required', 'string'],
            'description' => ['nullable', 'string', 'max:255'],
        ]);
        $addresses = collect(preg_split('/[\s,;]+/', $data['addresses']))->map('trim')->filter()->unique()->values();
        $bad = $addresses->reject(fn ($a) => preg_match(self::ADDRESS_RE, $a));
        if ($bad->isNotEmpty()) {
            throw ValidationException::withMessages(['addresses' => 'Adresse(s) invalide(s) : '.$bad->implode(', ')]);
        }
        $values = ['name' => $data['name'], 'addresses' => $addresses->all(), 'description' => $data['description'] ?? null];
        $group ? $group->update($values) : $group = FirewallAddressGroup::create($values);
        $this->touchUsing('group', $group->id, ['src', 'dst']);
        Jobs::audit('firewall.group.save', $group->name, $values);

        return back()->with('success', "Groupe d'adresses « {$group->name} » enregistré.");
    }

    public function savePortGroup(Request $request, ?FirewallPortGroup $group = null)
    {
        $data = $request->validate([
            'name' => ['required', 'string', 'max:64', 'unique:firewall_port_groups,name'.($group?->id ? ','.$group->id : '')],
            'protocol' => ['required', 'in:tcp,udp,tcp-udp,icmp'],
            'ports' => ['required_unless:protocol,icmp', 'nullable', 'string', 'max:255'],
            'description' => ['nullable', 'string', 'max:255'],
        ]);
        $data['ports'] = $data['protocol'] === 'icmp' ? '' : str_replace(' ', '', (string) $data['ports']);
        if ($data['protocol'] !== 'icmp' && ! preg_match(self::PORTS_RE, $data['ports'])) {
            throw ValidationException::withMessages(['ports' => 'Ports séparés par des virgules (ex. 80,443,8000-8100).']);
        }
        $group ? $group->update($data) : $group = FirewallPortGroup::create($data);
        $this->touchUsing('port', $group->id, ['port']);
        Jobs::audit('firewall.portgroup.save', $group->name, $data);

        return back()->with('success', "Groupe de ports « {$group->name} » enregistré.");
    }

    /** Routeurs dont des règles utilisent ce groupe : modifications à appliquer. */
    private function touchUsing(string $kind, int $id, array $sides): void
    {
        $q = FirewallRule::query()->where(function ($q) use ($sides, $id) {
            foreach ($sides as $s) {
                $q->orWhere(fn ($w) => $w->where("{$s}_type", 'group')->where("{$s}_value", (string) $id));
            }
        });
        $devices = $q->pluck('device_id');
        if ($kind === 'port') { // services des politiques de zones « limitées »
            $devices = $devices->merge(FirewallRule::where('action', 'limited')->get(['device_id', 'services'])
                ->filter(fn ($r) => in_array($id, $r->services ?? []))->pluck('device_id'));
        }
        Device::whereIn('id', $devices->unique())->update(['firewall_changed_at' => now()]);
    }

    public function destroyAddressGroup(FirewallAddressGroup $group)
    {
        $used = FirewallRule::where(fn ($q) => $q->where(fn ($w) => $w->where('src_type', 'group')->where('src_value', (string) $group->id))
            ->orWhere(fn ($w) => $w->where('dst_type', 'group')->where('dst_value', (string) $group->id)))->count();
        abort_if($used > 0, 422, "Groupe utilisé par {$used} règle(s).");
        Jobs::audit('firewall.group.delete', $group->name);
        $group->delete();

        return back()->with('success', 'Groupe supprimé.');
    }

    public function destroyPortGroup(FirewallPortGroup $group)
    {
        $used = FirewallRule::where('port_type', 'group')->where('port_value', (string) $group->id)->count()
            + FirewallRule::where('action', 'limited')->get(['services'])->filter(fn ($r) => in_array($group->id, $r->services ?? []))->count();
        abort_if($used > 0, 422, "Groupe utilisé par {$used} règle(s).");
        Jobs::audit('firewall.portgroup.delete', $group->name);
        $group->delete();

        return back()->with('success', 'Groupe supprimé.');
    }

    // ------------------------------------------------------------------ routeur
    public function read(Device $device)
    {
        return response()->json(['job' => Jobs::dispatch('firewall_read', $device, [])]);
    }

    /** Prévisualisation (puis confirmation → application avec sauvegarde préalable). */
    public function apply(Request $request, Device $device)
    {
        abort_unless($device->facts['firewall'] ?? false, 422, 'Pare-feu non pris en charge pour cet équipement.');

        return response()->json(['job' => Jobs::dispatch('firewall_apply', $device, ['dry_run' => true])]);
    }
}
