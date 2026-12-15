<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    // intervalle de sondage SNMP propre à l'équipement (10 à 300 s ; null = réglage global snmp_poll_interval)
    public function up(): void
    {
        Schema::table('devices', function (Blueprint $t) {
            $t->unsignedSmallInteger('poll_interval')->nullable()->after('snmp_state');
        });
        // le sondage descend au plus à 10 s
        DB::table('settings')->where('key', 'snmp_poll_interval')->whereRaw('CAST(value AS UNSIGNED) < 10')->update(['value' => '10']);
    }

    public function down(): void
    {
        Schema::table('devices', function (Blueprint $t) {
            $t->dropColumn('poll_interval');
        });
    }
};
