<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::table('interfaces', function (Blueprint $t) {
            // plusieurs devices authentifiés sur le port, chacun dans son VLAN (VLAN par MAC)
            $t->boolean('mac_auth_multi_vlan')->default(false)->after('mac_auth');
        });
    }

    public function down(): void
    {
        Schema::table('interfaces', function (Blueprint $t) {
            $t->dropColumn('mac_auth_multi_vlan');
        });
    }
};
