<?php

namespace App\Support;

use App\Models\Device;

/**
 * Liaisons Internet d'un routeur (image `facts.internet` lue à la collecte, plug-in MikroTik) : interfaces de la
 * liste WAN, en mode manuel (membre statique) ou automatique (ajoutée par la détection Internet de RouterOS).
 */
class InternetLinks
{
    /** @return array<string, array{mode: string, state: ?string, rtt: ?string}> interface → liaison */
    public static function of(?Device $device): array
    {
        $out = [];
        foreach ($device?->facts['internet']['links'] ?? [] as $l) {
            if (! empty($l['interface'])) {
                $out[$l['interface']] = ['mode' => $l['mode'] ?? 'manual', 'state' => $l['state'] ?? null, 'rtt' => $l['rtt'] ?? null];
            }
        }

        return $out;
    }
}
