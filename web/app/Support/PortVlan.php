<?php

namespace App\Support;

use App\Models\NetInterface;
use App\Models\Vlan;

/**
 * VLAN auquel un port est raccordé, pour colorer sa bordure (face avant) : VLAN attribué par l'authentification
 * MAC s'il y en a un, sinon VLAN natif (pvid). Port montant ou trunk : aucun (il transporte plusieurs VLAN).
 */
class PortVlan
{
    /** @var array<int, array{name: string, color: ?string}>|null */
    private static ?array $vlans = null;

    /** @param list<int>|null $active VLAN actifs connus (authentification MAC), sinon interfaces.active_vlans */
    public static function of(NetInterface $i, ?array $active = null): array
    {
        $vid = null;
        if (! $i->is_uplink && $i->mode !== 'trunk') {
            $active ??= $i->mac_auth ? ($i->active_vlans ?? []) : [];
            $vid = $i->mac_auth && $active ? (int) $active[0] : ($i->pvid ? (int) $i->pvid : null);
        }
        self::$vlans ??= Vlan::get(['vid', 'name', 'color'])->mapWithKeys(fn ($v) => [(int) $v->vid => ['name' => $v->name, 'color' => $v->color]])->all();
        $v = $vid ? (self::$vlans[$vid] ?? null) : null;

        return ['vlan' => $vid, 'vlan_name' => $v['name'] ?? null, 'vlan_color' => $v['color'] ?? null];
    }
}
