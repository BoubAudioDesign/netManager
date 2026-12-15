<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    // couleurs des graphiques, jauges et faces avant choisies par l'utilisateur : {clé: "#rrggbb"} (null = couleurs du thème)
    public function up(): void
    {
        Schema::table('users', function (Blueprint $table) {
            $table->json('chart_colors')->nullable()->after('dashboard_layout');
        });
    }

    public function down(): void
    {
        Schema::table('users', function (Blueprint $table) {
            $table->dropColumn('chart_colors');
        });
    }
};
