<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    // acquittement d'un équipement hors ligne (ex. équipement temporaire débranché) : il ne compte plus comme défaut
    // dans la synthèse. offline_ack_seen_at garde last_seen_at au moment de l'acquittement : dès que l'équipement
    // est revu (last_seen_at change), l'acquittement ne vaut plus et une nouvelle panne sera signalée.
    public function up(): void
    {
        Schema::table('devices', function (Blueprint $table) {
            $table->timestamp('offline_ack_at')->nullable()->after('last_seen_at');
            $table->timestamp('offline_ack_seen_at')->nullable()->after('offline_ack_at');
            $table->string('offline_ack_by')->nullable()->after('offline_ack_seen_at');
        });
    }

    public function down(): void
    {
        Schema::table('devices', function (Blueprint $table) {
            $table->dropColumn(['offline_ack_at', 'offline_ack_seen_at', 'offline_ack_by']);
        });
    }
};
