<?php

namespace App\Http\Controllers;

use App\Models\Client;
use App\Models\Device;
use App\Models\Endpoint;
use App\Models\Group;
use App\Models\QosPolicy;
use App\Models\Vlan;
use App\Support\Jobs;
use App\Support\QosTargets;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\Rule;

/**
 * Bande passante d'un routeur MikroTik (décision 0013), onglet « Bande passante » de la page Routeur.
 * Une politique (client, groupe, VLAN, interface) est gardée en base et rendue en file simple « nm-qos-<id> » par
 * une tâche « apply » prévisualisée (qos.policy.set / remove, qos.capacity.set). Le routeur reste maître : l'état
 * affiché vient de l'image relue (`facts.qos`), comparée à la politique.
 */
class QosController extends Controller
{
    private const MBPS = 1_000_000;

    private function ensureQos(Device $device): void
    {
        abort_unless($device->role === 'router' && $device->plugin === 'mikrotik' && isset($device->facts['qos']), 422,
            "Bande passante non gérée pour {$device->name} (routeur MikroTik relu requis).");
    }

    private static function bps(mixed $mbps): ?int
    {
        return $mbps === null || $mbps === '' || (float) $mbps <= 0 ? null : (int) round((float) $mbps * self::MBPS);
    }

    private function dispatch(Device $device, array $op, array $data)
    {
        $op['force'] = (bool) ($data['force'] ?? false);

        return Jobs::dispatch('apply', $device, ['ops' => [$op], 'dry_run' => (bool) ($data['dry_run'] ?? true)]);
    }

    /** Ajout ou modification d'une politique ; une cible déjà visée sur ce routeur reprend sa politique. */
    public function save(Request $request, Device $device)
    {
        $this->ensureQos($device);
        $data = $request->validate([
            'id' => ['nullable', 'integer'],
            'target_type' => ['required', Rule::in(QosTargets::TYPES)],
            'target_ref' => ['required', 'string', 'max:64'],
            'max_down' => ['nullable', 'numeric', 'min:0', 'max:100000'],
            'max_up' => ['nullable', 'numeric', 'min:0', 'max:100000'],
            'priority' => ['required', Rule::in(['high', 'normal', 'low'])],
            'enabled' => ['boolean'],
            'comment' => ['nullable', 'string', 'max:120'],
            'force' => ['boolean'],
            'dry_run' => ['boolean'],
        ]);
        $policy = ! empty($data['id'])
            ? QosPolicy::where('device_id', $device->id)->findOrFail($data['id'])
            : QosPolicy::where('device_id', $device->id)->where('target_type', $data['target_type'])
                ->where('target_ref', $data['target_ref'])->first();
        $resolved = QosTargets::resolve($device, $data['target_type'], $data['target_ref']);
        abort_unless($resolved['targets'], 422, $resolved['warning'] ?? 'Cible sans adresse');
        $values = [
            'target_type' => $data['target_type'], 'target_ref' => $data['target_ref'],
            'max_down' => self::bps($data['max_down'] ?? null), 'max_up' => self::bps($data['max_up'] ?? null),
            'priority' => $data['priority'], 'enabled' => (bool) ($data['enabled'] ?? true),
            'comment' => $data['comment'] ?? null,
        ];
        if (! ($data['dry_run'] ?? true)) {
            $policy ??= new QosPolicy(['device_id' => $device->id]);
            $policy->fill($values + ['applied_targets' => $resolved['targets'], 'applied_at' => now()])->save();
        }
        $job = $this->dispatch($device, [
            'op' => 'qos.policy.set', 'id' => $policy?->id, 'label' => $values['comment'] ?: $resolved['label'],
            'targets' => $resolved['targets'], 'max_down' => $values['max_down'] ?? 0, 'max_up' => $values['max_up'] ?? 0,
            'priority' => $values['priority'], 'enabled' => $values['enabled'],
        ], $data);

        return response()->json(['job' => $job, 'policy_id' => $policy?->id, 'warning' => $resolved['warning']]);
    }

    /** Suppression d'une politique (ou d'une file « nm-qos-<id> » restée sur le routeur sans politique). */
    public function remove(Request $request, Device $device, int $id)
    {
        $this->ensureQos($device);
        $data = $request->validate(['dry_run' => ['boolean']]);
        $job = $this->dispatch($device, ['op' => 'qos.policy.remove', 'id' => $id], $data);
        if (! ($data['dry_run'] ?? true)) {
            QosPolicy::where('device_id', $device->id)->whereKey($id)->delete();
        }

        return response()->json(['job' => $job]);
    }

