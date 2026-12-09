<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        // Groupes partagés entre équipements
        Schema::create('firewall_address_groups', function (Blueprint $t) {
            $t->id();
            $t->string('name')->unique();
            $t->json('addresses');                       // IP, réseaux CIDR, plages a.b.c.d-e.f.g.h
            $t->string('description')->nullable();
            $t->timestamps();
        });
        Schema::create('firewall_port_groups', function (Blueprint $t) {
            $t->id();
            $t->string('name')->unique();
            $t->string('protocol', 8)->default('tcp');  // tcp | udp | tcp-udp
            $t->string('ports');                         // 80,443,8000-8100
            $t->string('description')->nullable();
            $t->timestamps();
        });
        // Règles netManager par équipement (ordre = position)
        Schema::create('firewall_rules', function (Blueprint $t) {
            $t->id();
            $t->foreignId('device_id')->constrained()->cascadeOnDelete();
            $t->unsignedInteger('position')->default(0);
            $t->boolean('enabled')->default(true);
            $t->string('chain', 16)->default('forward');  // forward (trafic traversant) | input (vers le routeur)
            $t->string('action', 8);                      // accept | drop | reject
            $t->string('in_interface', 64)->nullable();
            $t->string('out_interface', 64)->nullable();
            $t->string('src_type', 8)->default('any');    // any | address | group
            $t->string('src_value')->nullable();
            $t->string('dst_type', 8)->default('any');
            $t->string('dst_value')->nullable();
            $t->string('protocol', 8)->default('any');    // any | tcp | udp | tcp-udp | icmp
            $t->string('port_type', 8)->default('any');   // any | ports | group
            $t->string('port_value')->nullable();
            $t->string('comment')->nullable();
            $t->boolean('locked')->default(false);        // verrouillée : ni modification ni suppression
            $t->foreignId('locked_by')->nullable()->constrained('users')->nullOnDelete();
            $t->timestamp('locked_at')->nullable();
            $t->timestamps();
            $t->index(['device_id', 'position']);
        });
        // Dernière lecture des règles en place sur l'équipement
        Schema::create('firewall_snapshots', function (Blueprint $t) {
            $t->foreignId('device_id')->primary()->constrained()->cascadeOnDelete();
            $t->json('data');
            $t->timestamp('read_at')->nullable();
        });
        Schema::table('devices', function (Blueprint $t) {
            $t->timestamp('firewall_changed_at')->nullable();  // dernière modification des règles dans netManager
            $t->timestamp('firewall_synced_at')->nullable();   // dernière application sur l'équipement
        });
        Schema::table('config_exports', function (Blueprint $t) {
            $t->string('kind', 16)->default('full')->after('device_id');  // full | firewall (sauvegarde avant modification)
        });
    }

    public function down(): void
    {
        Schema::table('config_exports', fn (Blueprint $t) => $t->dropColumn('kind'));
        Schema::table('devices', fn (Blueprint $t) => $t->dropColumn(['firewall_changed_at', 'firewall_synced_at']));
        Schema::dropIfExists('firewall_snapshots');
        Schema::dropIfExists('firewall_rules');
        Schema::dropIfExists('firewall_port_groups');
        Schema::dropIfExists('firewall_address_groups');
    }
};
