<?php

namespace App\Http\Controllers;

use App\Models\Client;
use App\Models\Device;
use App\Models\Endpoint;
use App\Models\NetInterface;
use App\Models\Vlan;
use App\Support\InternetLinks;
use App\Support\Jobs;
use App\Support\Presenter;
use Illuminate\Http\Request;
use Inertia\Inertia;

/**
 * Page Routeur : interfaces, liaisons Internet, adresses IP, routes et baux DHCP du routeur choisi (routeur principal
 * par défaut).
 * Adresses et routes : image lue à la collecte (`facts.ip`, plug-in MikroTik). Le routeur reste maître : une
 * modification est une tâche « apply » ponctuelle (ip.address.set / remove, route.set / remove,
 * dhcp.lease.set / remove, internet.detect.set, internet.link.set), prévisualisée,
 * sans état voulu en base ; la collecte de fin de tâche met l'image à jour.
 */
class RouterController extends Controller
{
    private function routers()
    {
        return Device::where('role', 'router')->where('adoption_state', 'managed')
            ->orderByDesc('is_seed')->orderBy('name')->get();
    }

    public function index(Request $request)
    {
        $routers = $this->routers();
        $reserve = strtoupper((string) $request->query('reserve'));
        $router = $routers->firstWhere('id', (int) $request->query('device'))
            // réservation depuis la fiche d'un client : le routeur qui porte son bail
            ?? ($reserve ? $routers->first(fn (Device $d) => in_array($reserve, array_column($d->facts['ip']['leases']['items'] ?? [], 'mac'), true)) : null)
            ?? $routers->first()
            ?? Device::where('is_seed', true)->first();

        $ip = $router ? ($router->facts['ip'] ?? null) : null;
        $internet = InternetLinks::of($router);

        return Inertia::render('Router/Index', [
            'routers' => $routers->map(fn ($d) => $d->only('id', 'name', 'host'))->values(),
            'router' => $router ? Presenter::device($router) : null,
            'interfaces' => $router
                ? NetInterface::where('device_id', $router->id)->orderBy('position')->get()
                    ->map(fn ($i) => Presenter::iface($i) + ['internet' => $internet[$i->name] ?? null])
                : [],
            'addresses' => $ip['addresses'] ?? null,
            'routes' => $ip['routes'] ?? null,
            'leases' => $ip['leases'] ?? null,
            // liaisons Internet : liste WAN et détection automatique (null : pas encore lues)
            'internet' => $router ? ($router->facts['internet'] ?? null) : null,
            'dhcpServers' => $ip['dhcp_servers'] ?? [],
            'leaseNames' => $this->leaseNames($ip['leases']['items'] ?? []),
            // réservation demandée depuis la fiche d'un client (?tab=leases&reserve=<MAC>)
            'reserve' => $reserve ?: null,
            // interfaces VLAN routées par ce routeur : leur adresse se gère depuis la page VLAN
            'vlanInterfaces' => $router ? $this->vlanInterfaces($router) : (object) [],
        ]);
    }

    /**
     * Nom des appareils des baux : appareil déclaré (authentification réseau), sinon alias ou nom d'hôte du client.
     *
     * @return array<string, string> MAC → nom
     */
    private function leaseNames(array $leases): array
    {
        $macs = array_values(array_unique(array_filter(array_column($leases, 'mac'))));
        if (! $macs) {
            return [];
        }
        $out = [];
        foreach (Client::whereIn('mac', $macs)->get(['mac', 'alias', 'hostname']) as $c) {
            if ($name = $c->alias ?: $c->hostname) {
                $out[$c->mac] = $name;
            }
        }
        $byNorm = [];
        foreach ($macs as $mac) {
            $byNorm[Endpoint::normalizeMac($mac)] = $mac;
        }
        foreach (Endpoint::whereIn('mac_norm', array_keys($byNorm))->get(['mac_norm', 'name']) as $e) {
            if ($e->name && isset($byNorm[$e->mac_norm])) {
                $out[$byNorm[$e->mac_norm]] = $e->name;
            }
        }

        return $out;
    }