    /** Capacité de la liaison Internet (file parente) ; 0 / vide : retirée. */
    public function capacity(Request $request, Device $device)
    {
        $this->ensureQos($device);
        $data = $request->validate([
            'down' => ['nullable', 'numeric', 'min:0', 'max:100000'],
            'up' => ['nullable', 'numeric', 'min:0', 'max:100000'],
            'dry_run' => ['boolean'],
        ]);
        $down = self::bps($data['down'] ?? null);
        $up = self::bps($data['up'] ?? null);
        abort_if(($down === null) !== ($up === null), 422, 'Indiquer les deux débits (descendant et montant), ou aucun pour retirer la capacité.');
        $job = $this->dispatch($device, ['op' => 'qos.capacity.set', 'down' => $down ?? 0, 'up' => $up ?? 0], $data);
        if (! ($data['dry_run'] ?? true)) {
            $device->forceFill(['qos_down' => $down, 'qos_up' => $up])->save();
        }

        return response()->json(['job' => $job]);
    }

    /**
     * Données de l'onglet Bande passante de la page Routeur : politiques avec leur état et leur débit en cours,
     * capacité, files du routeur hors netManager, choix de cibles.
     */
    public static function props(?Device $router): array
    {
        if (! $router) {
            return ['qos' => null];
        }
        $qos = $router->facts['qos'] ?? null;
        // débit en cours : sondeur SNMP (≈ 10 s, table qos_rates) s'il est récent, sinon relevé de la dernière collecte
        $rates = DB::table('qos_rates')->where('device_id', $router->id)->where('updated_at', '>=', now()->subMinute())
            ->get()->keyBy(fn ($r) => "{$r->kind}:{$r->name}");
        $live = fn (string $kind, array $q) => ($r = $rates["{$kind}:{$q['name']}"] ?? null)
            ? ($kind === 'tree' ? ['rate' => (int) $r->rate_down] : ['rate_down' => (int) $r->rate_down, 'rate_up' => (int) $r->rate_up])
            : [];
        $policies = QosPolicy::where('device_id', $router->id)->orderBy('target_type')->orderBy('id')->get()
            ->map(function (QosPolicy $p) use ($router, $qos, $live) {
                $r = QosTargets::resolve($router, $p->target_type, $p->target_ref);
                $q = $qos['policies'][(string) $p->id] ?? null;
                $q = $q ? $live('simple', $q) + $q : null;

                return $p->only('id', 'target_type', 'target_ref', 'max_down', 'max_up', 'priority', 'enabled', 'comment') + [
                    'label' => $r['label'], 'targets' => $r['targets'], 'warning' => $r['warning'],
                    'status' => QosTargets::status($p, $qos, $r['targets']),
                    'rate_down' => $q['rate_down'] ?? null, 'rate_up' => $q['rate_up'] ?? null,
                ];
            });
        $known = $policies->pluck('id')->map(fn ($id) => (string) $id)->all();

        return ['qos' => $qos === null ? null : [
            'capacity' => ['down' => $router->qos_down, 'up' => $router->qos_up],
            'parent' => $qos['parent'] ?? null,
            'fasttrack' => $qos['fasttrack'] ?? null,
            'policies' => $policies->values(),
            // files nm-qos-<id> sans politique (supprimée de netManager, tâche interrompue) : à retirer
            'orphans' => collect($qos['policies'] ?? [])->keys()->map(fn ($k) => (string) $k)->diff($known)->values(),
            // files du routeur hors netManager (lecture seule)
            'other_simple' => collect($qos['simple'] ?? [])->filter(fn ($q) => ! str_starts_with((string) $q['name'], 'nm-qos'))
                ->map(fn ($q) => $live('simple', $q) + $q)->values(),
            'tree' => collect($qos['tree'] ?? [])->map(fn ($q) => $live('tree', $q) + $q)->values(),
            'live' => $rates->isNotEmpty(), // débits du sondeur SNMP (sinon : dernière collecte)
            'options' => self::options($router),
        ]];
    }

    /** Cibles proposées : clients avec une adresse, groupes, VLAN routés par ce routeur (interfaces : page). */
    private static function options(Device $router): array
    {
        $names = Endpoint::whereNotNull('name')->pluck('name', 'mac_norm');
        $clients = Client::whereNotNull('ip')->orderByDesc('online')->orderBy('ip')->limit(1000)
            ->get(['mac', 'ip', 'alias', 'hostname', 'online'])
            ->map(fn ($c) => ['mac' => $c->mac, 'ip' => $c->ip, 'online' => (bool) $c->online,
                'name' => $names[Endpoint::normalizeMac($c->mac)] ?? ($c->alias ?: $c->hostname)]);

        return [
            'clients' => $clients->values(),
            'groups' => Group::orderBy('name')->get(['id', 'name', 'color']),
            'vlans' => Vlan::where('l3_device_id', $router->id)->whereNotNull('l3')->orderBy('vid')->get(['id', 'vid', 'name'])
                ->map(fn ($v) => ['id' => $v->id, 'label' => "VLAN {$v->vid} · {$v->name}"])->values(),
        ];
    }
}
