<?php

namespace App\Http\Controllers;

use App\Models\Client;
use App\Models\Device;
use App\Models\FirewallRule;
use App\Models\NetJob;
use App\Models\NetInterface;
use App\Support\Jobs;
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

        // clients situés derrière un port montant : nom de l'équipement (non adopté) raccordé à ce port
        $behind = NetInterface::whereIn('device_id', $clients->where('via_uplink', true)->pluck('device_id')->unique())
            ->whereNotNull('neighbor_name')->get(['device_id', 'name', 'neighbor_name'])
            ->mapWithKeys(fn ($i) => ["{$i->device_id}|{$i->name}" => $i->neighbor_name]);
        $clients->each(fn ($c) => $c->setAttribute('behind', $c->via_uplink ? $behind["{$c->device_id}|{$c->interface_name}"] ?? null : null));

        // port d'accès où le client est branché (filaire, emplacement précis, équipement géré) : il peut être coupé
        $wired = $clients->filter(fn ($c) => $c->connection === 'wired' && ! $c->via_uplink && $c->interface_name
            && $c->device?->adoption_state === 'managed' && $c->device?->plugin);
        $ports = NetInterface::whereIn('device_id', $wired->pluck('device_id')->unique())
            ->get(['id', 'device_id', 'name', 'admin_up', 'oper_up', 'is_uplink'])
            ->keyBy(fn ($i) => "{$i->device_id}|{$i->name}");
        $wiredIds = $wired->pluck('id')->flip();
        $rows = collect(Presenter::clients($clients))->map(function ($row) use ($ports, $wiredIds) {
            $p = isset($wiredIds[$row['id']]) ? ($ports["{$row['device_id']}|{$row['interface_name']}"] ?? null) : null;

            return $row + ['port' => $p?->only('id', 'name', 'admin_up', 'oper_up', 'is_uplink')];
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

        return Inertia::render('Clients/Index', ['clients' => $rows->values(), 'firewalls' => $firewalls]);
    }

    /** Retire un client de la liste (il réapparaîtra s'il est revu sur le réseau). */
    public function destroy(Client $client)
    {
        Jobs::audit('client.delete', $client->alias ?: ($client->hostname ?: $client->mac), ['mac' => $client->mac]);
        $client->delete();

        return back()->with('success', 'Client retiré de la liste (il réapparaîtra s\'il est revu sur le réseau).');
    }
}