    /** @return array<string, array{id: int, vid: int, name: string, color: ?string}> */
    private function vlanInterfaces(Device $router): array
    {
        $out = [];
        foreach (Vlan::where('l3_device_id', $router->id)->get() as $v) {
            if ($iface = $v->l3['interface'] ?? null) {
                $out[$iface] = ['id' => $v->id, 'vid' => $v->vid, 'name' => $v->name, 'color' => $v->color];
            }
        }

        return $out;
    }

    // ------------------------------------------------------------------ écriture
    private const ID = ['nullable', 'string', 'max:16', 'regex:/^\*[0-9A-Fa-f]+$/'];

    private function ensureManaged(Device $device): void
    {
        abort_unless($device->role === 'router' && isset($device->facts['ip']), 422,
            "Adresses et routes non gérées pour {$device->name} (routeur MikroTik relu requis).");
    }

    private function runOp(Device $device, array $op, array $data)
    {
        $op['force'] = (bool) ($data['force'] ?? false);
        $job = Jobs::dispatch('apply', $device, ['ops' => [$op], 'dry_run' => (bool) ($data['dry_run'] ?? true)]);

        return response()->json(['job' => $job]);
    }

    /** Ajout (sans id) ou modification d'une adresse IP. */
    public function saveAddress(Request $request, Device $device)
    {
        $this->ensureManaged($device);
        $data = $request->validate([
            'id' => self::ID,
            'match' => ['nullable', 'string', 'max:64'],
            'address' => ['required', 'string', 'max:64', 'regex:/^\d{1,3}(\.\d{1,3}){3}\/\d{1,2}$/'],
            'interface' => ['required', 'string', 'max:64'],
            'comment' => ['nullable', 'string', 'max:120'],
            'enabled' => ['boolean'],
            'force' => ['boolean'],
            'dry_run' => ['boolean'],
        ], ['address.regex' => 'Adresse attendue avec son préfixe, ex. 192.168.10.1/24.']);

        return $this->runOp($device, [
            'op' => 'ip.address.set', 'id' => $data['id'] ?? null, 'match' => $data['match'] ?? null,
            'address' => $data['address'], 'interface' => $data['interface'], 'comment' => $data['comment'] ?? '',
            'enabled' => (bool) ($data['enabled'] ?? true),
        ], $data);
    }

    public function removeAddress(Request $request, Device $device)
    {
        $this->ensureManaged($device);
        $data = $request->validate([
            'id' => ['required', ...array_slice(self::ID, 1)],
            'match' => ['required', 'string', 'max:64'],
            'force' => ['boolean'],
            'dry_run' => ['boolean'],
        ]);

        return $this->runOp($device, ['op' => 'ip.address.remove', 'id' => $data['id'], 'match' => $data['match']], $data);
    }

    /** Ajout (sans id) ou modification d'une route statique. */
    public function saveRoute(Request $request, Device $device)
    {
        $this->ensureManaged($device);
        $data = $request->validate([
            'id' => self::ID,
            'match' => ['nullable', 'string', 'max:64'],
            'dst' => ['required', 'string', 'max:64', 'regex:/^\d{1,3}(\.\d{1,3}){3}(\/\d{1,2})?$/'],
            'gateway' => ['required', 'string', 'max:80'],
            'distance' => ['nullable', 'integer', 'between:1,255'],
            'table' => ['nullable', 'string', 'max:64', 'regex:/^[\w.@+\-]+$/'],
            'comment' => ['nullable', 'string', 'max:120'],
            'enabled' => ['boolean'],
            'force' => ['boolean'],
            'dry_run' => ['boolean'],
        ], ['dst.regex' => 'Destination attendue sous la forme 10.20.0.0/16.']);
        $dst = str_contains($data['dst'], '/') ? $data['dst'] : $data['dst'].'/32';

        return $this->runOp($device, [
            'op' => 'route.set', 'id' => $data['id'] ?? null, 'match' => $data['match'] ?? null, 'dst' => $dst,
            'gateway' => trim($data['gateway']), 'distance' => $data['distance'] ?? 1, 'table' => $data['table'] ?? 'main',
            'comment' => $data['comment'] ?? '', 'enabled' => (bool) ($data['enabled'] ?? true),
        ], $data);
    }

