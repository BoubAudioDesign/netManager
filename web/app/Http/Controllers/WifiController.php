<?php

namespace App\Http\Controllers;

use App\Models\Device;
use App\Models\Neighbor;
use App\Models\Vlan;
use App\Models\WifiNetwork;
use App\Support\Crypto;
use App\Support\Jobs;
use Illuminate\Http\Request;
use Illuminate\Support\Carbon;
use Illuminate\Support\Str;
use Inertia\Inertia;

class WifiController extends Controller
{
    public function index()
    {
        // réseaux des contrôleurs ignorés (fiche en double d'un routeur…) : non affichés
        $all = WifiNetwork::with('controller:id,name,adoption_state')
            ->where(fn ($q) => $q->whereNull('controller_device_id')
                ->orWhereHas('controller', fn ($c) => $c->where('adoption_state', '!=', 'ignored')))
            ->orderByDesc('is_temporary')->orderBy('ssid')->orderBy('name')->get();

        // un SSID décliné en plusieurs configurations CAPsMAN (2,4 / 5 GHz…) sur un même contrôleur : une seule ligne
        $networks = $all->groupBy(fn (WifiNetwork $n) => self::groupKey($n))->map(function ($group) {
            $n = $group->first();

            return $n->toArray() + [
                'has_passphrase' => (bool) $n->passphrase,
                'group_ids' => $group->pluck('id')->all(),
                'group_names' => $group->pluck('name')->all(),
                'bands' => self::bands($group->pluck('name')->all()),
                'state' => $group->contains(fn ($m) => $m->state === 'error') ? 'error' : $n->state,
                'last_error' => $group->pluck('last_error')->filter()->first(),
            ];
        })->values();

        $aps = Device::where('role', 'ap')->where('adoption_state', '!=', 'ignored')
            ->withCount(['clients as clients_count' => fn ($q) => $q->where('online', true)])
            ->orderByRaw("FIELD(adoption_state, 'pending', 'adopting', 'managed')")
            ->orderBy('name')
            ->get(['id', 'name', 'host', 'mac', 'model', 'os_version', 'status', 'adoption_state', 'managed_by_device_id', 'last_seen_at']);

        $uplinks = Neighbor::with('device:id,name')->whereIn('remote_device_id', $aps->pluck('id'))->get()
            ->groupBy('remote_device_id')
            ->map(fn ($rows) => $rows->map(fn ($n) => ['device' => $n->device?->name, 'device_id' => $n->device_id, 'interface' => $n->interface_name])->first());

        $controllers = Device::where('adoption_state', 'managed')->get()
            ->filter(fn ($d) => $d->isCapsmanController() || $d->role === 'router')
            ->map(fn ($d) => ['id' => $d->id, 'name' => $d->name, 'capsman' => $d->isCapsmanController()])
            ->values();

        return Inertia::render('Wifi/Index', [
            'networks' => $networks,
            'aps' => $aps->map(fn ($ap) => $ap->toArray() + ['uplink' => $uplinks[$ap->id] ?? null]),
            'controllers' => $controllers,
            'vlans' => Vlan::orderBy('vid')->get(['vid', 'name']),
        ]);
    }

    /** Configurations d'un même réseau : même contrôleur, SSID, VLAN, sécurité et caractère temporaire. */
    private static function groupKey(WifiNetwork $n): string
    {
        return implode('|', [$n->controller_device_id, $n->ssid, $n->vlan_vid, $n->security, (int) $n->is_temporary,
            $n->is_temporary ? $n->id : '']);
    }

    /** « 2,4 GHz », « 5 GHz » d'après les noms de configuration (CFG-Regie2.4, CFG-Regie5, …-2G / -5G). */
    private static function bands(array $names): array
    {
        $bands = [];
        foreach ($names as $name) {
            $s = strtolower((string) $name);
            if (preg_match('/2[.,]?4|2g|24g/', $s)) {
                $bands['2,4 GHz'] = true;
            } elseif (preg_match('/(^|[^0-9])5(g|ghz)?($|[^0-9])/', $s)) {
                $bands['5 GHz'] = true;
            }
        }

        return array_keys($bands);
    }

    /** Autres configurations du même réseau (modifiées / supprimées avec lui). */
    private static function siblings(WifiNetwork $network)
    {
        if ($network->is_temporary) {
            return collect();
        }

        return WifiNetwork::where('id', '!=', $network->id)->where('controller_device_id', $network->controller_device_id)
            ->where('ssid', $network->ssid)->where('security', $network->security)->where('is_temporary', false)
            ->where(fn ($q) => $network->vlan_vid === null ? $q->whereNull('vlan_vid') : $q->where('vlan_vid', $network->vlan_vid))
            ->get();
    }

