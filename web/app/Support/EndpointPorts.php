<?php

namespace App\Support;

use App\Models\Client;
use App\Models\Endpoint;
use App\Models\NetInterface;

/**
 * Où sont branchés des devices autorisés (Authentification réseau) : port d'un switch géré, d'après la table MAC.
 * Sert à proposer un redémarrage du port (désactivation / réactivation) après un changement de VLAN, pour que
 * le device se ré-authentifie et rejoigne son nouveau VLAN.
 */
class EndpointPorts
{
    /**
     * @param  iterable<Endpoint>  $endpoints
     * @return list<array<string, mixed>> un élément par port concerné
     */
    public static function locate(iterable $endpoints): array
    {
        $byMac = [];
        foreach ($endpoints as $e) {
            $byMac[Endpoint::formatMac($e->mac_norm)] = $e;
        }
        if (! $byMac) {
            return [];
        }

        // en ligne, en filaire, sur un port précis (pas « derrière » un port montant) d'un équipement géré
        $clients = Client::with('device:id,name,plugin,adoption_state')
            ->whereIn('mac', array_keys($byMac))->where('online', true)->where('connection', 'wired')
            ->where('via_uplink', false)->whereNotNull('device_id')->get()
            ->filter(fn ($c) => $c->device?->adoption_state === 'managed' && $c->device?->plugin);

        $ports = [];
        foreach ($clients as $c) {
            $if = NetInterface::where('device_id', $c->device_id)->where('name', $c->interface_name)->first();
            if (! $if || ($if->is_uplink && ! $if->mac_auth)) {
                continue; // port montant : le redémarrer couperait tout ce qui est derrière
            }
            $key = $if->id;
            $ports[$key] ??= [
                'device_id' => $c->device_id, 'device' => $c->device->name,
                'interface_id' => $if->id, 'interface' => $if->name,
                'endpoints' => [], 'others' => 0,
            ];
            $ports[$key]['endpoints'][] = $byMac[$c->mac]->name;
        }
        foreach ($ports as $key => $p) {
            // autres appareils en ligne sur le même port, coupés eux aussi quelques secondes
            $ports[$key]['others'] = Client::where('device_id', $p['device_id'])->where('interface_name', $p['interface'])
                ->where('online', true)->count() - count($p['endpoints']);
        }

        return array_values($ports);
    }
}
