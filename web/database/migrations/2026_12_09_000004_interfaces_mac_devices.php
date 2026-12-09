<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /** Équipements adoptés dont les adresses MAC sont apprises sur le port (liaison déduite sans LLDP). */
    public function up(): void
    {
        Schema::table('interfaces', function (Blueprint $t) {
            $t->json('mac_devices')->nullable()->after('neighbor_name');
        });
    }

    public function down(): void
    {
        Schema::table('interfaces', fn (Blueprint $t) => $t->dropColumn('mac_devices'));
    }
};
