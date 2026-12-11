<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /**
     * Ordre manuel des lignes d'une liste (glisser-déplacer), propre à chaque utilisateur.
     * list_key : identifiant du tableau (« devices », « clients »…) ; ids : identifiants des lignes dans l'ordre.
     */
    public function up(): void
    {
        Schema::create('user_list_orders', function (Blueprint $t) {
            $t->id();
            $t->foreignId('user_id')->constrained()->cascadeOnDelete();
            $t->string('list_key', 64);
            $t->json('ids');
            $t->timestamps();
            $t->unique(['user_id', 'list_key']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('user_list_orders');
    }
};
