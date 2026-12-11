<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/*
 * Authentification réseau : utilisateurs (personnes), devices (adresses MAC) et journal RADIUS.
 * Lu par FreeRADIUS (deploy/freeradius/netmanager-site) via le compte MariaDB « radius ».
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('network_users', function (Blueprint $t) {
            $t->id();
            $t->string('name');
            $t->string('email')->nullable();
            $t->string('phone', 32)->nullable();
            $t->unsignedSmallInteger('default_vlan_vid')->nullable();
            $t->text('notes')->nullable();
            $t->timestamps();
        });

        Schema::create('endpoints', function (Blueprint $t) {
            $t->id();
            $t->string('name');
            $t->string('mac', 17)->unique();
            $t->char('mac_norm', 12)->unique(); // 12 hexadécimaux minuscules, clé de recherche RADIUS
            $t->foreignId('network_user_id')->nullable()->constrained()->nullOnDelete();
            $t->unsignedSmallInteger('vlan_vid')->nullable(); // vide : VLAN par défaut de l'utilisateur
            $t->boolean('enabled')->default(true);
            $t->timestamp('expires_at')->nullable();
            $t->string('description')->nullable();
            $t->timestamp('last_auth_at')->nullable();
            $t->string('last_nas_ip', 45)->nullable();
            $t->string('last_port', 64)->nullable();
            $t->string('last_result', 8)->nullable();
            $t->timestamps();
        });

        Schema::create('radius_auth_log', function (Blueprint $t) {
            $t->id();
            $t->char('mac_norm', 12)->index();
            $t->string('username', 64)->nullable();
            $t->string('nas_ip', 45)->nullable();
            $t->string('nas_port', 64)->nullable();
            $t->string('nas_identifier', 64)->nullable();
            $t->string('result', 8); // accept | reject
            $t->string('vlan', 8)->nullable();
            $t->unsignedBigInteger('endpoint_id')->nullable();
            $t->timestamp('created_at')->useCurrent()->index();
        });

        Schema::table('interfaces', function (Blueprint $t) {
            $t->boolean('mac_auth')->default(false)->after('is_uplink');
        });
    }

    public function down(): void
    {
        Schema::table('interfaces', fn (Blueprint $t) => $t->dropColumn('mac_auth'));
        Schema::dropIfExists('radius_auth_log');
        Schema::dropIfExists('endpoints');
        Schema::dropIfExists('network_users');
    }
};
