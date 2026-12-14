<?php

namespace App\Support;

use App\Models\Client;
use App\Models\Device;
use App\Models\Endpoint;
use App\Models\NetInterface;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;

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
        $located = [];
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
            $located[$c->mac] = true;
        }

        // device pas encore situé par la table MAC (branché depuis la dernière collecte) : port de sa dernière
        // authentification RADIUS acceptée, s'il est encore connecté et en authentification MAC
        foreach ($byMac as $mac => $e) {
            if (isset($located[$mac]) || ! ($if = self::radiusPort($e))) {
                continue;
            }
            $ports[$if->id] ??= [
                'device_id' => $if->device_id, 'device' => $if->device->name,
                'interface_id' => $if->id, 'interface' => $if->name,
                'endpoints' => [], 'others' => 0,
            ];
            $ports[$if->id]['endpoints'][] = $e->name;
        }

        foreach ($ports as $key => $p) {
            // autres appareils en ligne sur le même port, coupés eux aussi quelques secondes
            $ports[$key]['others'] = Client::where('device_id', $p['device_id'])->where('interface_name', $p['interface'])
                ->where('online', true)->count() - count($p['endpoints']);
        }

        return array_values($ports);
    }

    /**
     * Port de la dernière authentification RADIUS acceptée (moins de 24 h) : switch géré dont l'adresse ou le nom
     * est celui du NAS, port d'après le NAS-Port-Id. Comware : « slot=1;subslot=0;port=45 » → …1/0/45 ; ailleurs,
     * un numéro seul → port de ce numéro. Gardé seulement s'il est connecté et en authentification MAC.
     */
    public static function radiusPort(Endpoint $e): ?NetInterface
    {
        $log = DB::table('radius_auth_log')->where('mac_norm', $e->mac_norm)->orderByDesc('id')->first();
        if (! $log || $log->result !== 'accept' || ! $log->nas_port
            || Carbon::parse($log->created_at, 'UTC')->lt(now('UTC')->subDay())) {
            return null;
        }
        $device = Device::where('adoption_state', 'managed')->whereNotNull('plugin')
            ->where(fn ($q) => $q->where('host', $log->nas_ip)
                ->when($log->nas_identifier, fn ($q) => $q->orWhere('name', $log->nas_identifier)))
            ->first();
        if (! $device) {
            return null;
        }

        // FreeRADIUS échappe « = » et « ; » dans la requête SQL (=3D, =3B)
        $id = str_ireplace(['=3D', '=3B', '=2C'], ['=', ';', ','], $log->nas_port);
        $ifs = NetInterface::where('device_id', $device->id)->where('physical', true)->get();
        if (preg_match('/port=(\d+)/i', $id, $m)) {
            $slot = preg_match('/(?:^|;)slot=(\d+)/i', $id, $s) ? $s[1] : null;
            $sub = preg_match('/subslot=(\d+)/i', $id, $u) ? $u[1] : null;
            $suffix = $slot !== null && $sub !== null ? "{$slot}/{$sub}/{$m[1]}" : null;
            $if = $suffix ? $ifs->first(fn ($i) => preg_match('#(^|\D)'.preg_quote($suffix, '#').'$#', $i->name)) : null;
            if (! $if) {
                $hits = $ifs->filter(fn ($i) => PortName::number($i->name, $i->default_name) === $m[1]);
                $if = $hits->count() === 1 ? $hits->first() : null;
            }
        } elseif (preg_match('/^\d+$/', trim($id))) {
            $hits = $ifs->filter(fn ($i) => PortName::number($i->name, $i->default_name) === trim($id));
            $if = $hits->count() === 1 ? $hits->first() : null;
        } else {
            $if = $ifs->firstWhere('name', trim($id));
        }

        return $if && $if->oper_up && $if->mac_auth ? $if->setRelation('device', $device) : null;
    }
}
