<?php

namespace App\Support;

use App\Models\Client;
use App\Models\Device;
use App\Models\Endpoint;
use App\Models\MonitoredLink;
use App\Models\NetInterface;
use App\Models\Setting;
use Illuminate\Support\Facades\DB;

/**
 * Lecture de l'historique du trafic des interfaces (écrit et agrégé par le moteur : engine/netmanager_engine/stats.py).
 *
 * Paliers : points bruts (un par sondage, conservés `stats_raw_hours` heures), puis tranches de 5 min (8 jours),
 * 1 h (90 jours) et 1 jour (2 ans). Pour une période donnée, on lit le palier le plus fin qui la couvre encore,
 * regroupé pour ne pas dépasser environ TARGET points.
 */
class Traffic
{
    /** Paliers agrégés : largeur de tranche (s) => conservation (s). Même valeurs que stats.TIERS. */
    public const TIERS = [300 => 8 * 86400, 3600 => 90 * 86400, 86400 => 730 * 86400];

    /** Pas de regroupement proposés (s). */
    public const STEPS = [10, 20, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800];

    public const TARGET = 800;

    public const KINDS = ['trunk' => 'Trunk', 'internet' => 'Internet', 'vpn' => 'VPN', 'other' => 'Autre'];

    /** Types d'interface proposés comme liaisons VPN. */
    public const VPN_TYPES = ['wg', 'wireguard', 'ovpn-client', 'ovpn-server', 'l2tp-client', 'l2tp-server', 'l2tp-ether',
        'pptp-client', 'pptp-server', 'sstp-client', 'sstp-server', 'gre', 'eoip', 'ipip', 'ipsec', 'tunnel', 'vxlan'];

    public static function rawHours(): int
    {
        return max(1, min(168, (int) Setting::read('stats_raw_hours', 24)));
    }

