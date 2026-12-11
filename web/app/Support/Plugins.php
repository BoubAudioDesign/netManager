<?php

namespace App\Support;

use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\Http;

/** Catalogue des plug-ins, lu sur l'API interne du moteur (mis en cache 5 minutes). */
class Plugins
{
    /** @return array<string, array<string, mixed>> nom → description (capabilities, version…) */
    public static function catalog(): array
    {
        if (is_array($cached = Cache::get('nm.plugins.catalog'))) {
            return $cached;
        }
        try {
            $response = Http::timeout(2)->get(rtrim(config('netmanager.engine_url'), '/').'/plugins');
            if ($response->ok()) {
                $catalog = collect($response->json('plugins') ?? [])->keyBy('name')->all();
                Cache::put('nm.plugins.catalog', $catalog, 300);

                return $catalog;
            }
        } catch (\Throwable) {
            // moteur arrêté : aucune capacité connue, nouvel essai au prochain appel
        }

        return [];
    }

    /** @return list<string> */
    public static function capabilities(?string $plugin): array
    {
        return $plugin ? array_values(self::catalog()[$plugin]['capabilities'] ?? []) : [];
    }

    public static function supports(?string $plugin, string $capability): bool
    {
        return in_array($capability, self::capabilities($plugin), true);
    }
}
