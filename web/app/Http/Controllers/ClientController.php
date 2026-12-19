<?php

namespace App\Http\Controllers;

use App\Models\Client;
use App\Models\Device;
use App\Models\Endpoint;
use App\Models\FirewallRule;
use App\Models\NetJob;
use App\Models\NetInterface;
use App\Models\Vlan;
use Illuminate\Support\Facades\DB;
use App\Support\Jobs;
use App\Support\Oui;
use App\Support\PortName;
use App\Support\Presenter;
use Inertia\Inertia;

class ClientController extends Controller
{
    public function index()
    {
        $clients = Client::with('device:id,name,role,plugin,adoption_state')
            ->orderByDesc('online')
            ->orderByDesc('last_seen_at')
            ->limit(2000)
            ->get();

        // clients situés derrière un port montant : nom de l'équipement (non adopté) raccordé à ce port. Le nom de
        // l'inventaire l'emporte sur le nom annoncé en LLDP (ex. SW-DMZ, qui s'annonce encore « SW-3 »)
        $uplinkDevices = $clients->where('via_uplink', true)->pluck('device_id')->unique();
        $behind = NetInterface::whereIn('device_id', $uplinkDevices)
            ->whereNotNull('neighbor_name')->get(['device_id', 'name', 'neighbor_name'])
            ->mapWithKeys(fn ($i) => ["{$i->device_id}|{$i->name}" => $i->neighbor_name]);
        DB::table('neighbors as n')->join('devices as r', 'r.id', '=', 'n.remote_device_id')
            ->whereIn('n.device_id', $uplinkDevices)->get(['n.device_id', 'n.interface_name', 'r.name'])
            // MikroTik : « bridge-MAIN/ether3-DMZ » pour le port « ether3-DMZ »
            ->each(function ($n) use (&$behind) {
                $behind["{$n->device_id}|".PortName::physical($n->interface_name)] = $n->name;
            });
        $clients->each(fn ($c) => $c->setAttribute('behind', $c->via_uplink ? $behind["{$c->device_id}|{$c->interface_name}"] ?? null : null));

        // port d'accès où le client est branché (filaire, emplacement précis, équipement géré) : il peut être coupé
        $wired = $clients->filter(fn ($c) => $c->connection === 'wired' && ! $c->via_uplink && $c->interface_name
            && $c->device?->adoption_state === 'managed' && $c->device?->plugin);
        $ports = NetInterface::whereIn('device_id', $wired->pluck('device_id')->unique())
            ->get(['id', 'device_id', 'name', 'admin_up', 'oper_up', 'is_uplink', 'rx_bps', 'tx_bps'])
            ->keyBy(fn ($i) => "{$i->device_id}|{$i->name}");
        $wiredIds = $wired->pluck('id')->flip();
        $used = $wired->map(fn ($c) => $ports["{$c->device_id}|{$c->interface_name}"] ?? null)->filter();
        $history = self::portHistory($used->filter(fn ($p) => ! $p->is_uplink)->pluck('id')->unique()->values()->all());
        // clients en ligne par port : la mesure du port est partagée entre eux (téléphone IP + PC…)
        $perPort = $wired->where('online', true)->countBy(fn ($c) => "{$c->device_id}|{$c->interface_name}");
        $rows = collect(Presenter::clients($clients))->map(function ($row) use ($ports, $wiredIds, $history, $perPort) {
            $p = isset($wiredIds[$row['id']]) ? ($ports["{$row['device_id']}|{$row['interface_name']}"] ?? null) : null;
            // débit mesuré sur le port d'accès du switch (vu du client : le port émet = le client reçoit)
            $traffic = $p && ! $p->is_uplink && $p->oper_up && ($row['online'] ?? false) ? [
                'down' => $p->tx_bps, 'up' => $p->rx_bps, 'history' => $history[$p->id] ?? [],
                'shared' => max(0, ($perPort["{$row['device_id']}|{$row['interface_name']}"] ?? 1) - 1),
            ] : null;

            return $row + ['port' => $p?->only('id', 'name', 'admin_up', 'oper_up', 'is_uplink'), 'traffic' => $traffic];
        });

        $firewalls = Device::where('adoption_state', 'managed')->whereNotNull('host')->orderByDesc('is_seed')->orderBy('name')
            ->get(['id', 'name', 'facts', 'firewall_changed_at', 'firewall_synced_at'])->filter(fn ($d) => (bool) ($d->facts['firewall'] ?? false))
            // pending : modifications du pare-feu en attente, appliquées en même temps qu'un blocage / déblocage
            ->map(fn ($d) => $d->only('id', 'name') + ['pending' => $d->firewall_changed_at
                && (! $d->firewall_synced_at || $d->firewall_changed_at->gt($d->firewall_synced_at))])->values();

        // blocages pare-feu : règles liées au client (MAC) ou blocage de son IP ; appliquées si le routeur a été synchronisé depuis
        $fwDevices = Device::whereIn('id', $firewalls->pluck('id'))->get(['id', 'name', 'firewall_synced_at'])->keyBy('id');
        // application du pare-feu en attente ou en cours (blocage / déblocage poussé automatiquement)
        $applying = NetJob::whereIn('device_id', $fwDevices->keys())->where('type', 'firewall_apply')
            ->whereIn('status', ['queued', 'running'])->get(['device_id', 'payload'])
            ->filter(fn ($j) => empty($j->payload['dry_run']))->pluck('device_id')->flip();
        $blockRules = FirewallRule::whereIn('device_id', $fwDevices->keys())->where('is_zone_default', false)
            ->where(fn ($q) => $q->whereNotNull('client_mac')
                ->orWhere(fn ($w) => $w->where('src_type', 'address')->whereIn('action', ['drop', 'reject'])))
            ->get(['id', 'device_id', 'client_mac', 'src_type', 'src_value', 'action', 'chain', 'enabled', 'updated_at']);
        $firewalls = $firewalls->map(fn ($f) => $f + ['applying' => isset($applying[$f['id']])]);
        $rows = $rows->map(function ($row) use ($blockRules, $fwDevices, $applying) {
            // règle créée depuis Clients : liée à la MAC ; règle manuelle : blocage de l'adresse IP du client
            $mine = $blockRules->filter(fn ($r) => $r->client_mac ? strcasecmp($r->client_mac, $row['mac'] ?? '') === 0
                : ($row['ip'] && $r->src_type === 'address' && $r->src_value === $row['ip'] && in_array($r->action, ['drop', 'reject'], true)));
            $row['blocks'] = $mine->groupBy('device_id')->map(function ($rules, $deviceId) use ($fwDevices, $applying) {
                $synced = $fwDevices[$deviceId]?->firewall_synced_at;

                return [
                    'device_id' => (int) $deviceId, 'device' => $fwDevices[$deviceId]?->name,
                    'rules' => $rules->pluck('id')->values(), 'chains' => $rules->pluck('chain')->unique()->values(),
                    'enabled' => $rules->contains('enabled', true),
                    'applying' => isset($applying[$deviceId]),
                    'applied' => $synced && $rules->every(fn ($r) => $r->updated_at && $synced->gte($r->updated_at)),
                ];
            })->values();

            return $row;
        });

        return Inertia::render('Clients/Index', [
            'clients' => $rows->values(), 'firewalls' => $firewalls,
            'groups' => \App\Models\Group::orderBy('name')->get(['id', 'name', 'color']),
        ]);
    }

