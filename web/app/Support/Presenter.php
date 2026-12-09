<?php

namespace App\Support;

use App\Models\Device;
use App\Models\Endpoint;
use App\Models\NetInterface;

/** Mise en forme des modèles pour les pages Inertia. */
class Presenter
{
    public static function device(Device $d): array
    {
        return [
            'id' => $d->id,
            'name' => $d->name,
            'host' => $d->host,
            'mac' => $d->mac,
            'plugin' => $d->plugin,
            'driver' => $d->driver,
            'role' => $d->role,
            'vendor' => $d->vendor,
            'model' => $d->model,
            'serial' => $d->serial,
            'os_version' => $d->os_version,
            'status' => $d->status,
            'adoption_state' => $d->adoption_state,
            'credential_id' => $d->credential_id,
            'managed_by_device_id' => $d->managed_by_device_id,
            'is_seed' => $d->is_seed,
            'uptime_seconds' => $d->uptime_seconds,
            'cpu_load' => $d->cpu_load,
            'facts' => $d->facts ?? [],
            'last_seen_at' => $d->last_seen_at?->toIso8601String(),
            'last_sync_at' => $d->last_sync_at?->toIso8601String(),
            'last_error' => $d->last_error,
            'snmp_state' => $d->snmp_state,
            'snmp_error' => $d->snmp_error,
            'snmp_polled_at' => $d->snmp_polled_at?->toIso8601String(),
            'is_controller' => $d->isCapsmanController(),
        ];
    }

    /**
     * Clients découverts, complétés du device déclaré dans « Accès réseau » (même adresse MAC) et de son groupe :
     * `known` = { name, group, color } ou null si la MAC n'est pas connue.
     *
     * @param  iterable<\App\Models\Client>  $clients
     */
    public static function clients(iterable $clients): array
    {
        $clients = collect($clients);
        $norms = $clients->map(fn ($c) => Endpoint::normalizeMac($c->mac))->filter()->unique()->values()->all();
        $known = $norms
            ? Endpoint::with('group:id,name,color')->whereIn('mac_norm', $norms)->get(['id', 'name', 'mac_norm', 'group_id'])->keyBy('mac_norm')
            : collect();

        return $clients->map(function ($c) use ($known) {
            $e = $known[Endpoint::normalizeMac($c->mac)] ?? null;

            return $c->toArray() + ['known' => $e ? [
                'id' => $e->id, 'name' => $e->name, 'group' => $e->group?->name, 'color' => $e->group?->color,
            ] : null];
        })->values()->all();
    }

    public static function iface(NetInterface $i): array
    {
        return [
            'id' => $i->id,
            'name' => $i->name,
            'type' => $i->type,
            'mac' => $i->mac,
            'position' => $i->position,
            'physical' => $i->physical,
            'admin_up' => $i->admin_up,
            'oper_up' => $i->oper_up,
            'speed_mbps' => $i->speed_mbps,
            'comment' => $i->comment,
            'mode' => $i->mode,
            'pvid' => $i->pvid,
            'tagged_vlans' => $i->tagged_vlans ?? [],
            'is_uplink' => $i->is_uplink,
            'mac_auth' => (bool) $i->mac_auth,
            'mac_auth_multi_vlan' => (bool) $i->mac_auth_multi_vlan,
            'poe_supported' => $i->poe_supported,
            'poe_mode' => $i->poe_mode,
            'poe_status' => $i->poe_status,
            'poe_power_w' => $i->poe_power_w,
            'poe_priority' => $i->poe_priority,
            'poe_max_w' => $i->poe_max_w,
            'rx_bps' => $i->rx_bps,
            'tx_bps' => $i->tx_bps,
            'neighbor_name' => $i->neighbor_name,
        ];
    }
}
