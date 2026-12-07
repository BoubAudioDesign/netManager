<?php

namespace App\Support;

use App\Models\Device;

/**
 * Les CRS1xx (RouterOS 6) n'ont pas de client RADIUS sur les ports : l'« authentification MAC »
 * y est émulée par la table MAC-based VLAN de la puce switch, resynchronisée à chaque
 * modification des devices.
 */
class MacVlanSync
{
    public static function dispatch(): void
    {
        Device::where('adoption_state', 'managed')
            ->where('plugin', 'mikrotik')
            ->whereHas('interfaces', fn ($q) => $q->where('mac_auth', true))
            ->get()
            ->filter(fn (Device $d) => ($d->facts['driver'] ?? null) === 'crs1xx')
            ->each(fn (Device $d) => Jobs::dispatch('macvlan_sync', $d, [], false));
    }
}
