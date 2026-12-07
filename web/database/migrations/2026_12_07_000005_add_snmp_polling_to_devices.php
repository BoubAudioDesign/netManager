<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::table('devices', function (Blueprint $t) {
            // supervision temps réel : null (non configurée) | configured | ok | error
            $t->string('snmp_state', 16)->nullable()->after('last_error');
            $t->string('snmp_error', 500)->nullable()->after('snmp_state');
            $t->timestamp('snmp_polled_at')->nullable()->after('snmp_error');
            // posé par le récepteur de traps : sondage immédiat (précision µs, comparé à l'heure du dernier sondage)
            $t->timestamp('poll_requested_at', 6)->nullable()->after('snmp_polled_at');
        });
    }

    public function down(): void
    {
        Schema::table('devices', function (Blueprint $t) {
            $t->dropColumn(['snmp_state', 'snmp_error', 'snmp_polled_at', 'poll_requested_at']);
        });
    }
};
