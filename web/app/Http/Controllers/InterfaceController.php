<?php

namespace App\Http\Controllers;

use App\Models\Device;
use App\Models\NetInterface;
use App\Support\Jobs;
use App\Support\PortName;
use App\Support\PortOps;
use Illuminate\Http\Request;

class InterfaceController extends Controller
{
    /**
     * Ports trunk de tous les équipements gérés : source proposée pour cloner une configuration de trunk
     * (VLAN natif et VLAN taggés) sur un autre port. `permit` : liste « port trunk permit vlan » (Comware),
     * où le PVID figure parmi les VLAN quand il est autorisé.
     */
    public function trunks()
    {
        return NetInterface::query()
            ->join('devices', 'devices.id', '=', 'interfaces.device_id')
            ->where('devices.adoption_state', 'managed')
            ->where('devices.isolated', false) // routeur isolé : ses VLAN sont ceux d'un autre réseau
            ->where('interfaces.physical', true)
            ->where('interfaces.mode', 'trunk')
            ->orderBy('devices.name')->orderBy('interfaces.position')
            ->get(['interfaces.*', 'devices.name as device_name', 'devices.facts as device_facts'])
            ->map(fn ($i) => [
                'id' => $i->id,
                'device_id' => $i->device_id,
                'device' => $i->device_name,
                'name' => $i->name,
                'number' => PortName::number($i->name, $i->default_name),
                'neighbor' => $i->neighbor_name,
                'pvid' => $i->pvid,
                'tagged_vlans' => $i->tagged_vlans ?? [],
                'permit' => (bool) (json_decode((string) $i->device_facts, true)['trunk_permit_list'] ?? false),
            ]);
    }

    public function update(Request $request, Device $device, NetInterface $interface)
    {
        $data = $request->validate([
            'description' => ['sometimes', 'nullable', 'string', 'max:64'],
            'admin_up' => ['sometimes', 'boolean'],
            'mac_auth' => ['sometimes', 'boolean'],
            'mac_auth_multi_vlan' => ['sometimes', 'boolean'],
            'mode' => ['nullable', 'in:access,trunk'],
            'pvid' => ['nullable', 'integer', 'between:1,4094'],
            'tagged_vlans' => ['array'],
            'tagged_vlans.*' => ['integer', 'between:1,4094'],
            'poe_mode' => ['nullable', 'in:auto-on,forced-on,off'],
            'poe_priority' => ['nullable', 'in:low,high,critical'],
            'poe_max_w' => ['nullable', 'numeric', 'between:0.1,100'],
            'force' => ['boolean'],
            'dry_run' => ['boolean'],
        ]);

        $ops = PortOps::fromForm($interface, $data);
        if (! $ops) {
            return response()->json(['message' => 'Aucune modification à appliquer.'], 422);
        }

        $job = Jobs::dispatch('apply', $device, ['ops' => $ops, 'dry_run' => (bool) ($data['dry_run'] ?? true)]);

        return response()->json(['job' => $job]);
    }