    /**
     * Petit historique de débit des ports d'accès : dernière heure en tranches de 2 min (moyennes), points bruts de
     * `interface_stats` (horodatés en UTC par le moteur). Ports sans point : absents.
     *
     * @param  list<int>  $ids
     * @return array<int, list<array{0:int,1:int}>> interface_id → [[descendant, montant], …] vu du client
     */
    private static function portHistory(array $ids): array
    {
        if (! $ids) {
            return [];
        }
        $out = [];
        DB::table('interface_stats')->whereIn('interface_id', $ids)
            ->whereRaw('ts >= UTC_TIMESTAMP() - INTERVAL 60 MINUTE')
            ->groupBy('interface_id', 'slot')->orderBy('interface_id')->orderBy('slot')
            ->selectRaw('interface_id, FLOOR(UNIX_TIMESTAMP(ts) / 120) AS slot, ROUND(AVG(tx_bps)) AS d, ROUND(AVG(rx_bps)) AS u')
            ->get()->each(function ($r) use (&$out) {
                $out[$r->interface_id][] = [(int) $r->d, (int) $r->u];
            });

        return $out;
    }

    /** Client désigné par son identifiant ou son adresse MAC (fiche détail ouverte depuis une règle ou un device connu). */
    private static function find(string $key): ?Client
    {
        if (ctype_digit($key)) {
            return Client::find((int) $key);
        }
        $norm = Endpoint::normalizeMac($key);

        return $norm ? Client::where('mac', Endpoint::formatMac($norm))->first() : null;
    }

