<?php

namespace App\Support;

use App\Models\Client;
use App\Models\Device;
use App\Models\Endpoint;
use App\Models\Group;
use App\Models\NetInterface;
use App\Models\QosPolicy;
use App\Models\Vlan;

/**
 * Bande passante (décision 0013) : cible d'une politique traduite pour le routeur, et état de la politique comparé
 * à l'image lue sur le routeur (`facts.qos`).
 * - client : son adresse IP (avertissement si le bail est dynamique : l'adresse peut changer) ;
 * - groupe : les adresses IP connues des appareils déclarés dans le groupe (une file partagée par le groupe) ;
 * - VLAN : le réseau de son interface routée, sur ce routeur ;
 * - interface : son nom.
 */
class QosTargets
{
    public const TYPES = ['client', 'group', 'vlan', 'interface'];

    /** @return array{targets: list<string>, label: string, warning: ?string} */
    public static function resolve(Device $router, string $type, string $ref): array
    {
        return match ($type) {
            'client' => self::client($ref),
            'group' => self::group($ref),
            'vlan' => self::vlan($router, $ref),
            'interface' => self::iface($router, $ref),
            default => ['targets' => [], 'label' => $ref, 'warning' => 'Type de cible inconnu'],
        };
    }

    private static function client(string $mac): array
    {
        $norm = Endpoint::normalizeMac($mac);
        $c = $norm ? Client::where('mac', Endpoint::formatMac($norm))->first() : null;
        $known = $norm ? Endpoint::where('mac_norm', $norm)->value('name') : null;
        $label = $known ?: ($c?->alias ?: ($c?->hostname ?: ($norm ? Endpoint::formatMac($norm) : $mac)));
        if (! $c?->ip) {
            return ['targets' => [], 'label' => $label, 'warning' => 'Adresse IP du client inconnue : rien à limiter'];
        }
        $static = $c->dhcp['static'] ?? null;

        return ['targets' => [$c->ip], 'label' => $label,
            'warning' => $static === false ? "Bail DHCP dynamique : si l'adresse change, la politique est à réappliquer (réserver l'adresse l'évite)" : null];
    }

    private static function group(string $id): array
    {
        $g = Group::find((int) $id);
        if (! $g) {
            return ['targets' => [], 'label' => "Groupe #{$id}", 'warning' => 'Groupe introuvable'];
        }
        $macs = Endpoint::where('group_id', $g->id)->pluck('mac_norm')->filter()->map(fn ($n) => Endpoint::formatMac($n));
        $ips = Client::whereIn('mac', $macs)->whereNotNull('ip')->pluck('ip')->unique()->sort()->values()->all();
        $missing = $macs->count() - count($ips);

        return ['targets' => $ips, 'label' => "Groupe {$g->name}",
            'warning' => ! $ips ? 'Aucun appareil du groupe avec une adresse IP connue'
                : ($missing > 0 ? "{$missing} appareil(s) du groupe sans adresse IP connue : non concernés" : null)];
    }

    private static function vlan(Device $router, string $id): array
    {
        $v = Vlan::find((int) $id);
        if (! $v) {
            return ['targets' => [], 'label' => "VLAN #{$id}", 'warning' => 'VLAN introuvable'];
        }
        $label = "VLAN {$v->vid} · {$v->name}";
        $address = $v->l3['address'] ?? null;
        if (! $address || (int) $v->l3_device_id !== $router->id) {
            return ['targets' => [], 'label' => $label, 'warning' => "Le VLAN n'est pas routé par {$router->name}"];
        }
        [$ip, $prefix] = array_pad(explode('/', $address), 2, '32');
        $mask = (int) $prefix === 0 ? 0 : (~0 << (32 - (int) $prefix)) & 0xFFFFFFFF;
        $network = long2ip(ip2long($ip) & $mask)."/{$prefix}";

        return ['targets' => [$network], 'label' => $label, 'warning' => null];
    }

    private static function iface(Device $router, string $name): array
    {
        $exists = NetInterface::where('device_id', $router->id)->where('name', $name)->exists();

        return ['targets' => $exists ? [$name] : [], 'label' => "Interface {$name}",
            'warning' => $exists ? null : "Interface introuvable sur {$router->name}"];
    }

    /**
     * État d'une politique d'après l'image du routeur : applied (conforme), disabled (désactivée et conforme),
     * pending (absente du routeur), drift (cible ou réglages différents : à réappliquer), unknown (pas encore lu).
     */
    public static function status(QosPolicy $p, ?array $qos, array $targets): string
    {
        if ($qos === null) {
            return 'unknown';
        }
        $q = $qos['policies'][(string) $p->id] ?? null;
        if (! $q) {
            return 'pending';
        }
        $same = $q['targets'] === self::normalize($targets)
            && (int) $q['max_down'] === (int) ($p->max_down ?? 0) && (int) $q['max_up'] === (int) ($p->max_up ?? 0)
            && (int) $q['priority'] === self::priority($p->priority) && (bool) $q['disabled'] === ! $p->enabled;

        return ! $same ? 'drift' : ($p->enabled ? 'applied' : 'disabled');
    }

    /** Cibles comme le moteur les lit (`targets_of`) : /32 omis, triées, sans doublon. */
    public static function normalize(array $targets): array
    {
        $out = array_values(array_unique(array_map(fn ($t) => preg_replace('#/32$#', '', trim((string) $t)), $targets)));
        sort($out, SORT_STRING);

        return $out;
    }

    public static function priority(string $p): int
    {
        return ['high' => 1, 'normal' => 4, 'low' => 8][$p] ?? 4;
    }
}
