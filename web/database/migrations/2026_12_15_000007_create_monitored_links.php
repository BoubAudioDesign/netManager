<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    // liaisons suivies (page Trafic) : une interface mesurée, nommée et typée (trunk, internet, vpn…)
    public function up(): void
    {
        Schema::create('monitored_links', function (Blueprint $t) {
            $t->id();
            $t->string('name', 64);
            $t->string('kind', 16)->default('other');                 // trunk | internet | vpn | other
            $t->foreignId('interface_id')->constrained('interfaces')->cascadeOnDelete();
            $t->boolean('invert')->default(false);                    // entrant / sortant inversés (mesure côté distant)
            $t->unsignedInteger('capacity_in_mbps')->nullable();      // débit maximal entrant (ex. abonnement Internet)
            $t->unsignedInteger('capacity_out_mbps')->nullable();
            $t->unsignedInteger('position')->default(0);
            $t->timestamps();
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('monitored_links');
    }
};
