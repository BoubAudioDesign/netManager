<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /** Bail DHCP du client relevé sur le routeur (classe annoncée, identifiant, bail statique, expiration). */
    public function up(): void
    {
        Schema::table('clients', function (Blueprint $t) {
            $t->json('dhcp')->nullable()->after('scanned_at');
        });
    }

    public function down(): void
    {
        Schema::table('clients', fn (Blueprint $t) => $t->dropColumn('dhcp'));
    }
};