    /** Fiche détail d'un client : identité, emplacement, accès, blocages, dernière analyse. */
    public function details(string $key)
    {
        $client = self::find($key);
        $mac = $client?->mac ?? (($n = Endpoint::normalizeMac($key)) ? Endpoint::formatMac($n) : null);
        abort_if(! $mac, 404);

        $norm = Endpoint::normalizeMac($mac);
        $endpoint = Endpoint::with(['group:id,name,color', 'networkUser:id,name,default_vlan_vid'])->where('mac_norm', $norm)->first();
        $row = $client ? Presenter::clients([$client->load('device:id,name,role,host,adoption_state')])[0] : null;

        $port = null;
        $behind = null;
        if ($client?->device_id && $client->interface_name && $client->connection === 'wired') {
            $i = NetInterface::where('device_id', $client->device_id)->where('name', $client->interface_name)->first();
            if ($i) {
                $port = ['id' => $i->id, 'name' => $i->name, 'number' => PortName::number($i->name, $i->default_name), 'comment' => $i->comment, 'admin_up' => $i->admin_up, 'oper_up' => $i->oper_up,
                    'speed_mbps' => $i->speed_mbps, 'mode' => $i->mode, 'pvid' => $i->pvid, 'poe_power_w' => $i->poe_power_w,
                    'is_uplink' => $i->is_uplink, 'mac_auth' => (bool) $i->mac_auth];
                $behind = $client->via_uplink ? $i->neighbor_name : null;
            }
        }
        $vid = $client?->vlan ?? $endpoint?->effectiveVlan();

        $blocks = FirewallRule::with('device:id,name')->where('client_mac', $mac)->get(['id', 'device_id', 'chain', 'action', 'enabled'])
            ->groupBy('device_id')->map(fn ($rules) => ['device_id' => $rules[0]->device_id, 'device' => $rules[0]->device?->name,
                'rules' => $rules->pluck('id')->values(), 'enabled' => $rules->contains('enabled', true)])->values();

        $auth = DB::table('radius_auth_log')->where('mac_norm', $norm)->orderByDesc('id')->limit(5)
            ->get(['result', 'nas_ip', 'nas_port', 'vlan', 'created_at']);

        $scanJob = $client ? NetJob::where('type', 'client_scan')->whereIn('status', ['queued', 'running'])
            ->where('payload->client_id', $client->id)->latest('id')->first(['id', 'status']) : null;

        return response()->json([
            'client' => $row,
            'mac' => $mac,
            'vendor' => Oui::vendor($mac),
            'random_mac' => Oui::isRandom($mac),
            'vlan' => $vid ? ['vid' => $vid, 'name' => Vlan::where('vid', $vid)->value('name')] : null,
            'port' => $port,
            'behind' => $behind,
            'endpoint' => $endpoint ? [
                'id' => $endpoint->id, 'name' => $endpoint->name, 'mac' => $endpoint->mac, 'description' => $endpoint->description,
                'network_user_id' => $endpoint->network_user_id, 'group_id' => $endpoint->group_id, 'vlan_vid' => $endpoint->vlan_vid,
                'enabled' => $endpoint->enabled, 'effective_vlan' => $endpoint->effectiveVlan(),
                'group' => $endpoint->group?->only('id', 'name', 'color'), 'user' => $endpoint->networkUser?->name,
                'status' => $endpoint->status(), 'expires_at' => $endpoint->expires_at, 'last_auth_at' => $endpoint->last_auth_at,
                'last_result' => $endpoint->last_result,
            ] : null,
            'auth_log' => $auth,
            'blocks' => $blocks,
            'scan' => $client?->scan,
            'scanned_at' => $client?->scanned_at,
            'scan_job' => $scanJob,
        ]);
    }

    /** Lance l'analyse du client (ports ouverts, services, système probable) : lecture seule, aucune écriture. */
    public function scan(Client $client)
    {
        abort_if(! $client->ip, 422, 'Adresse IP du client inconnue : analyse impossible.');
        $job = NetJob::where('type', 'client_scan')->whereIn('status', ['queued', 'running'])
            ->where('payload->client_id', $client->id)->first()
            ?? Jobs::dispatch('client_scan', null, ['client_id' => $client->id, 'ip' => $client->ip, 'vendor' => Oui::vendor($client->mac)], false);

        return response()->json(['job' => $job]);
    }

    /** Retire un client de la liste (il réapparaîtra s'il est revu sur le réseau). */
    public function destroy(Client $client)
    {
        Jobs::audit('client.delete', $client->alias ?: ($client->hostname ?: $client->mac), ['mac' => $client->mac]);
        $client->delete();

        return back()->with('success', 'Client retiré de la liste (il réapparaîtra s\'il est revu sur le réseau).');
    }
}
