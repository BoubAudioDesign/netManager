<?php

namespace App\Support;

use App\Models\Client;
use App\Models\Device;
use App\Models\NetInterface;
use App\Models\Vlan;
use Illuminate\Support\Facades\DB;

/**
 * Routeur isolé (`devices.isolated`) : ce qui se trouve derrière lui (réseau local derrière son NAT) n'est pas mêlé au
 * reste du réseau. À l'activation, on retire ce qui en avait déjà été enregistré ; le moteur n'en enregistre plus.
 */
class RouterIsolation
{
    /** @return array{clients:int, vlans_l3:int, vlans_deleted:array<int,int>} */
    public static function purge(Device $device): array
    {
        return DB::transaction(function () use ($device) {
            // clients situés par ce routeur, ou connus seulement par ses baux DHCP
            $clients = Client::where('device_id', $device->id)->delete()
                + Client::whereNull('device_id')->where('dhcp->router', $device->name)->delete();

            // couche 3 des VLAN lue sur ce routeur
            $l3 = Vlan::where('l3_device_id', $device->id)->update(['l3' => null, 'l3_device_id' => null]);

            // VLAN vus seulement sur ce routeur : supprimés (ceux présents sur un autre équipement restent)
            $vids = fn ($q) => $q->get(['pvid', 'tagged_vlans'])
                ->flatMap(fn ($i) => [$i->pvid, ...($i->tagged_vlans ?? [])])->filter()->map(fn ($v) => (int) $v)->unique();
            $own = $vids(NetInterface::where('device_id', $device->id));
            $elsewhere = $vids(NetInterface::where('device_id', '!=', $device->id)
                ->whereIn('device_id', Device::where('isolated', false)->select('id')))->flip();
            $routedElsewhere = Vlan::whereNotNull('l3_device_id')->pluck('vid')->flip();
            $orphans = $own->reject(fn ($v) => isset($elsewhere[$v]) || isset($routedElsewhere[$v]) || $v === 1)->values()->all();
            if ($orphans) {
                Vlan::whereIn('vid', $orphans)->delete();
            }

            // voisins (liens de la carte) et équipements vus par port : relus côté WAN à la prochaine collecte
            DB::table('neighbors')->where('device_id', $device->id)->delete();
            NetInterface::where('device_id', $device->id)->update(['mac_devices' => null]);

            return ['clients' => $clients, 'vlans_l3' => $l3, 'vlans_deleted' => $orphans];
        });
    }

    /** Règles de NAT source relevées sur le routeur (MikroTik : masquerade / src-nat). */
    public static function natHint(Device $device): ?string
    {
        $rules = $device->facts['nat'] ?? null;
        if (! $rules) {
            return null;
        }
        $outs = collect($rules)->pluck('out_interface')->filter()->unique()->implode(', ');

        return 'NAT détecté ('.collect($rules)->pluck('action')->unique()->implode(', ').($outs ? " sur {$outs}" : '').')';
    }
}
