<?php

namespace App\Support;

use App\Models\NetInterface;
use Illuminate\Validation\ValidationException;

/** Traduit le formulaire de port en opérations unifiées pour le plug-in. */
class PortOps
{
    public static function fromForm(NetInterface $if, array $data): array
    {
        $force = (bool) ($data['force'] ?? false);
        $ops = [];

        if (array_key_exists('admin_up', $data) && (bool) $data['admin_up'] !== $if->admin_up) {
            if (! $data['admin_up'] && $if->is_uplink && ! $force) {
                self::needsForce("« {$if->name} » est un port montant : le désactiver peut couper l'accès à une partie du réseau.");
            }
            $ops[] = ['op' => 'port.set_admin', 'interface' => $if->name, 'enabled' => (bool) $data['admin_up'], 'force' => $force];
        }

        if (! empty($data['poe_mode']) && $if->poe_supported && $data['poe_mode'] !== $if->poe_mode) {
            $ops[] = ['op' => 'poe.set', 'interface' => $if->name, 'mode' => $data['poe_mode']];
        }

        if (in_array($if->mode, ['access', 'trunk'], true) && ! empty($data['mode'])) {
            $tagged = array_values(array_unique(array_map('intval', $data['tagged_vlans'] ?? [])));
            sort($tagged);
            $current = $if->tagged_vlans ?? [];
            sort($current);
            $pvid = isset($data['pvid']) ? (int) $data['pvid'] : null;

            $changed = $data['mode'] !== $if->mode
                || $pvid !== $if->pvid
                || ($data['mode'] === 'trunk' && $tagged !== $current);

            if ($changed) {
                if ($if->is_uplink && ! $force) {
                    self::needsForce("« {$if->name} » est un port montant / trunk : modifier ses VLAN peut couper l'accès aux équipements situés derrière.");
                }
                $ops[] = $data['mode'] === 'access'
                    ? ['op' => 'port.set_access', 'interface' => $if->name, 'vlan' => $pvid ?: 1, 'force' => $force]
                    : ['op' => 'port.set_trunk', 'interface' => $if->name, 'vlans' => $tagged, 'native' => $pvid, 'force' => $force];
            }
        }

        return $ops;
    }

    private static function needsForce(string $message): never
    {
        throw ValidationException::withMessages(['force' => $message]);
    }
}
