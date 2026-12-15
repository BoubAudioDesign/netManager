<?php

namespace App\Support;

use App\Models\Client;
use App\Models\Device;
use App\Models\MonitoredLink;
use App\Models\NetInterface;
use App\Models\NetJob;

/**
 * Widgets du tableau de bord : données nécessaires à chacun et disposition par défaut.
 *
 * Ajouter un widget : une entrée dans WIDGETS (données utilisées, largeur par défaut), une source de données
 * dans data() si besoin, puis le composant Vue et son entrée dans resources/js/Dashboard/registry.js.
 * Seules les données des widgets affichés par l'utilisateur sont calculées.
 *
 * Disposition : [{id, type, w, cfg}]. Un widget « multiple » (MULTI) peut être ajouté plusieurs fois : chaque
 * exemplaire a son identifiant (`port-ab12cd`) et ses réglages (`cfg`, ex. l'interface affichée) ; ces widgets
 * chargent eux-mêmes leurs données (page Trafic : /traffic/live, /traffic/interfaces/{id}/series).
 */
class Dashboard
{
    /** Largeurs possibles, en colonnes sur une grille de 12. */
    public const WIDTHS = [2, 3, 4, 6, 8, 12];

    /** id => [données utilisées, largeur par défaut], dans l'ordre de la disposition par défaut. */
    public const WIDGETS = [
        'devices' => [['stats'], 2],
        'clients_wifi' => [['stats'], 2],
        'clients_wired' => [['stats'], 2],
        'poe' => [['stats'], 2],
        'pending' => [['stats'], 2],
        'failures' => [['stats'], 2],
        'wan_traffic' => [['wan'], 8],
        'aps' => [['aps'], 4],
        'busiest_ports' => [['busiest'], 6],
        'recent_jobs' => [['jobs'], 6],
        'port' => [[], 4],
        'link' => [[], 4],
        'switch' => [[], 12],
    ];

    /** Widgets ajoutables plusieurs fois, avec leurs réglages autorisés (clé => entier). */
    public const MULTI = ['port' => ['interface_id'], 'link' => ['link_id'], 'switch' => ['device_id']];

    /** Widgets absents de la disposition par défaut (à choisir et régler par l'utilisateur). */
    private const OPTIONAL = ['port', 'link', 'switch'];

    public static function defaultLayout(): array
    {
        $ids = array_diff(array_keys(self::WIDGETS), self::OPTIONAL);

        return array_values(array_map(fn ($id) => ['id' => $id, 'type' => $id, 'w' => self::WIDGETS[$id][1]], $ids));
    }

    /** Disposition enregistrée, nettoyée (widgets inconnus ou en double retirés, largeurs bornées). */
    public static function layout(?array $saved): array
    {
        if ($saved === null) {
            return self::defaultLayout();
        }
        $layout = [];
        foreach ($saved as $item) {
            $id = (string) ($item['id'] ?? '');
            $type = (string) ($item['type'] ?? $id);
            if (! isset(self::WIDGETS[$type]) || isset($layout[$id])) {
                continue;
            }
            if (isset(self::MULTI[$type]) ? ! preg_match('/^[a-z_]+-[a-z0-9]{1,16}$/', $id) : $id !== $type) {
                continue;
            }
            $w = (int) ($item['w'] ?? 0);
            $entry = ['id' => $id, 'type' => $type, 'w' => in_array($w, self::WIDTHS, true) ? $w : self::WIDGETS[$type][1]];
            if (isset(self::MULTI[$type])) {
                $cfg = is_array($item['cfg'] ?? null) ? $item['cfg'] : [];
                $entry['cfg'] = array_map('intval', array_intersect_key($cfg, array_flip(self::MULTI[$type])));
            }
            $layout[$id] = $entry;
        }

        return array_values($layout);
    }

