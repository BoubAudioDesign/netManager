<?php

namespace App\Support;

use App\Models\NetInterface;
use App\Models\Setting;
use Illuminate\Validation\ValidationException;

/** Traduit le formulaire de port en opérations unifiées pour le plug-in. */
class PortOps
{
    public static function fromForm(NetInterface $if, array $data): array
    {
        // port déconnecté au moment de la modification : rien n'est branché derrière, rien ne peut être coupé ;
        // pas de confirmation renforcée, ni côté site ni côté équipement (garde-fou des plug-ins levé par force)
        $force = (bool) ($data['force'] ?? false) || ! $if->oper_up;
        $ops = [];

        // nom du port : poussé sur l'équipement (description), relu à la synchronisation
        if (array_key_exists('description', $data)) {
            $name = trim((string) $data['description']);
            if ($name !== PortName::label($if->name, $if->default_name, $if->comment)) {
                $ops[] = ['op' => 'port.set_description', 'interface' => $if->name, 'description' => $name];
            }
        }

        if (array_key_exists('admin_up', $data) && (bool) $data['admin_up'] !== $if->admin_up) {
            if (! $data['admin_up'] && $if->is_uplink && ! $force) {
                self::needsForce("« {$if->name} » est un port montant : le désactiver peut couper l'accès à une partie du réseau.");
            }
            $ops[] = ['op' => 'port.set_admin', 'interface' => $if->name, 'enabled' => (bool) $data['admin_up'], 'force' => $force];
        }

        if ($if->poe_supported) {
            $poe = ['op' => 'poe.set', 'interface' => $if->name];
            if (! empty($data['poe_mode']) && $data['poe_mode'] !== $if->poe_mode) {
                $poe['mode'] = $data['poe_mode'];
            }
            if (! empty($data['poe_priority']) && $data['poe_priority'] !== $if->poe_priority) {
                $poe['priority'] = $data['poe_priority'];
            }
            if (isset($data['poe_max_w']) && $data['poe_max_w'] !== '' && (float) $data['poe_max_w'] !== (float) $if->poe_max_w) {
                $poe['max_power_w'] = (float) $data['poe_max_w'];
            }
            if (count($poe) > 2) {
                $ops[] = $poe;
            }
        }

        $macOp = null;
        $macAuth = array_key_exists('mac_auth', $data) ? (bool) $data['mac_auth'] : (bool) $if->mac_auth;
        $multi = $macAuth && (array_key_exists('mac_auth_multi_vlan', $data)
            ? (bool) $data['mac_auth_multi_vlan'] : (bool) $if->mac_auth_multi_vlan);
        if ($macAuth !== (bool) $if->mac_auth || $multi !== (bool) $if->mac_auth_multi_vlan) {
            if ($macAuth && ! $if->mac_auth && $if->is_uplink && ! $force) {
                self::needsForce("« {$if->name} » est un port montant : l'authentification MAC y couperait les équipements situés derrière.");
            }
            if ($macAuth && ! Setting::read('radius_secret')) {
                throw ValidationException::withMessages(['mac_auth' => 'Serveur RADIUS non configuré (relancer deploy/install.sh).']);
            }
            $macOp = ['op' => 'port.set_mac_auth', 'interface' => $if->name, 'enabled' => $macAuth,
                'multi_vlan' => $multi, 'force' => $force];
            // désactivation avant le changement de VLAN (un trunk refuse l'auth MAC),
            // activation après (elle exige un port déjà en access)
            if (! $macAuth) {
                $ops[] = $macOp;
                $macOp = null;
            }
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

        if (! empty($macOp)) {
            $ops[] = $macOp;
        }

        return $ops;
    }

    private static function needsForce(string $message): never
    {
        throw ValidationException::withMessages(['force' => $message]);
    }
}
