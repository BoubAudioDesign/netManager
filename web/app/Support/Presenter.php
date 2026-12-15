<?php

namespace App\Support;

use App\Models\Device;
use App\Models\Endpoint;
use App\Models\NetInterface;
use App\Models\Vlan;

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
            'isolated' => (bool) $d->isolated,
            'nat_hint' => \App\Support\RouterIsolation::natHint($d),
            'uptime_seconds' => $d->uptime_seconds,
            'cpu_load' => $d->cpu_load,
            // adresses et routes (facts.ip, parfois longues) : servies seulement par la page Routeur
            'facts' => array_diff_key($d->facts ?? [], ['ip' => true]),
            'last_seen_at' => $d->last_seen_at?->toIso8601String(),
            'offline_ack' => $d->offlineAcknowledged() ? ['at' => $d->offline_ack_at->toIso8601String(), 'by' => $d->offline_ack_by] : null,
            'last_sync_at' => $d->last_sync_at?->toIso8601String(),
            'last_error' => $d->last_error,
            'snmp_state' => $d->snmp_state,
            'snmp_error' => $d->snmp_error,
            'snmp_polled_at' => $d->snmp_polled_at?->toIso8601String(),
            'is_controller' => $d->isCapsmanController(),
        ];
    }

    /**
     * Clients découverts, complétés du device déclaré dans « Authentification réseau » (même adresse MAC) et de son groupe :
     * `known` = { id, name, group_id, group, color } ou null si la MAC n'est pas connue.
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

        $subnets = self::vlanSubnets();
        // nom d'usine des ports (MikroTik) : numéro affiché du port d'un client
        $deviceIds = $clients->pluck('device_id')->filter()->unique()->values()->all();
        $defaults = $deviceIds ? NetInterface::whereIn('device_id', $deviceIds)->whereNotNull('default_name')->get(['device_id', 'name', 'default_name'])
            ->mapWithKeys(fn ($i) => ["{$i->device_id}|{$i->name}" => $i->default_name])->all() : [];

        return $clients->map(function ($c) use ($known, $subnets, $defaults) {
            $e = $known[Endpoint::normalizeMac($c->mac)] ?? null;
            // adresse IP hors du sous-réseau du VLAN où le client est vu : sans doute une ancienne adresse
            $net = $c->vlan !== null ? ($subnets[(int) $c->vlan] ?? null) : null;
            $mismatch = $net && $c->ip && ! self::inSubnet($c->ip, $net) ? ['vlan' => (int) $c->vlan, 'subnet' => $net] : null;

            return $c->toArray() + ['known' => $e ? [
                'id' => $e->id, 'name' => $e->name, 'group_id' => $e->group_id, 'group' => $e->group?->name, 'color' => $e->group?->color,
            ] : null, 'ip_mismatch' => $mismatch,
                'port_number' => $c->connection === 'wifi' || ! $c->interface_name ? null
                    : PortName::number($c->interface_name, $defaults["{$c->device_id}|".PortName::physical($c->interface_name)] ?? null)];
        })->values()->all();
    }

    /** Sous-réseau (« 192.168.2.0/24 ») de chaque VLAN routé, d'après l'adresse de son interface L3. VLAN 1 exclu
     *  (par défaut, non taggé : pas le même réseau d'un site à l'autre). */
    public static function vlanSubnets(): array
    {
        static $cache = null;
        if ($cache !== null) {
            return $cache;
        }
        $cache = [];
        foreach (Vlan::whereNotNull('l3')->where('vid', '<>', 1)->get(['vid', 'l3']) as $v) {
            $addr = $v->l3['address'] ?? null;
            if ($addr && preg_match('#^(\d+\.\d+\.\d+\.\d+)/(\d+)$#', $addr, $m) && (int) $m[2] <= 32) {
                $mask = (int) $m[2] === 0 ? 0 : (-1 << (32 - (int) $m[2])) & 0xFFFFFFFF;
                $cache[(int) $v->vid] = long2ip(ip2long($m[1]) & $mask).'/'.$m[2];
            }
        }

        return $cache;
    }

    public static function inSubnet(string $ip, string $cidr): bool
    {
        [$net, $bits] = explode('/', $cidr);
        $ipl = ip2long($ip);
        if ($ipl === false) {
            return true; // IPv6 ou adresse non lisible : pas de contrôle
        }
        $mask = (int) $bits === 0 ? 0 : (-1 << (32 - (int) $bits)) & 0xFFFFFFFF;

        return ($ipl & $mask) === (ip2long($net) & $mask);
    }

    public static function iface(NetInterface $i): array
    {
        return [
            'id' => $i->id,
            'name' => $i->name,
            'default_name' => $i->default_name,
            'number' => PortName::number($i->name, $i->default_name),
            'label' => PortName::label($i->name, $i->default_name, $i->comment),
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
            // contrôle de liaison (linkcheck.py) : no_rx = rien reçu de l'appareil, no_tx = rien émis vers lui
            'link_issue' => in_array($i->link_issue, ['no_rx', 'no_tx'], true) ? $i->link_issue : null, // « ?no_rx » : à confirmer
            'link_issue_since' => in_array($i->link_issue, ['no_rx', 'no_tx'], true) ? $i->link_issue_since?->toIso8601String() : null,
        ];
    }
}
