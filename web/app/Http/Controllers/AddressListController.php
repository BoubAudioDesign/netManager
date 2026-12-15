<?php

namespace App\Http\Controllers;

use App\Models\AddressList;
use App\Models\Device;
use App\Models\FirewallRule;
use App\Models\NatRule;
use App\Support\Jobs;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\ValidationException;

/**
 * Listes d'adresses d'un routeur (onglet « Listes d'adresses » de la page Pare-feu), utilisées par les règles de NAT
 * et de filtrage.
 * Une liste gérée l'est entièrement (toutes ses entrées statiques) ; appliquée avec le pare-feu. Une liste lue sur le
 * routeur peut être reprise ; ne plus gérer une liste la laisse telle quelle sur le routeur. Le nom d'une liste gérée
 * est fixe (le renommer créerait une autre liste sur le routeur, et les règles qui la citent ne suivraient pas).
 */
class AddressListController extends Controller
{
    private const NAME_RE = '/^[\w.\-]+$/u';
    private const HOST_RE = '/^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$/i';

    private function touch(Device $device): void
    {
        $device->forceFill(['firewall_changed_at' => now()])->save();
    }

    /** Entrées validées : adresse IP, réseau, plage ou nom DNS ; sans doublon. */
    private function entries(Request $request): array
    {
        $data = $request->validate([
            'entries' => ['present', 'array', 'max:2000'],
            'entries.*.address' => ['required', 'string', 'max:255'],
            'entries.*.comment' => ['nullable', 'string', 'max:120'],
            'entries.*.enabled' => ['boolean'],
        ]);
        $out = [];
        $seen = [];
        $errors = [];
        foreach ($data['entries'] as $i => $e) {
            $addr = trim($e['address']);
            if (! preg_match(FirewallController::ADDRESS_RE, $addr) && ! preg_match(self::HOST_RE, $addr)) {
                $errors["entries.{$i}.address"] = "« {$addr} » : adresse IP, réseau (CIDR), plage ou nom DNS attendu.";
                continue;
            }
            $key = strtolower(preg_replace('#/32$#', '', $addr));
            if (isset($seen[$key])) {
                $errors["entries.{$i}.address"] = "« {$addr} » est en double.";
                continue;
            }
            $seen[$key] = true;
            $out[] = ['address' => $addr, 'comment' => trim((string) ($e['comment'] ?? '')), 'enabled' => (bool) ($e['enabled'] ?? true)];
        }
        if ($errors) {
            throw ValidationException::withMessages($errors);
        }

        return $out;
    }

    public function store(Request $request, Device $device)
    {
        abort_unless($device->facts['firewall'] ?? false, 422, 'Listes d\'adresses non prises en charge pour cet équipement.');
        $data = $request->validate([
            'name' => ['required', 'string', 'max:64', 'regex:'.self::NAME_RE, 'not_regex:/^nm-/i'],
            'description' => ['nullable', 'string', 'max:255'],
        ], ['name.not_regex' => 'Les noms « nm-… » sont réservés à netManager.']);
        if (AddressList::where('device_id', $device->id)->where('name', $data['name'])->exists()) {
            throw ValidationException::withMessages(['name' => 'Cette liste est déjà gérée sur ce routeur.']);
        }
        $onRouter = $this->routerLists($device)[$data['name']] ?? null;
        abort_if($onRouter !== null, 422, "La liste « {$data['name']} » existe déjà sur le routeur : la reprendre plutôt que la recréer.");
        $entries = $this->entries($request);
        $list = AddressList::create($data + ['device_id' => $device->id, 'entries' => $entries]);
        $this->touch($device);
        Jobs::audit('address_list.create', $device->name, ['list' => $list->name, 'entries' => count($entries)]);

        return back()->with('success', "Liste « {$list->name} » créée (à appliquer sur le routeur).");
    }

    public function update(Request $request, AddressList $list)
    {
        $data = $request->validate(['description' => ['nullable', 'string', 'max:255']]);
        $entries = $this->entries($request);
        $list->update($data + ['entries' => $entries]);
        $this->touch($list->device);
        Jobs::audit('address_list.update', $list->device->name, ['list' => $list->name, 'entries' => count($entries)]);

        return back()->with('success', "Liste « {$list->name} » enregistrée (à appliquer sur le routeur).");
    }

    /** Ne plus gérer la liste : elle reste telle quelle sur le routeur. */
    public function destroy(AddressList $list)
    {
        Jobs::audit('address_list.release', $list->device->name, ['list' => $list->name]);
        $list->delete();

        return back()->with('success', "Liste « {$list->name} » n'est plus gérée par netManager (inchangée sur le routeur).");
    }

    /** Reprise d'une liste lue sur le routeur : ses entrées statiques deviennent celles de netManager. */
    public function adopt(Request $request, Device $device)
    {
        abort_unless($device->facts['firewall'] ?? false, 422, 'Listes d\'adresses non prises en charge pour cet équipement.');
        $name = $request->validate(['name' => ['required', 'string', 'max:64']])['name'];
        abort_if(str_starts_with(strtolower($name), 'nm-'), 422, 'Liste réservée à netManager.');
        $onRouter = $this->routerLists($device)[$name] ?? null;
        abort_unless($onRouter !== null, 422, "Liste « {$name} » introuvable dans la dernière lecture du routeur.");
        abort_if(($onRouter['total'] ?? 0) > count($onRouter['entries'] ?? []), 422, 'Liste trop volumineuse pour être reprise.');
        if (AddressList::where('device_id', $device->id)->where('name', $name)->exists()) {
            return back()->with('success', 'Liste déjà gérée.');
        }
        $entries = collect($onRouter['entries'] ?? [])->reject(fn ($e) => $e['dynamic'] ?? false)
            ->map(fn ($e) => ['address' => $e['address'], 'comment' => (string) ($e['comment'] ?? ''), 'enabled' => ! ($e['disabled'] ?? false)])
            ->values()->all();
        AddressList::create(['device_id' => $device->id, 'name' => $name, 'entries' => $entries]);
        Jobs::audit('address_list.adopt', $device->name, ['list' => $name, 'entries' => count($entries)]);

        return back()->with('success', "Liste « {$name} » reprise : ".count($entries).' entrée(s) gérée(s) par netManager.');
    }

    /** Listes lues sur le routeur (dernière lecture). */
    private function routerLists(Device $device): array
    {
        $data = json_decode(DB::table('firewall_snapshots')->where('device_id', $device->id)->value('data') ?? '[]', true);

        return $data['address_list_entries'] ?? [];
    }

    /** Règles netManager (NAT et filtrage) qui citent une liste : {nom: nombre}, affiché à côté de la liste. */
    public static function usage(int $deviceId): array
    {
        $names = NatRule::where('device_id', $deviceId)->whereNotNull('src_address_list')->pluck('src_address_list')->all();
        foreach (FirewallRule::where('device_id', $deviceId)->where(fn ($q) => $q->where('src_type', 'list')->orWhere('dst_type', 'list'))
            ->get(['src_type', 'src_value', 'dst_type', 'dst_value']) as $r) {
            foreach (['src', 'dst'] as $s) {
                if ($r->{"{$s}_type"} === 'list') {
                    $names[] = $r->{"{$s}_value"};
                }
            }
        }

        return array_count_values($names);
    }
}
