<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        // devices RADIUS rangés dans un groupe ; valeurs par défaut du groupe = modèle pour pré-remplir les nouveaux
        // membres (rôle des comptes, VLAN des utilisateurs / devices RADIUS, durée de validité des devices)
        Schema::table('endpoints', function (Blueprint $t) {
            $t->foreignId('group_id')->nullable()->after('network_user_id')->constrained('groups')->nullOnDelete();
        });
        Schema::table('groups', function (Blueprint $t) {
            $t->string('default_role', 16)->nullable()->after('default_vlan_vid');
            $t->unsignedSmallInteger('default_expiry_days')->nullable()->after('default_role');
        });
    }

    public function down(): void
    {
        Schema::table('endpoints', fn (Blueprint $t) => $t->dropConstrainedForeignId('group_id'));
        Schema::table('groups', fn (Blueprint $t) => $t->dropColumn(['default_role', 'default_expiry_days']));
    }
};