    /**
     * Modification groupée : les champs fournis s'appliquent à tous les ports sélectionnés, les champs absents
     * ne sont pas modifiés. Une seule tâche ; en cas d'erreur, tout est annulé.
     */
    public function bulk(Request $request, Device $device)
    {
        $data = $request->validate([
            'interfaces' => ['required', 'array', 'min:1'],
            'interfaces.*' => ['integer'],
            'descriptions' => ['array'],                       // nom par port (id => nom), compteur calculé à l'écran
            'descriptions.*' => ['nullable', 'string', 'max:64'],
            'admin_up' => ['sometimes', 'boolean'],
            'mac_auth' => ['sometimes', 'boolean'],
            'mac_auth_multi_vlan' => ['sometimes', 'boolean'],
            'mode' => ['nullable', 'in:access,trunk'],
            'pvid' => ['nullable', 'required_with:mode', 'integer', 'between:1,4094'],
            'tagged_vlans' => ['array'],
            'tagged_vlans.*' => ['integer', 'between:1,4094'],
            'poe_mode' => ['nullable', 'in:auto-on,forced-on,off'],
            'poe_priority' => ['nullable', 'in:low,high,critical'],
            'poe_max_w' => ['nullable', 'numeric', 'between:0.1,100'],
            'force' => ['boolean'],
            'dry_run' => ['boolean'],
        ]);

        $form = collect($data)->except(['interfaces', 'dry_run', 'descriptions'])->all();
        $names = $data['descriptions'] ?? [];
        if (empty($form['mode'])) {
            unset($form['mode'], $form['pvid'], $form['tagged_vlans']);
        }
        if (! ($device->facts['mac_auth_supported'] ?? false)) {
            unset($form['mac_auth'], $form['mac_auth_multi_vlan']);
        }

        $ops = [];
        $skipped = [];
        $ports = $device->interfaces()->whereIn('id', $data['interfaces'])->where('physical', true)->orderBy('position')->get();
        foreach ($ports as $if) {
            $f = $form;
            if (array_key_exists($if->id, $names)) {
                $f['description'] = (string) $names[$if->id];
            }
            // l'authentification MAC ne s'active que sur un port d'accès (actuel ou demandé)
            $access = ($f['mode'] ?? $if->mode) === 'access';
            if (! empty($f['mac_auth']) && ! $access) {
                unset($f['mac_auth'], $f['mac_auth_multi_vlan']);
                $skipped[] = $if->name;
            }
            array_push($ops, ...PortOps::fromForm($if, $f));
        }
        if (! $ops) {
            return response()->json(['message' => 'Aucune modification à appliquer : les ports sont déjà dans cet état.'], 422);
        }

        $job = Jobs::dispatch('apply', $device, ['ops' => $ops, 'dry_run' => (bool) ($data['dry_run'] ?? true)]);

        return response()->json(['job' => $job, 'skipped' => $skipped]);
    }

    /** Options PoE globales de l'équipement (décrites par le plug-in dans facts.poe.options). */
    public function poeGlobal(Request $request, Device $device)
    {
        $options = collect($device->facts['poe']['options'] ?? []);
        abort_if($options->isEmpty(), 422, 'Options PoE globales non disponibles pour cet équipement.');

        $data = $request->validate([
            'settings' => ['array'],
            'enable_all' => ['boolean'],
            'disable_all' => ['boolean'],
            'dry_run' => ['boolean'],
        ]);
        $settings = [];
        foreach ($options as $opt) {
            if (! array_key_exists($opt['key'], $data['settings'] ?? [])) {
                continue;
            }
            $value = $data['settings'][$opt['key']];
            $settings[$opt['key']] = $opt['type'] === 'int' ? (int) $value : (bool) $value;
        }

        $job = Jobs::dispatch('apply', $device, [
            'ops' => [['op' => 'poe.global', 'settings' => $settings,
                'enable_all' => (bool) ($data['enable_all'] ?? false), 'disable_all' => (bool) ($data['disable_all'] ?? false)]],
            'dry_run' => (bool) ($data['dry_run'] ?? true),
        ]);

        return response()->json(['job' => $job]);
    }

    /** Redémarre le port (désactivation puis réactivation) : le device se reconnecte et se ré-authentifie. */
    public function bounce(Device $device, NetInterface $interface)
    {
        abort_unless($interface->physical, 422, 'Seul un port physique peut être redémarré.');
        abort_if($interface->is_uplink && ! $interface->mac_auth, 422,
            "« {$interface->name} » est un port montant : le redémarrer couperait les équipements situés derrière.");
        $job = Jobs::dispatch('port_bounce', $device, ['interface' => $interface->name, 'seconds' => 5]);

        return response()->json(['job' => $job]);
    }

    public function poeCycle(Device $device, NetInterface $interface)
    {
        abort_unless($interface->poe_supported, 422, 'PoE non disponible sur ce port.');
        $job = Jobs::dispatch('apply', $device, [
            'ops' => [['op' => 'poe.cycle', 'interface' => $interface->name, 'duration' => 5]],
            'dry_run' => false,
        ]);

        return response()->json(['job' => $job]);
    }
}