    /**
     * Ports, équipements et liaisons affichés par une disposition : seules données de trafic servies à un tableau
     * publié sans authentification (PublicDashboardController).
     *
     * @return array{interfaces: list<int>, devices: list<int>, links: list<int>}
     */
    public static function scope(array $layout): array
    {
        $interfaces = $devices = $links = [];
        foreach ($layout as $item) {
            $cfg = $item['cfg'] ?? [];
            match ($item['type']) {
                'port' => isset($cfg['interface_id']) ? $interfaces[] = (int) $cfg['interface_id'] : null,
                'link' => isset($cfg['link_id']) ? $links[] = (int) $cfg['link_id'] : null,
                'switch' => isset($cfg['device_id']) ? $devices[] = (int) $cfg['device_id'] : null,
                'wan_traffic' => ($w = self::wan()) ? $interfaces[] = (int) $w['interface_id'] : null,
                'busiest_ports' => array_push($interfaces, ...self::busiest()->pluck('id')->map(fn ($id) => (int) $id)->all()),
                default => null,
            };
        }
        if ($links) {
            array_push($interfaces, ...MonitoredLink::whereIn('id', $links)->pluck('interface_id')->map(fn ($id) => (int) $id)->all());
        }
        if ($interfaces) {
            array_push($devices, ...NetInterface::whereIn('id', $interfaces)->pluck('device_id')->map(fn ($id) => (int) $id)->all());
        }

        return ['interfaces' => array_values(array_unique($interfaces)), 'devices' => array_values(array_unique($devices)), 'links' => array_values(array_unique($links))];
    }

    /** Données des widgets de la disposition : [clé => valeur]. */
    public static function data(array $layout): array
    {
        $keys = array_unique(array_merge(...array_map(fn ($i) => self::WIDGETS[$i['type']][0], $layout)));

        return collect($keys)->mapWithKeys(fn ($key) => [$key => match ($key) {
            'stats' => self::stats(),
            'wan' => self::wan(),
            'busiest' => self::busiest(),
            'aps' => self::aps(),
            'jobs' => self::jobs(),
        }])->all();
    }

    private static function stats(): array
    {
        $managed = Device::where('adoption_state', 'managed')->get(['id', 'status', 'last_seen_at', 'offline_ack_at', 'offline_ack_seen_at']);
        $offline = $managed->where('status', 'offline');
        $acked = $offline->filter(fn (Device $d) => $d->offlineAcknowledged())->count();

        return [
            'devices_total' => $managed->count(),
            'devices_online' => $managed->where('status', 'online')->count(),
            // les pannes acquittées ne comptent plus comme défaut
            'devices_offline' => $offline->count() - $acked,
            'devices_acked' => $acked,
            'pending' => Device::where('adoption_state', 'pending')->count(),
            'clients_wired' => Client::where('online', true)->where('connection', 'wired')->count(),
            'clients_wifi' => Client::where('online', true)->where('connection', 'wifi')->count(),
            'poe_watts' => round((float) NetInterface::sum('poe_power_w'), 1),
            'jobs_failed' => NetJob::where('status', 'failed')->where('created_at', '>=', now()->subDay())->count(),
        ];
    }

    private static function wan(): ?array
    {
        $seed = Device::where('is_seed', true)->first();
        $wanName = $seed?->facts['wan_interface'] ?? null;
        $iface = $seed && $wanName ? NetInterface::where('device_id', $seed->id)->where('name', $wanName)->first() : null;
        if (! $iface) {
            return null;
        }

        // l'historique est chargé par le widget (palier et zoom choisis à l'affichage)
        return [
            'device' => $seed->name,
            'interface' => $iface->name,
            'interface_id' => $iface->id,
            'rx_bps' => $iface->rx_bps,
            'tx_bps' => $iface->tx_bps,
            'speed_mbps' => $iface->speed_mbps,
        ];
    }

    private static function busiest()
    {
        return NetInterface::with('device:id,name')
            ->where('physical', true)
            ->whereNotNull('rx_bps')
            ->orderByRaw('(COALESCE(rx_bps,0) + COALESCE(tx_bps,0)) DESC')
            ->limit(6)
            ->get()
            ->map(fn ($i) => [
                'id' => $i->id, 'name' => $i->name, 'number' => PortName::number($i->name, $i->default_name), 'device' => $i->device?->name, 'device_id' => $i->device_id,
                'rx_bps' => $i->rx_bps, 'tx_bps' => $i->tx_bps, 'speed_mbps' => $i->speed_mbps,
            ]);
    }

    private static function aps()
    {
        return Device::where('role', 'ap')
            ->where('adoption_state', '!=', 'ignored')
            ->withCount(['clients as clients_count' => fn ($q) => $q->where('online', true)])
            ->orderBy('name')
            ->get(['id', 'name', 'status', 'model', 'adoption_state']);
    }

    private static function jobs()
    {
        return NetJob::with(['device:id,name', 'user:id,name'])->latest('id')->limit(8)->get()
            ->map(fn ($j) => [
                'id' => $j->id, 'type' => $j->type, 'status' => $j->status, 'error' => $j->error,
                'device' => $j->device?->name, 'user' => $j->user?->name,
                'dry_run' => (bool) ($j->payload['dry_run'] ?? false),
                'created_at' => $j->created_at?->toIso8601String(),
            ]);
    }
}
