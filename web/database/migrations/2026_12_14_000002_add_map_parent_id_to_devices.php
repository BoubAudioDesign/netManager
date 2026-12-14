<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /**
     * Position de la carte relative à l'équipement amont : avec map_parent_id, map_x / map_y sont le décalage
     * choisi à la main par rapport à cet équipement (l'équipement le suit quand on le déplace). Sans
     * map_parent_id, map_x / map_y sont absolus (équipement racine) ; vides : placement automatique.
     */
    public function up(): void
    {
        Schema::table('devices', function (Blueprint $t) {
            $t->foreignId('map_parent_id')->nullable()->after('map_y')->constrained('devices')->nullOnDelete();
        });
    }

    public function down(): void
    {
        Schema::table('devices', function (Blueprint $t) {
            $t->dropConstrainedForeignId('map_parent_id');
        });
    }
};