    private function validated(Request $request, ?WifiNetwork $network = null): array
    {
        $data = $request->validate([
            'name' => ['required', 'string', 'max:64'],
            'ssid' => ['required', 'string', 'max:32'],
            'security' => ['required', 'in:wpa2-psk,open'],
            'passphrase' => [$network?->passphrase ? 'nullable' : 'required_if:security,wpa2-psk', 'nullable', 'string', 'min:8', 'max:63'],
            'vlan_vid' => ['nullable', 'integer', 'between:1,4094'],
            'controller_device_id' => ['required', 'exists:devices,id'],
            'enabled' => ['boolean'],
            'hide_ssid' => ['boolean'],
            'is_temporary' => ['boolean'],
            'starts_at' => ['nullable', 'date'],
            'ends_at' => ['nullable', 'date'],
            'duration_minutes' => ['nullable', 'integer', 'min:5', 'max:525600'],
        ]);

        if (! empty($data['is_temporary'])) {
            $start = ! empty($data['starts_at']) ? Carbon::parse($data['starts_at'])->utc() : now();
            $end = ! empty($data['duration_minutes'])
                ? $start->copy()->addMinutes((int) $data['duration_minutes'])
                : (! empty($data['ends_at']) ? Carbon::parse($data['ends_at'])->utc() : null);
            if (! $end || $end->lte($start)) {
                abort(response()->json(['message' => 'Indiquez une date de fin ou une durée valide.',
                    'errors' => ['ends_at' => ['Date de fin ou durée requise (postérieure au début).']]], 422));
            }
            $data['starts_at'] = $start;
            $data['ends_at'] = $end;
        } else {
            $data['starts_at'] = null;
            $data['ends_at'] = null;
        }
        unset($data['duration_minutes']);

        if (! empty($data['passphrase'])) {
            $data['passphrase'] = Crypto::encrypt($data['passphrase']);
        } else {
            unset($data['passphrase']);
        }
        if ($data['security'] === 'open') {
            $data['passphrase'] = null;
        }

        return $data;
    }

    /** Données du QR code de connexion (clé déchiffrée : opérateurs et administrateurs, consultation journalisée). */
    public function qr(WifiNetwork $network)
    {
        Jobs::audit('wifi.qr', $network->ssid);

        return response()->json([
            'name' => $network->name,
            'ssid' => $network->ssid,
            'security' => $network->security,
            'passphrase' => $network->security === 'open' || ! $network->passphrase ? null : Crypto::decrypt($network->passphrase),
            'hidden' => (bool) $network->hide_ssid,
            'vlan' => $network->vlan_vid,
            'ends_at' => $network->is_temporary ? $network->ends_at?->toIso8601String() : null,
        ]);
    }

    public function store(Request $request)
    {
        $data = $this->validated($request);
        $network = WifiNetwork::create($data + ['state' => 'draft']);
        $network->remote_name = 'nm-'.$network->id.'-'.Str::limit(Str::slug($network->name), 40, '');

        if ($network->is_temporary && $network->starts_at->isFuture()) {
            $network->state = 'scheduled';
            $network->save();
            Jobs::audit('wifi.schedule', $network->ssid, ['starts_at' => $network->starts_at, 'ends_at' => $network->ends_at]);

            return back()->with('success', "SSID « {$network->ssid} » programmé.");
        }

        $network->state = 'activating';
        $network->save();
        Jobs::dispatch('wifi_apply', $network->controller, ['network_id' => $network->id, 'action' => 'upsert']);

        return back()->with('success', "Création du SSID « {$network->ssid} » en cours.");
    }

    public function update(Request $request, WifiNetwork $network)
    {
        $siblings = self::siblings($network);  // avant modification (SSID / VLAN d'origine)
        $data = $this->validated($request, $network);
        $network->update($data);
        // mêmes réglages sur les autres configurations du réseau (bandes 2,4 / 5 GHz), nom de configuration conservé
        foreach ($siblings as $s) {
            $s->update(collect($data)->except(['name', 'controller_device_id'])->all()
                + ['state' => $network->is_temporary && $network->starts_at?->isFuture() ? 'scheduled' : 'activating']);
            if ($s->state === 'activating') {
                Jobs::dispatch('wifi_apply', $s->controller, ['network_id' => $s->id, 'action' => 'upsert']);
            }
        }

        if ($network->is_temporary && $network->starts_at?->isFuture()) {
            $network->update(['state' => 'scheduled']);
        } else {
            $network->update(['state' => 'activating']);
            Jobs::dispatch('wifi_apply', $network->controller, ['network_id' => $network->id, 'action' => 'upsert']);
        }

        return back()->with('success', 'Réseau wifi mis à jour.');
    }

    public function destroy(WifiNetwork $network)
    {
        foreach (self::siblings($network) as $s) {  // toutes les configurations du réseau
            $this->destroyOne($s);
        }
        $this->destroyOne($network);

        return back()->with('success', "Suppression du SSID « {$network->ssid} » en cours.");
    }

    private function destroyOne(WifiNetwork $network): void
    {
        if (in_array($network->state, ['draft', 'scheduled', 'expired'], true) || ! $network->controller) {
            Jobs::audit('wifi.delete', $network->ssid);
            $network->delete();

            return;
        }

        $network->update(['state' => 'deleting']);
        Jobs::dispatch('wifi_apply', $network->controller, ['network_id' => $network->id, 'action' => 'delete', 'remove' => true]);
    }
}
