<?php

namespace App\Http\Middleware;

use App\Models\Device;
use App\Models\FirewallRule;
use App\Models\FirewallZone;
use App\Models\NetInterface;
use App\Models\NetJob;
use App\Models\WifiNetwork;
use Closure;
use Illuminate\Http\Request;
use Symfony\Component\HttpFoundation\Response;

/**
 * Droits par groupe : un compte non administrateur dont le groupe limite les équipements ne peut agir que sur
 * ceux-ci. L'équipement visé est déduit des paramètres de la route ; une action globale (découverte, VLAN sur
 * tout le parc, groupes partagés du pare-feu…) lui est refusée. La consultation reste possible partout.
 */
class EnsureDeviceScope
{
    /** Actions sans équipement précis mais sans effet sur les équipements : toujours permises. */
    private const NEUTRAL = ['access/endpoints', 'access/users', 'exports', 'jobs/{job}', 'clients/{client}'];

    public function handle(Request $request, Closure $next): Response
    {
        $user = $request->user();
        $scope = ($user && $user->role !== 'admin') ? $user->group?->deviceScope() : null;
        if ($scope === null) {
            return $next($request);
        }
        $ids = $this->targets($request);
        if ($ids === null) {
            abort_unless($this->neutral($request), 403, 'Action globale réservée aux comptes sans restriction d\'équipements (groupe).');
        } else {
            $denied = array_diff($ids, $scope);
            if ($denied) {
                $names = Device::whereIn('id', $denied)->pluck('name')->implode(', ');
                abort(403, "Votre groupe ne vous autorise pas à modifier : {$names}.");
            }
        }

        return $next($request);
    }

    private function neutral(Request $request): bool
    {
        $uri = $request->route()?->uri() ?? '';
        foreach (self::NEUTRAL as $prefix) {
            if (str_starts_with($uri, $prefix)) {
                return true;
            }
        }

        return false;
    }

    /** Équipements visés par la requête (null : action globale / non rattachée). */
    private function targets(Request $request): ?array
    {
        $p = $request->route()?->parameters() ?? [];
        $id = fn ($v, string $class, string $col = 'device_id') => $v instanceof $class ? $v->{$col} : $class::whereKey($v)->value($col);
        if (isset($p['device'])) {
            return [(int) ($p['device'] instanceof Device ? $p['device']->id : $p['device'])];
        }
        if (isset($p['interface'])) {
            return [(int) $id($p['interface'], NetInterface::class)];
        }
        if (isset($p['rule'])) {
            return [(int) $id($p['rule'], FirewallRule::class)];
        }
        if (isset($p['zone'])) {
            return [(int) $id($p['zone'], FirewallZone::class)];
        }
        if (isset($p['network'])) {
            return [(int) $id($p['network'], WifiNetwork::class, 'controller_device_id')];
        }
        if (isset($p['job'])) {
            $dev = $id($p['job'], NetJob::class);

            return $dev ? [(int) $dev] : null;
        }
        if ($request->filled('controller_device_id')) { // création d'un réseau wifi
            return [(int) $request->input('controller_device_id')];
        }

        return null;
    }
}
