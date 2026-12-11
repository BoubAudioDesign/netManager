<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /**
     * Contrôle de liaison : compteurs de référence d'une fenêtre d'observation et anomalie relevée
     * (no_rx : rien reçu de l'appareil alors que le port émet ; no_tx : l'inverse). Voir linkcheck.py.
     */
    public function up(): void
    {
        Schema::table('interfaces', function (Blueprint $t) {
            $t->unsignedBigInteger('link_base_rx')->nullable()->after('tx_bps');
            $t->unsignedBigInteger('link_base_tx')->nullable()->after('link_base_rx');
            $t->timestamp('link_base_at')->nullable()->after('link_base_tx');
            $t->string('link_issue', 8)->nullable()->after('link_base_at');
            $t->timestamp('link_issue_since')->nullable()->after('link_issue');
        });
    }

    public function down(): void
    {
        Schema::table('interfaces', fn (Blueprint $t) => $t->dropColumn(['link_base_rx', 'link_base_tx', 'link_base_at', 'link_issue', 'link_issue_since']));
    }
};
