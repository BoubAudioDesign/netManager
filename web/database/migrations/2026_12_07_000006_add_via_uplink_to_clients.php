<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::table('clients', function (Blueprint $t) {
            // filaire, situé derrière un port montant menant à un équipement non adopté (emplacement approximatif)
            $t->boolean('via_uplink')->default(false)->after('interface_name');
        });
    }

    public function down(): void
    {
        Schema::table('clients', function (Blueprint $t) {
            $t->dropColumn('via_uplink');
        });
    }
};
