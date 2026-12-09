<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        // Groupes : classement et filtre (comptes netManager, utilisateurs RADIUS), VLAN par défaut (RADIUS),
        // droits d'accès (équipements modifiables par les comptes du groupe ; vide = tous)
        Schema::create('groups', function (Blueprint $t) {
            $t->id();
            $t->string('name', 64)->unique();
            $t->string('color', 16)->default('#64748b');
            $t->string('description')->nullable();
            $t->unsignedSmallInteger('default_vlan_vid')->nullable();
            $t->json('devices')->nullable();
            $t->timestamps();
        });
        Schema::table('users', function (Blueprint $t) {
            $t->foreignId('group_id')->nullable()->after('role')->constrained('groups')->nullOnDelete();
        });
        Schema::table('network_users', function (Blueprint $t) {
            $t->foreignId('group_id')->nullable()->after('default_vlan_vid')->constrained('groups')->nullOnDelete();
        });
    }

    public function down(): void
    {
        Schema::table('network_users', fn (Blueprint $t) => $t->dropConstrainedForeignId('group_id'));
        Schema::table('users', fn (Blueprint $t) => $t->dropConstrainedForeignId('group_id'));
        Schema::dropIfExists('groups');
    }
};
