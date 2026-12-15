<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /**
     * Règles de NAT netManager d'un routeur (redirections de port, NAT source), appliquées avec le pare-feu
     * (opérations nat.sync / nat.order). La chaîne RouterOS se déduit de l'action (dst-nat, redirect → dstnat ;
     * masquerade, src-nat → srcnat). adopted_from : identifiant RouterOS (« *13 ») d'une règle manuelle reprise,
     * modifiée en place à la prochaine application (puis remis à NULL).
     */
    public function up(): void
    {
        Schema::create('nat_rules', function (Blueprint $t) {
            $t->id();
            $t->foreignId('device_id')->constrained('devices')->cascadeOnDelete();
            $t->unsignedInteger('position')->default(0);
            $t->boolean('enabled')->default(true);
            $t->string('action', 16);
            $t->string('in_interface', 64)->nullable();
            $t->string('in_interface_list', 64)->nullable();
            $t->string('out_interface', 64)->nullable();
            $t->string('out_interface_list', 64)->nullable();
            $t->string('src_address', 64)->nullable();
            $t->string('src_address_list', 64)->nullable();
            $t->string('dst_address', 64)->nullable();
            $t->string('protocol', 8)->default('any');
            $t->string('dst_port', 255)->nullable();
            $t->string('to_addresses', 64)->nullable();
            $t->string('to_ports', 32)->nullable();
            $t->string('comment', 120)->nullable();
            $t->string('adopted_from', 16)->nullable();
            $t->boolean('locked')->default(false);
            $t->foreignId('locked_by')->nullable()->constrained('users')->nullOnDelete();
            $t->timestamp('locked_at')->nullable();
            $t->timestamps();
            $t->index(['device_id', 'position']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('nat_rules');
    }
};
