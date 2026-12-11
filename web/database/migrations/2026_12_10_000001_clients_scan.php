<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /** Résultat de la dernière analyse d'un client (tâche client_scan : ports, services, système probable). */
    public function up(): void
    {
        Schema::table('clients', function (Blueprint $t) {
            $t->json('scan')->nullable()->after('online');
            $t->timestamp('scanned_at')->nullable()->after('scan');
        });
    }

    public function down(): void
    {
        Schema::table('clients', fn (Blueprint $t) => $t->dropColumn(['scan', 'scanned_at']));
    }
};
