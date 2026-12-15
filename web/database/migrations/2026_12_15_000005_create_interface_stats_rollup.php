<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    // historique agrégé du trafic (engine/netmanager_engine/stats.py) : tranches de 5 min, 1 h et 1 jour
    public function up(): void
    {
        Schema::create('interface_stats_rollup', function (Blueprint $t) {
            $t->foreignId('interface_id')->constrained('interfaces')->cascadeOnDelete();
            $t->unsignedMediumInteger('res');          // largeur de la tranche en secondes : 300, 3600, 86400
            $t->unsignedInteger('t');                  // début de la tranche, secondes Unix (UTC)
            $t->unsignedBigInteger('rx_avg');
            $t->unsignedBigInteger('tx_avg');
            $t->unsignedBigInteger('rx_max');
            $t->unsignedBigInteger('tx_max');
            $t->unsignedSmallInteger('samples');       // points bruts agrégés
            $t->primary(['interface_id', 'res', 't']);
            $t->index(['res', 't']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('interface_stats_rollup');
    }
};
