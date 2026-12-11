<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /**
     * Avancement des tâches du moteur (étapes, détails, avertissements), affiché en direct dans la fenêtre de suivi.
     * Écrit par le worker ; supprimé avec la tâche.
     */
    public function up(): void
    {
        Schema::create('net_job_events', function (Blueprint $t) {
            $t->id();
            $t->foreignId('job_id')->constrained('net_jobs')->cascadeOnDelete();
            $t->string('level', 8); // step | info | detail | warn | error
            $t->text('message');
            $t->timestamp('created_at', 3)->useCurrent();
            $t->index(['job_id', 'id']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('net_job_events');
    }
};
