<?php

namespace App\Support;

use App\Models\Client;
use App\Models\Endpoint;

/** Nom des appareils des baux DHCP : appareil déclaré (authentification réseau), sinon alias ou nom d'hôte du client. */
class LeaseNames
{
    /**
     * @param  list<array<string, mixed>>  $leases  baux de `facts.ip.leases.items`
     * @return array<string, string> MAC → nom
     */
    public static function of(array $leases): array
    {
        $macs = array_values(array_unique(array_filter(array_column($leases, 'mac'))));
        if (! $macs) {
            return [];
        }
        $out = [];
        foreach (Client::whereIn('mac', $macs)->get(['mac', 'alias', 'hostname']) as $c) {
            if ($name = $c->alias ?: $c->hostname) {
                $out[$c->mac] = $name;
            }
        }
        $byNorm = [];
        foreach ($macs as $mac) {
            $byNorm[Endpoint::normalizeMac($mac)] = $mac;
        }
        foreach (Endpoint::whereIn('mac_norm', array_keys($byNorm))->get(['mac_norm', 'name']) as $e) {
            if ($e->name && isset($byNorm[$e->mac_norm])) {
                $out[$byNorm[$e->mac_norm]] = $e->name;
            }
        }

        return $out;
    }
}
