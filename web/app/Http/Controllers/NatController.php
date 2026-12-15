<?php

namespace App\Http\Controllers;

use App\Models\Device;
use App\Models\NatRule;
use App\Support\Jobs;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\ValidationException;

/**
 * NAT des routeurs (onglet « NAT » de la page Pare-feu) : redirections de port (dst-nat, redirect) et NAT source
 * (masquerade, src-nat). Les règles sont enregistrées dans netManager puis appliquées avec le pare-feu (même
 * prévisualisation, même sauvegarde préalable « /ip firewall »). Une règle manuelle lue sur le routeur peut être
 * reprise : elle est alors modifiée en place à la prochaine application, sans doublon.
 */
class NatController extends Controller
{
    private const TO_ADDRESS_RE = '/^\d{1,3}(\.\d{1,3}){3}(-\d{1,3}(\.\d{1,3}){3})?$/';
    private const TO_PORTS_RE = '/^\d{1,5}(-\d{1,5})?$/';
    private const NAME_RE = '/^[\w.\-]+$/u';

    private function guardDevice(Device $device): void
    {
        abort_unless($device->facts['firewall'] ?? false, 422, 'NAT non pris en charge pour cet équipement.');
    }

    private function guardLocked(NatRule $rule): void
    {
        abort_if($rule->locked, 423, 'Règle verrouillée : la déverrouiller d\'abord (administrateur).');
    }

    private function touch(Device $device): void
    {
        $device->forceFill(['firewall_changed_at' => now()])->save();
    }

    private function ruleData(Request $request): array
    {
        $name = ['nullable', 'string', 'max:64', 'regex:'.self::NAME_RE];
        $data = $request->validate([
            'enabled' => ['boolean'],
            'action' => ['required', 'in:'.implode(',', array_keys(NatRule::ACTIONS))],
            'in_interface' => $name, 'in_interface_list' => $name,
            'out_interface' => $name, 'out_interface_list' => $name,
            'src_address' => ['nullable', 'string', 'max:64'],
            'src_address_list' => $name,
            'dst_address' => ['nullable', 'string', 'max:64'],
            'protocol' => ['required', 'in:any,tcp,udp,tcp-udp'],
            'dst_port' => ['nullable', 'string', 'max:255'],
            'to_addresses' => ['nullable', 'string', 'max:64'],
            'to_ports' => ['nullable', 'string', 'max:32'],
            'comment' => ['nullable', 'string', 'max:120'],
        ]);
        // champs absents de la requête : vides
        $data += array_fill_keys(['in_interface', 'in_interface_list', 'out_interface', 'out_interface_list', 'src_address',
            'src_address_list', 'dst_address', 'dst_port', 'to_addresses', 'to_ports', 'comment'], null);
        $data['enabled'] = (bool) ($data['enabled'] ?? true);
        foreach ($data as $k => $v) {
            if (is_string($v)) {
                $data[$k] = trim($v) === '' ? null : trim($v);
            }
        }
        $chain = NatRule::ACTIONS[$data['action']];
        // prerouting (dstnat) : pas d'interface de sortie ; postrouting (srcnat) : pas d'interface d'entrée
        if ($chain === 'dstnat') {
            $data['out_interface'] = $data['out_interface_list'] = null;
        } else {
            $data['in_interface'] = $data['in_interface_list'] = null;
        }
        if (in_array($data['action'], ['redirect', 'masquerade'], true)) {
            $data['to_addresses'] = null;
        }
        if ($data['action'] === 'masquerade') {
            $data['to_ports'] = null;
        }
        $errors = [];
        foreach (['in', 'out'] as $s) {
            if ($data["{$s}_interface"] && $data["{$s}_interface_list"]) {
                $errors["{$s}_interface"] = 'Une interface ou une liste d\'interfaces, pas les deux.';
            }
        }
        foreach (['src_address', 'dst_address'] as $k) {
            if ($data[$k] && ! preg_match(FirewallController::ADDRESS_RE, $data[$k])) {
                $errors[$k] = 'Adresse IP, réseau (CIDR) ou plage attendu.';
            }
        }
        if ($data['src_address'] && $data['src_address_list']) {
            $errors['src_address'] = 'Une adresse ou une liste d\'adresses, pas les deux.';
        }
        if ($data['to_addresses'] && ! preg_match(self::TO_ADDRESS_RE, $data['to_addresses'])) {
            $errors['to_addresses'] = 'Adresse IP ou plage (10.0.0.10-10.0.0.20) attendue.';
        }
        if ($data['dst_port'] !== null) {
            $data['dst_port'] = str_replace(' ', '', $data['dst_port']);
            if (! preg_match(FirewallController::PORTS_RE, $data['dst_port']) || $this->badPorts($data['dst_port'])) {
                $errors['dst_port'] = 'Ports 1 à 65535, séparés par des virgules (ex. 80,443,8000-8100).';
            }
        }
        if ($data['to_ports'] !== null && (! preg_match(self::TO_PORTS_RE, $data['to_ports']) || $this->badPorts($data['to_ports']))) {
            $errors['to_ports'] = 'Un port ou une plage (ex. 8080 ou 8000-8010).';
        }
        if (($data['dst_port'] || $data['to_ports']) && $data['protocol'] === 'any') {
            $errors['protocol'] = 'Un port demande le protocole TCP et/ou UDP.';
        }
        // mêmes garde-fous que le moteur
        if ($chain === 'dstnat' && ! $data['in_interface'] && ! $data['in_interface_list'] && ! $data['dst_address']) {
            $errors['in_interface'] = 'Choisir l\'interface d\'entrée (ex. le WAN) ou une adresse de destination : sinon tout le trafic interne serait redirigé.';
        }
        if (in_array($data['action'], ['dst-nat', 'src-nat'], true) && ! $data['to_addresses']) {
            $errors['to_addresses'] = 'Adresse de traduction obligatoire.';
        }
        if ($data['action'] === 'redirect' && ! $data['to_ports']) {
            $errors['to_ports'] = 'Port du routeur obligatoire.';
        }
        if ($data['action'] === 'masquerade' && ! $data['out_interface'] && ! $data['out_interface_list']) {
            $errors['out_interface'] = 'Choisir l\'interface de sortie (ex. le WAN).';
        }
        if ($data['action'] === 'src-nat' && ! $data['out_interface'] && ! $data['out_interface_list'] && ! $data['src_address'] && ! $data['src_address_list']) {
            $errors['src_address'] = 'Choisir une adresse source ou une interface de sortie.';
        }
        if ($errors) {
            throw ValidationException::withMessages($errors);
        }

        return $data;
    }

