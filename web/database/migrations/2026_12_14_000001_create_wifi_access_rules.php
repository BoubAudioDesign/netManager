<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /**
     * Image de la liste d'accès wifi des contrôleurs CAPsMAN (listes blanches / noires par SSID), remplacée à
     * chaque collecte. Le routeur fait foi : les modifications passent par l'opération wifi.acl.set.
     * ssid NULL : règle valable pour tous les SSID ; mac NULL : règle générale (rejet des appareils non listés).
     */
    public function up(): void
    {
        Schema::create('wifi_access_rules', function (Blueprint $t) {
            $t->id();
            $t->foreignId('controller_device_id')->constrained('devices')->cascadeOnDelete();
            $t->string('remote_id', 32);
            $t->unsignedInteger('position');
            $t->string('action', 16);
            $t->string('mac', 17)->nullable();
            $t->string('ssid', 64)->nullable();
            $t->string('ssid_regexp', 128)->nullable();
            $t->string('comment', 255)->nullable();
            $t->boolean('disabled')->default(false);
            $t->json('conditions')->nullable();
            $t->timestamp('synced_at')->nullable();
            $t->index(['controller_device_id', 'position']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('wifi_access_rules');
    }
};
