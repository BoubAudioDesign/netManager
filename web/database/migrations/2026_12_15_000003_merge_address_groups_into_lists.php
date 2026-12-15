<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /**
     * Fusion des groupes d'adresses netManager (partagés, recopiés sur chaque routeur en « nm-g<id> ») dans les
     * listes d'adresses du routeur (décision 0009). Chaque groupe utilisé par une règle devient une liste gérée du
     * routeur de la règle (même nom, nettoyé), et la règle cite cette liste. Les entrées « nm-g<id> » restées sur
     * les routeurs sont retirées à la prochaine application du pare-feu.
     */
    public function up(): void
    {
        if (Schema::hasTable('firewall_address_groups')) {
            $groups = DB::table('firewall_address_groups')->get()->keyBy('id');
            foreach (DB::table('firewall_rules')->where('src_type', 'group')->orWhere('dst_type', 'group')->get() as $rule) {
                $set = [];
                foreach (['src', 'dst'] as $side) {
                    if ($rule->{"{$side}_type"} !== 'group') {
                        continue;
                    }
                    $group = $groups->get((int) $rule->{"{$side}_value"});
                    if (! $group) {
                        $set += ["{$side}_type" => 'any', "{$side}_value" => null];
                        continue;
                    }
                    $name = substr(preg_replace('/[^\w.\-]+/', '-', $group->name) ?: "groupe{$group->id}", 0, 64);
                    if (str_starts_with(strtolower($name), 'nm-')) {
                        $name = "g-{$name}";
                    }
                    if (! DB::table('address_lists')->where('device_id', $rule->device_id)->where('name', $name)->exists()) {
                        $entries = array_map(fn ($a) => ['address' => $a, 'comment' => '', 'enabled' => true],
                            json_decode($group->addresses ?? '[]', true) ?: []);
                        DB::table('address_lists')->insert(['device_id' => $rule->device_id, 'name' => $name,
                            'description' => $group->description, 'entries' => json_encode($entries),
                            'created_at' => now(), 'updated_at' => now()]);
                    }
                    $set += ["{$side}_type" => 'list', "{$side}_value" => $name];
                }
                DB::table('firewall_rules')->where('id', $rule->id)->update($set);
                DB::table('devices')->where('id', $rule->device_id)->update(['firewall_changed_at' => now()]);
            }
        }
        Schema::dropIfExists('firewall_address_groups');
    }

    public function down(): void
    {
        Schema::create('firewall_address_groups', function (Blueprint $t) {
            $t->id();
            $t->string('name', 64)->unique();
            $t->json('addresses');
            $t->string('description', 255)->nullable();
            $t->timestamps();
        });
    }
};
