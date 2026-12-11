<?php

namespace App\Support;

/** Fabricant d'une carte réseau d'après le préfixe (OUI) de son adresse MAC (fichier IEEE du système). */
class Oui
{
    public static function vendor(?string $mac): ?string
    {
        $hex = strtoupper(preg_replace('/[^0-9a-fA-F]/', '', (string) $mac));
        if (strlen($hex) < 6 || self::isRandom($mac)) {
            return null;
        }
        $path = config('netmanager.oui_file');
        if (! $path || ! is_readable($path)) {
            return null;
        }
        $content = file_get_contents($path);
        $needle = implode('-', str_split(substr($hex, 0, 6), 2));
        $pos = strpos($content, $needle.'   (hex)');
        if ($pos === false) {
            return null;
        }
        $line = strtok(substr($content, $pos, 300), "\n");

        return trim(substr($line, strpos($line, '(hex)') + 5)) ?: null;
    }

    /** Adresse administrée localement (bit 2 du premier octet) : MAC aléatoire / privée des téléphones et ordinateurs récents. */
    public static function isRandom(?string $mac): bool
    {
        $hex = preg_replace('/[^0-9a-fA-F]/', '', (string) $mac);

        return strlen($hex) >= 2 && (hexdec(substr($hex, 0, 2)) & 0x02) === 0x02;
    }
}