    /**
     * Série [début de tranche (s), entrant moyen, sortant moyen, entrant max, sortant max] (bit/s, null = pas de mesure)
     * de l'interface entre $from et $to (secondes Unix).
     */
    public static function series(int $interfaceId, int $from, int $to): array
    {
        $now = time();
        $to = min($to, $now);
        $from = min($from, $to - 60);
        $span = $to - $from;
        $want = collect(self::STEPS)->first(fn ($s) => $s >= $span / self::TARGET) ?? self::STEPS[count(self::STEPS) - 1];

        // palier le plus fin qui couvre encore le début de la période (marge : la purge passe toutes les heures)
        $res = 0;
        if ($from < $now - self::rawHours() * 3600 - 600) {
            $res = 86400;
            foreach (self::TIERS as $r => $keep) {
                if ($from >= $now - $keep) {
                    $res = $r;
                    break;
                }
            }
        }
        $step = max($want, $res, 10);

        if ($res === 0) {
            $rows = DB::select(
                "SELECT FLOOR(UNIX_TIMESTAMP(ts) / $step) * $step AS b, ROUND(AVG(rx_bps)) AS rx, ROUND(AVG(tx_bps)) AS tx,
                    MAX(rx_bps) AS rxm, MAX(tx_bps) AS txm, COUNT(*) AS n
                 FROM interface_stats WHERE interface_id = ? AND ts >= FROM_UNIXTIME(?) AND ts < FROM_UNIXTIME(?)
                 GROUP BY b ORDER BY b", [$interfaceId, $from, $to]);
        } else {
            $rows = DB::select(
                "SELECT FLOOR(t / $step) * $step AS b, ROUND(SUM(rx_avg * samples) / SUM(samples)) AS rx,
                    ROUND(SUM(tx_avg * samples) / SUM(samples)) AS tx, MAX(rx_max) AS rxm, MAX(tx_max) AS txm, SUM(samples) AS n
                 FROM interface_stats_rollup WHERE interface_id = ? AND res = ? AND t >= ? AND t < ?
                 GROUP BY b ORDER BY b", [$interfaceId, $res, $from - $from % $res, $to]);
        }

        return [
            'from' => $from, 'to' => $to, 'res' => $res, 'step' => $step,
            'points' => self::withGaps(array_map(fn ($r) => [(int) $r->b, (int) $r->rx, (int) $r->tx, (int) $r->rxm, (int) $r->txm], $rows), $step),
        ];
    }

    /**
     * Interruption (interface déconnectée, équipement injoignable) : point vide pour couper la courbe.
     * Seuil : 3 fois l'écart habituel entre deux points (sondage plus espacé que le pas : écart médian).
     */
    public static function withGaps(array $points, int $step): array
    {
        if (count($points) < 3) {
            return $points;
        }
        $gaps = [];
        for ($i = 1; $i < count($points); $i++) {
            $gaps[] = $points[$i][0] - $points[$i - 1][0];
        }
        sort($gaps);
        $limit = 3 * max($step, $gaps[intdiv(count($gaps), 2)]);
        $out = [$points[0]];
        for ($i = 1; $i < count($points); $i++) {
            if ($points[$i][0] - $points[$i - 1][0] > $limit) {
                $out[] = [$points[$i - 1][0] + $step, null, null, null, null];
            }
            $out[] = $points[$i];
        }

        return $out;
    }

    /** Valeurs instantanées (dernier sondage) et description des interfaces demandées : [id => …]. */
    public static function live(array $ids): array
    {
        return NetInterface::with('device:id,name,status')->whereIn('id', $ids)->get()
            ->mapWithKeys(fn (NetInterface $i) => [$i->id => self::describe($i) + [
                'rx_bps' => $i->rx_bps, 'tx_bps' => $i->tx_bps, 'updated_at' => $i->updated_at?->toIso8601String(),
            ]])->all();
    }

    /**
     * Ce qui est branché sur un port : voisin LLDP / CDP, sinon clients filaires en ligne vus sur ce port
     * (hors clients vus derrière un port montant). Nom : device de l'authentification réseau, alias, nom d'hôte,
     * sinon IP ou MAC.
     *
     * @return array{items: list<array{name: string, ip: ?string, mac: ?string}>, total: int}
     */
    public static function attached(NetInterface $i): array
    {
        $items = [];
        $neighbor = $i->device?->neighbors()->with('remoteDevice:id,name')->where('interface_name', $i->name)->first();
        if ($neighbor || $i->neighbor_name) {
            $items[] = ['name' => $neighbor?->remoteDevice?->name ?: ($i->neighbor_name ?: $neighbor?->remote_identity), 'ip' => $neighbor?->remote_address, 'mac' => $neighbor?->remote_mac];
        }
        $clients = $i->is_uplink ? collect() : Client::where('device_id', $i->device_id)->where('interface_name', $i->name)
            ->where('connection', 'wired')->where('online', true)->where('via_uplink', false)->orderByDesc('last_seen_at')->limit(50)->get();
        $names = $clients->isEmpty() ? collect() : Endpoint::whereIn('mac_norm', $clients->map(fn ($c) => Endpoint::normalizeMac($c->mac))->filter()->all())
            ->pluck('name', 'mac_norm');
        foreach ($clients as $c) {
            if ($neighbor && $neighbor->remote_mac && Endpoint::normalizeMac($neighbor->remote_mac) === Endpoint::normalizeMac($c->mac)) {
                $items[0]['ip'] ??= $c->ip;
                continue;
            }
            $items[] = ['name' => $names[Endpoint::normalizeMac($c->mac)] ?? ($c->alias ?: $c->hostname ?: $c->ip ?: $c->mac), 'ip' => $c->ip, 'mac' => $c->mac];
        }

        // voisin sans nom (LLDP sans identité) : IP, sinon MAC
        $items = array_map(fn ($a) => ['name' => $a['name'] ?: ($a['ip'] ?: ($a['mac'] ?: '?'))] + $a, $items);

        return ['items' => array_slice($items, 0, 10), 'total' => count($items)];
    }

    public static function describe(NetInterface $i): array
    {
        return [
            'id' => $i->id, 'name' => $i->name, 'number' => PortName::number($i->name, $i->default_name), 'type' => $i->type,
            'physical' => (bool) $i->physical, 'oper_up' => (bool) $i->oper_up, 'speed_mbps' => $i->speed_mbps,
            'comment' => $i->comment, 'neighbor_name' => $i->neighbor_name,
            'position' => $i->position, 'admin_up' => (bool) $i->admin_up, 'is_uplink' => (bool) $i->is_uplink,
            ...PortVlan::of($i),
            'device_id' => $i->device_id, 'device' => $i->device?->name, 'device_status' => $i->device?->status,
        ];
    }

    public static function links(): array
    {
        return MonitoredLink::with('netInterface.device:id,name,status')->orderBy('position')->orderBy('id')->get()
            ->map(fn (MonitoredLink $l) => [
                'id' => $l->id, 'name' => $l->name, 'kind' => $l->kind, 'interface_id' => $l->interface_id, 'invert' => (bool) $l->invert,
                'capacity_in_mbps' => $l->capacity_in_mbps, 'capacity_out_mbps' => $l->capacity_out_mbps,
                'interface' => $l->netInterface ? self::describe($l->netInterface) : null,
            ])->all();
    }

    /** Liaisons à proposer : accès Internet des routeurs, tunnels VPN, ports montants vers un autre équipement. */
    public static function suggestions(): array
    {
        $taken = MonitoredLink::pluck('interface_id')->all();
        $out = [];
        foreach (Device::where('adoption_state', 'managed')->where('role', 'router')->whereNotNull('facts')->get(['id', 'name', 'facts']) as $d) {
            $wan = $d->facts['wan_interface'] ?? null;
            $iface = $wan ? NetInterface::where('device_id', $d->id)->where('name', $wan)->first() : null;
            if ($iface && ! in_array($iface->id, $taken)) {
                $out[] = ['kind' => 'internet', 'name' => "Internet ($d->name)", 'interface_id' => $iface->id, 'device' => $d->name, 'interface' => $iface->name];
            }
        }
        $vpn = NetInterface::with('device:id,name')->whereIn('type', self::VPN_TYPES)->whereNotIn('id', $taken)
            ->whereHas('device', fn ($q) => $q->where('adoption_state', 'managed'))->orderBy('device_id')->orderBy('name')->limit(30)->get();
        foreach ($vpn as $i) {
            $out[] = ['kind' => 'vpn', 'name' => $i->comment ?: $i->name, 'interface_id' => $i->id, 'device' => $i->device?->name, 'interface' => $i->name];
        }
        // ports montants : une seule fois par paire d'équipements (mesurée d'un côté suffit)
        $pairs = [];
        $up = NetInterface::with('device:id,name')->where('is_uplink', true)->where('physical', true)->whereNotNull('neighbor_name')
            ->whereNotIn('id', $taken)->whereHas('device', fn ($q) => $q->where('adoption_state', 'managed'))
            ->orderBy('device_id')->orderBy('position')->limit(80)->get();
        foreach ($up as $i) {
            $pair = collect([$i->device?->name, $i->neighbor_name])->map(fn ($n) => mb_strtolower((string) $n))->sort()->join('|');
            if (isset($pairs[$pair])) {
                continue;
            }
            $pairs[$pair] = true;
            $out[] = ['kind' => 'trunk', 'name' => "{$i->device?->name} ↔ {$i->neighbor_name}", 'interface_id' => $i->id,
                'device' => $i->device?->name, 'interface' => $i->name];
        }

        return $out;
    }
}
