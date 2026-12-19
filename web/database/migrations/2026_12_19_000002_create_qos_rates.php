<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    // bande passante : débit des files d'un routeur MikroTik, calculé par le sondeur SNMP (≈ 10 s) entre deux relevés
    // des compteurs (MIKROTIK-MIB) ; une ligne par file, réécrite à chaque sondage. Débits en bit/s.
    public function up(): void
    {
        Schema::create('qos_rates', function (Blueprint $t) {
            $t->foreignId('device_id')->constrained('devices')->cascadeOnDelete();
            $t->string('kind', 8);   // simple | tree
            $t->string('name', 191);
            $t->unsignedBigInteger('rate_down');
            $t->unsignedBigInteger('rate_up')->nullable(); // arbre de files : un seul sens
            $t->timestamp('updated_at');
            $t->primary(['device_id', 'kind', 'name']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('qos_rates');
    }
};
