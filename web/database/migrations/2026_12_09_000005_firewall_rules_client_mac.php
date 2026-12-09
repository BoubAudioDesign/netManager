<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /** Règle de blocage d'un client (page Clients) : MAC du client bloqué, pour l'afficher et la retirer. */
    public function up(): void
    {
        Schema::table('firewall_rules', function (Blueprint $t) {
            $t->string('client_mac', 17)->nullable()->after('comment')->index();
        });
        // règles de blocage déjà créées : MAC reprise du commentaire « Blocage client X (MAC) »
        foreach (DB::table('firewall_rules')->where('comment', 'like', 'Blocage client %')->get(['id', 'comment']) as $r) {
            if (preg_match('/\(([0-9A-F]{2}(?::[0-9A-F]{2}){5})\)/i', $r->comment, $m)) {
                DB::table('firewall_rules')->where('id', $r->id)->update(['client_mac' => strtoupper($m[1])]);
            }
        }
    }

    public function down(): void
    {
        Schema::table('firewall_rules', fn (Blueprint $t) => $t->dropColumn('client_mac'));
    }
};
