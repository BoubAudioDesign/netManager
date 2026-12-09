<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        // Zones (façon UniFi) : regroupement de VLAN / ports d'un routeur ; « gateway » = le routeur lui-même
        Schema::create('firewall_zones', function (Blueprint $t) {
            $t->id();
            $t->foreignId('device_id')->constrained()->cascadeOnDelete();
            $t->string('name', 64);
            $t->string('color', 16)->default('#64748b');
            $t->string('kind', 16)->default('custom');   // custom | gateway
            $t->json('interfaces');
            $t->unsignedInteger('position')->default(0);
            $t->timestamps();
        });
        Schema::table('firewall_rules', function (Blueprint $t) {
            $t->foreignId('src_zone_id')->nullable()->after('out_interface')->constrained('firewall_zones')->nullOnDelete();
            $t->foreignId('dst_zone_id')->nullable()->after('src_zone_id')->constrained('firewall_zones')->nullOnDelete();
            $t->boolean('is_zone_default')->default(false)->after('locked'); // politique par défaut d'une paire de zones
        });
    }

    public function down(): void
    {
        Schema::table('firewall_rules', function (Blueprint $t) {
            $t->dropConstrainedForeignId('src_zone_id');
            $t->dropConstrainedForeignId('dst_zone_id');
            $t->dropColumn('is_zone_default');
        });
        Schema::dropIfExists('firewall_zones');
    }
};
