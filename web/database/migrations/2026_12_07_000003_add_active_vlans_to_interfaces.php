<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::table('interfaces', function (Blueprint $t) {
            // VLAN attribués aux sessions MAC-auth du port, lus sur l'équipement (NULL : inconnu)
            $t->json('active_vlans')->nullable()->after('mac_auth');
        });
    }

    public function down(): void
    {
        Schema::table('interfaces', function (Blueprint $t) {
            $t->dropColumn('active_vlans');
        });
    }
};
