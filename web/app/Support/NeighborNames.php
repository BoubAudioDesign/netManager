<?php

namespace App\Support;

use Illuminate\Support\Facades\DB;

/**
 * Nom affiché du voisin d'un port (interfaces.neighbor_name) : pour un équipement connu de netManager, son nom
 * dans netManager, jamais celui qu'il annonce en LLDP / CDP. Le moteur l'écrit à chaque collecte ; ici, mise à jour
 * immédiate après le renommage d'un équipement (Device::booted).
 */
class NeighborNames
{
    /**
     * Un port peut voir plusieurs voisins (MNDP diffuse dans tout le segment) : seul le voisin déjà affiché est
     * renommé, reconnu à son nom annoncé, son adresse ou, après un renommage, l'ancien nom.
     */
    public static function refresh(?int $remoteDeviceId = null, ?string $oldName = null): int
    {
        $sql = 'UPDATE interfaces i
            JOIN neighbors n ON n.device_id = i.device_id AND n.interface_name = i.name
            JOIN devices d ON d.id = n.remote_device_id
            SET i.neighbor_name = d.name
            WHERE i.neighbor_name <> d.name
              AND (i.neighbor_name = n.remote_identity OR i.neighbor_name = n.remote_address'.($oldName !== null ? ' OR i.neighbor_name = ?' : '').')';
        $args = $oldName !== null ? [$oldName] : [];
        if ($remoteDeviceId !== null) {
            $sql .= ' AND d.id = ?';
            $args[] = $remoteDeviceId;
        }

        return DB::update($sql, $args);
    }
}
