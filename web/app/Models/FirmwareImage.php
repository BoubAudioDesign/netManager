<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/** Image de firmware déposée depuis l'interface (table firmware_images). */
class FirmwareImage extends Model
{
    protected $guarded = ['id'];

    public function user(): BelongsTo
    {
        return $this->belongsTo(User::class);
    }

    public function path(): string
    {
        return rtrim(config('netmanager.firmware_dir'), '/').'/'.$this->filename;
    }

    /**
     * Famille et version d'après le nom d'une image Comware : « 5130EI-CMW710-R3507P18.ipe » → 5130EI, R3507P18.
     *
     * @return array{family: ?string, release: ?string}
     */
    public static function parseName(string $filename): array
    {
        $family = preg_match('/^(\w+?)-CMW\d/i', $filename, $m) ? strtoupper($m[1]) : null;
        $release = preg_match('/R(\d{4}(?:P\d{2})?)/i', $filename, $m) ? 'R'.strtoupper($m[1]) : null;

        return ['family' => $family, 'release' => $release];
    }

    /**
     * Paquet RouterOS : « routeros-7.16.2-arm64.npk » → routeros, 7.16.2, arm64 ; « routeros-mipsbe-6.49.10.npk »
     * (RouterOS 6) ; « routeros-7.16.2.npk » → x86. Même règle que plugins/mikrotik/upgrade.py:parse_npk.
     *
     * @return array{package: ?string, family: ?string, release: ?string}
     */
    public static function parseNpk(string $filename): array
    {
        if (! preg_match('/^(.+?)-(\d+\.\d+(?:\.\d+)?(?:(?:beta|rc)\d+)?)(?:-([a-z0-9_]+))?\.npk$/i', $filename, $m)) {
            return ['package' => null, 'family' => null, 'release' => null];
        }
        $left = strtolower($m[1]);
        $right = strtolower($m[3] ?? '');
        if ($right !== '') {
            [$package, $arch] = [$left, $right];
        } elseif (str_starts_with($left, 'routeros-')) {
            [$package, $arch] = ['routeros', substr($left, 9)];
        } else {
            [$package, $arch] = [$left, 'x86'];
        }

        return ['package' => $package, 'family' => self::archOf($arch), 'release' => strtolower($m[2])];
    }

    /** Architecture des paquets RouterOS : « x86_64 » (CHR, PC) → x86. */
    public static function archOf(?string $arch): ?string
    {
        $arch = strtolower((string) $arch);

        return $arch === '' ? null : (in_array($arch, ['x86_64', 'x86', 'i386'], true) ? 'x86' : $arch);
    }

    /** Famille des images attendue pour un modèle lu sur le switch : « 5130 48G PoE+ 4SFP+ EI » → 5130EI. */
    public static function familyOfModel(?string $model): ?string
    {
        return preg_match('/\b(\d{4})\b.*?\b(EI|HI|SI|LI)\b/i', (string) $model, $m) ? strtoupper($m[1].$m[2]) : null;
    }
}