    private function badPorts(string $ports): bool
    {
        return collect(preg_split('/[,-]/', $ports))->contains(fn ($p) => (int) $p < 1 || (int) $p > 65535);
    }

    /**
     * Règles reprises placées à leur rang sur le routeur parmi les règles netManager, et non en fin de liste :
     * une règle reprise après les autres garde sa priorité d'origine. Exemple MainGW : « Public NAS », reprise en
     * second, s'était retrouvée après « Internal Web server (Local loop) », qui capte tout le trafic vers l'IP publique.
     *
     * @param  array<string, array>  $snapshot  règles NAT lues sur le routeur (firewall_snapshots.data.nat), avec leur position
     */
    public static function placeAdopted(Device $device, array $snapshot, array $newIds): void
    {
        $rules = NatRule::where('device_id', $device->id)->orderBy('position')->orderBy('id')->get(['id', 'adopted_from']);
        $byOrigin = $rules->whereNotNull('adopted_from')->pluck('id', 'adopted_from');
        // rang sur le routeur : règle déjà gérée (commentaire nm#n<id>) ou règle manuelle reprise (.id d'origine)
        $rank = [];
        foreach (collect($snapshot)->sortBy('position') as $row) {
            $id = preg_match('/^n(\d+)/', (string) ($row['key'] ?? ''), $m) ? (int) $m[1] : ($byOrigin[$row['id'] ?? ''] ?? null);
            if ($id && ! isset($rank[$id])) {
                $rank[$id] = (int) ($row['position'] ?? 0);
            }
        }
        $order = $rules->pluck('id')->reject(fn ($id) => in_array($id, $newIds, true))->values()->all();
        foreach (collect($newIds)->sortBy(fn ($id) => $rank[$id] ?? PHP_INT_MAX) as $id) {
            $at = count($order);
            if (isset($rank[$id])) {
                foreach ($order as $i => $other) {
                    if (isset($rank[$other]) && $rank[$other] > $rank[$id]) {
                        $at = $i;
                        break;
                    }
                }
            }
            array_splice($order, $at, 0, [$id]);
        }
        foreach ($order as $i => $id) {
            NatRule::whereKey($id)->update(['position' => $i + 1]);
        }
    }

    private function nextPosition(Device $device): int
    {
        return (int) NatRule::where('device_id', $device->id)->max('position') + 1;
    }

    public function store(Request $request, Device $device)
    {
        $this->guardDevice($device);
        $data = $this->ruleData($request);
        $rule = NatRule::create($data + ['device_id' => $device->id, 'position' => $this->nextPosition($device)]);
        $this->touch($device);
        Jobs::audit('nat.rule.create', $device->name, ['rule' => $rule->id] + $data);

        return back()->with('success', 'Règle de NAT ajoutée (à appliquer sur le routeur).');
    }

    public function update(Request $request, NatRule $rule)
    {
        $this->guardLocked($rule);
        $data = $this->ruleData($request);
        $rule->update($data);
        $this->touch($rule->device);
        Jobs::audit('nat.rule.update', $rule->device->name, ['rule' => $rule->id] + $data);

        return back()->with('success', 'Règle de NAT modifiée (à appliquer sur le routeur).');
    }

