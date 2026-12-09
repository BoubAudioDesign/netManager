<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        // Exports de configuration (historique par équipement, 30 derniers conservés par le moteur)
        Schema::create('config_exports', function (Blueprint $t) {
            $t->id();
            $t->foreignId('device_id')->constrained()->cascadeOnDelete();
            $t->string('format', 32)->default('text');   // text | json
            $t->string('extension', 8)->default('cfg');  // cfg | rsc | json
            $t->longText('content');
            $t->unsignedInteger('size')->default(0);
            $t->char('sha256', 64);
            $t->foreignId('user_id')->nullable()->constrained()->nullOnDelete();
            $t->timestamp('created_at')->nullable();
            $t->timestamp('checked_at')->nullable();      // dernier export identique
            $t->index(['device_id', 'id']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('config_exports');
    }
};
