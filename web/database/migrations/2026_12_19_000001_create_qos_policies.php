<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    // bande passante (décision 0013) : une politique par cible (client, groupe, VLAN, interface) et par routeur,
    // rendue en file simple « nm-qos-<id> » sur le routeur. Débits en bit/s, null = sans limite.
    public function up(): void
    {
        Schema::create('qos_policies', function (Blueprint $t) {
            $t->id();
            $t->foreignId('device_id')->constrained('devices')->cascadeOnDelete();
            $t->string('target_type', 16);          // client | group | vlan | interface
            $t->string('target_ref', 64);           // MAC du client, id du groupe, id du VLAN, nom de l'interface
            $t->unsignedBigInteger('max_down')->nullable();
            $t->unsignedBigInteger('max_up')->nullable();
            $t->string('priority', 8)->default('normal'); // high | normal | low
            $t->boolean('enabled')->default(true);
            $t->string('comment', 120)->nullable();
            $t->json('applied_targets')->nullable(); // cibles envoyées au routeur à la dernière application
            $t->timestamp('applied_at')->nullable();
            $t->timestamps();
            $t->unique(['device_id', 'target_type', 'target_ref']);
        });

        // capacité de la liaison Internet du routeur (file parente) : nécessaire pour que la priorité agisse
        Schema::table('devices', function (Blueprint $t) {
            $t->unsignedBigInteger('qos_down')->nullable()->after('firewall_synced_at');
            $t->unsignedBigInteger('qos_up')->nullable()->after('qos_down');
        });
    }

    public function down(): void
    {
        Schema::table('devices', function (Blueprint $t) {
            $t->dropColumn(['qos_down', 'qos_up']);
        });
        Schema::dropIfExists('qos_policies');
    }
};
