<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /** Image de la couche 3 du VLAN lue sur le routeur maître (interface, passerelle, DHCP, DNS). */
    public function up(): void
    {
        Schema::table('vlans', function (Blueprint $t) {
            $t->json('l3')->nullable()->after('propagate');
            $t->foreignId('l3_device_id')->nullable()->after('l3')->constrained('devices')->nullOnDelete();
        });
    }

    public function down(): void
    {
        Schema::table('vlans', function (Blueprint $t) {
            $t->dropConstrainedForeignId('l3_device_id');
            $t->dropColumn('l3');
        });
    }
};
