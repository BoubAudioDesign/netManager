<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /**
     * Listes d'adresses d'un routeur gérées par netManager (/ip firewall address-list sur MikroTik), utilisées par
     * les règles de NAT. netManager gère toutes les entrées statiques d'une liste gérée ; appliquées avec le
     * pare-feu (opération address_list.sync). entries : [{address, comment, enabled}].
     */
    public function up(): void
    {
        Schema::create('address_lists', function (Blueprint $t) {
            $t->id();
            $t->foreignId('device_id')->constrained('devices')->cascadeOnDelete();
            $t->string('name', 64);
            $t->string('description', 255)->nullable();
            $t->json('entries');
            $t->timestamps();
            $t->unique(['device_id', 'name']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('address_lists');
    }
};