    public function destroy(NatRule $rule)
    {
        $this->guardLocked($rule);
        $device = $rule->device;
        Jobs::audit('nat.rule.delete', $device->name, ['rule' => $rule->id]);
        $rule->delete();
        $this->touch($device);

        return back()->with('success', 'Règle de NAT supprimée (à appliquer sur le routeur).');
    }

    public function toggle(NatRule $rule)
    {
        $this->guardLocked($rule);
        $rule->update(['enabled' => ! $rule->enabled]);
        $this->touch($rule->device);
        Jobs::audit('nat.rule.toggle', $rule->device->name, ['rule' => $rule->id, 'enabled' => $rule->enabled]);

        return back();
    }

    /** Nouvel ordre complet (glisser-déposer). Les règles verrouillées gardent leur rang. */
    public function reorder(Request $request, Device $device)
    {
        $ids = array_map('intval', $request->validate(['ids' => ['required', 'array'], 'ids.*' => ['integer']])['ids']);
        $rules = NatRule::where('device_id', $device->id)->orderBy('position')->orderBy('id')->get()->values();
        abort_unless(collect($ids)->sort()->values()->all() === $rules->pluck('id')->sort()->values()->all(), 422,
            'Liste de règles incomplète : rechargez la page.');
        foreach ($rules as $i => $r) {
            abort_if($r->locked && $ids[$i] !== $r->id, 423, 'Une règle verrouillée ne peut pas être déplacée ni enjambée.');
        }
        if ($ids === $rules->pluck('id')->all()) {
            return back();
        }
        $byId = $rules->keyBy('id');
        DB::transaction(function () use ($ids, $byId) {
            foreach ($ids as $pos => $id) {
                $byId[$id]->update(['position' => $pos + 1]);
            }
        });
        $this->touch($device);
        Jobs::audit('nat.rule.reorder', $device->name, ['ids' => $ids]);

        return back();
    }

    /** Verrouillage (administrateurs). */
    public function lock(Request $request, NatRule $rule)
    {
        $locked = $request->boolean('locked');
        $rule->update(['locked' => $locked, 'locked_by' => $locked ? $request->user()->id : null, 'locked_at' => $locked ? now() : null]);
        Jobs::audit($locked ? 'nat.rule.lock' : 'nat.rule.unlock', $rule->device->name, ['rule' => $rule->id]);

        return back()->with('success', $locked ? 'Règle verrouillée.' : 'Règle déverrouillée.');
    }

    /**
     * Reprise de règles manuelles lues sur le routeur (dernière lecture) : copiées dans netManager avec la
     * référence de la règle en place, modifiée sur place (commentaire nm#n<id>) à la prochaine application.
     */
    public function adopt(Request $request, Device $device)
    {
        $this->guardDevice($device);
        $ids = $request->validate(['ids' => ['required', 'array'], 'ids.*' => ['string', 'max:16']])['ids'];
        $snapshot = DB::table('firewall_snapshots')->where('device_id', $device->id)->value('data');
        $nat = collect(json_decode($snapshot ?? '[]', true)['nat'] ?? [])->keyBy('id');
        $taken = NatRule::where('device_id', $device->id)->whereNotNull('adopted_from')->pluck('adopted_from')->all();
        $created = 0;
        $newIds = [];
        DB::transaction(function () use ($ids, $nat, $taken, $device, &$created, &$newIds) {
            foreach ($ids as $id) {
                $row = $nat->get($id);
                abort_unless($row && ($row['adoptable'] ?? false) && is_array($row['rule'] ?? null), 422,
                    "Règle {$id} : reprise impossible".(isset($row['reason']) ? " ({$row['reason']})" : ' (relire le routeur)').'.');
                if (in_array($id, $taken, true)) {
                    continue;
                }
                $data = collect($row['rule'])->only(['action', 'enabled', 'in_interface', 'in_interface_list', 'out_interface',
                    'out_interface_list', 'src_address', 'src_address_list', 'dst_address', 'protocol', 'dst_port',
                    'to_addresses', 'to_ports', 'comment'])->all();
                abort_unless(isset(NatRule::ACTIONS[$data['action'] ?? '']), 422, "Règle {$id} : action non prise en charge.");
                $rule = NatRule::create($data + ['device_id' => $device->id, 'adopted_from' => $id, 'position' => $this->nextPosition($device)]);
                Jobs::audit('nat.rule.adopt', $device->name, ['rule' => $rule->id, 'router_id' => $id]);
                $newIds[] = $rule->id;
                $created++;
            }
            if ($newIds) {
                self::placeAdopted($device, $nat->all(), $newIds);
            }
        });
        if ($created) {
            $this->touch($device);
        }

        return back()->with('success', $created ? "{$created} règle(s) reprise(s) dans netManager (à appliquer sur le routeur)." : 'Règle(s) déjà reprise(s).');
    }
}
