<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /**
     * Nom d'usine d'un port dont l'interface peut être renommée (MikroTik : default-name, ex. ether8 pour
     * « ether8-SW-MAIN ») : numéro affiché, nom choisi retrouvé, renommage suivi sans perdre l'historique.
     */
    public function up(): void
    {
        Schema::table('interfaces', function (Blueprint $t) {
            $t->string('default_name', 64)->nullable()->after('name');
        });
    }

    public function down(): void
    {
        Schema::table('interfaces', function (Blueprint $t) {
            $t->dropColumn('default_name');
        });
    }
};