    public function removeRoute(Request $request, Device $device)
    {
        $this->ensureManaged($device);
        $data = $request->validate([
            'id' => ['required', ...array_slice(self::ID, 1)],
            'match' => ['required', 'string', 'max:64'],
            'force' => ['boolean'],
            'dry_run' => ['boolean'],
        ]);

        return $this->runOp($device, ['op' => 'route.remove', 'id' => $data['id'], 'match' => $data['match']], $data);
    }

    /** Bail statique : ajout, modification, ou réservation d'un bail dynamique (avec id). */
    public function saveLease(Request $request, Device $device)
    {
        $this->ensureManaged($device);
        $data = $request->validate([
            'id' => self::ID,
            'match' => ['nullable', 'string', 'max:17'],
            'mac' => ['required', 'string', 'regex:/^[0-9A-Fa-f]{2}([:-][0-9A-Fa-f]{2}){5}$/'],
            'address' => ['required', 'ip'],
            'server' => ['nullable', 'string', 'max:64'],
            'comment' => ['nullable', 'string', 'max:120'],
            'enabled' => ['boolean'],
            'force' => ['boolean'],
            'dry_run' => ['boolean'],
        ], ['mac.regex' => 'Adresse MAC attendue, ex. AA:BB:CC:DD:EE:01.']);

        return $this->runOp($device, [
            'op' => 'dhcp.lease.set', 'id' => $data['id'] ?? null, 'match' => $data['match'] ?? null,
            'mac' => strtoupper(str_replace('-', ':', $data['mac'])), 'address' => $data['address'],
            'server' => $data['server'] ?? null, 'comment' => $data['comment'] ?? '', 'enabled' => (bool) ($data['enabled'] ?? true),
        ], $data);
    }

    public function removeLease(Request $request, Device $device)
    {
        $this->ensureManaged($device);
        $data = $request->validate([
            'id' => ['required', ...array_slice(self::ID, 1)],
            'match' => ['required', 'string', 'max:17'],
            'force' => ['boolean'],
            'dry_run' => ['boolean'],
        ]);

        return $this->runOp($device, ['op' => 'dhcp.lease.remove', 'id' => $data['id'], 'match' => $data['match']], $data);
    }

    // ------------------------------------------------------------------ liaisons Internet
    private function ensureInternet(Device $device): void
    {
        abort_unless($device->role === 'router' && isset($device->facts['internet']), 422,
            "Liaisons Internet non gérées pour {$device->name} (routeur MikroTik relu requis).");
    }

    /** Commutateur de la détection automatique (RouterOS `/interface detect-internet`). */
    public function internetDetect(Request $request, Device $device)
    {
        $this->ensureInternet($device);
        $data = $request->validate([
            'enabled' => ['required', 'boolean'],
            'detect_list' => ['nullable', 'string', 'max:64', 'regex:/^[\w.@+\-]+$/'],
            'force' => ['boolean'],
            'dry_run' => ['boolean'],
        ]);

        return $this->runOp($device, [
            'op' => 'internet.detect.set', 'enabled' => (bool) $data['enabled'], 'detect_list' => $data['detect_list'] ?? null,
        ], $data);
    }

    /** Liaison Internet manuelle : interface ajoutée à la liste WAN (ou retirée). */
    public function internetLink(Request $request, Device $device)
    {
        $this->ensureInternet($device);
        $data = $request->validate([
            'interface' => ['required', 'string', 'max:64'],
            'enabled' => ['required', 'boolean'],
            'force' => ['boolean'],
            'dry_run' => ['boolean'],
        ]);

        return $this->runOp($device, [
            'op' => 'internet.link.set', 'interface' => $data['interface'], 'enabled' => (bool) $data['enabled'],
        ], $data);
    }
}
