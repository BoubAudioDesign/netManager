<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        // joignabilité (ping) : hors ligne → plus de collecte ni de sondage, seuls les changements d'état sont journalisés
        Schema::table('devices', function (Blueprint $t) {
            $t->boolean('reachable')->nullable()->after('status');
            $t->timestamp('reachable_changed_at')->nullable()->after('reachable');
        });
    }

    public function down(): void
    {
        Schema::table('devices', function (Blueprint $t) {
            $t->dropColumn(['reachable', 'reachable_changed_at']);
        });
    }
};
