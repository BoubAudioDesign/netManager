<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /**
     * Routeur isolé (NAT, réseau distinct) : l'équipement est suivi, mais ce qui est derrière lui (voisins côté réseau
     * local, VLAN, couche 3, wifi, clients) n'est pas mêlé au reste du réseau. Étape avant les zones de routage.
     */
    public function up(): void
    {
        Schema::table('devices', function (Blueprint $t) {
            $t->boolean('isolated')->default(false)->after('is_seed');
        });
    }

    public function down(): void
    {
        Schema::table('devices', function (Blueprint $t) {
            $t->dropColumn('isolated');
        });
    }
};
