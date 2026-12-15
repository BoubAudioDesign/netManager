<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    // page publique : afficher le nom et l'IP des clients branchés sur un port (désactivé par défaut)
    public function up(): void
    {
        Schema::table('dashboards', function (Blueprint $table) {
            $table->boolean('show_clients')->default(false)->after('shared');
        });
    }

    public function down(): void
    {
        Schema::table('dashboards', function (Blueprint $table) {
            $table->dropColumn('show_clients');
        });
    }
};
