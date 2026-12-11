<?php

namespace App\Support;

class PortName
{
    /**
     * Port physique d'un nom d'interface : « bridge-MAIN/ether6-WIFI » (port d'un bridge MikroTik) → « ether6-WIFI ».
     * Un nom numéroté avec des barres obliques est déjà un port et reste entier : « GigabitEthernet1/0/48 » (Comware),
     * « 1/1 » (ProCurve modulaire).
     */
    public static function physical(?string $name): string
    {
        if (! $name) {
            return '';
        }
        if (! str_contains($name, '/') || preg_match('#^[^/]*\d+(/\d+)+$#', $name)) {
            return $name;
        }

        return substr($name, strrpos($name, '/') + 1);
    }
}
