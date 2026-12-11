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

    /**
     * Numéro affiché d'un port (le nom complet reste au survol) : « GigabitEthernet1/0/48 » → « 48 », « g7 » → « 7 »,
     * MikroTik d'après le nom d'usine : « ether8-SW-MAIN » (ether8) → « 8 », « sfp-sfpplus1 » → « SFP1 ».
     * Sans numéro reconnaissable : le nom.
     */
    public static function number(?string $name, ?string $default = null): string
    {
        $n = self::physical($default ?: $name);
        if ($n === '') {
            return '';
        }
        if (preg_match('/^(?:sfp|qsfp)[a-z+-]*?(\d+)(?:-|$)/i', $n, $m)) {
            return 'SFP'.$m[1];
        }
        if (preg_match('/^(?:ether|combo)(\d+)(?:-|$)/i', $n, $m) || preg_match('/(\d+)$/', $n, $m)) {
            return $m[1];
        }

        return $n;
    }

    /**
     * Nom choisi pour le port (champ « Nom du port ») : sur MikroTik, porté par le nom de l'interface
     * (« ether8-SW-MAIN » → « SW-MAIN », nom d'usine seul → vide) ; ailleurs, la description du port.
     */
    public static function label(string $name, ?string $default, ?string $comment): string
    {
        if (! $default) {
            return trim((string) $comment);
        }
        if ($name === $default) {
            return '';
        }

        return str_starts_with($name, $default.'-') ? substr($name, strlen($default) + 1) : $name;
    }
}
