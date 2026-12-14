<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /**
     * Images de firmware déposées depuis l'interface (fichier dans config('netmanager.firmware_dir'), nom
     * d'origine conservé : c'est le nom écrit sur la flash du switch). platform : plug-in concerné (comware),
     * family / release : déduites du nom (« 5130EI-CMW710-R3507P18.ipe » → 5130EI, R3507P18).
     * net_jobs.progress : jauge de l'étape en cours d'une tâche (transfert, installation, redémarrage).
     */
    public function up(): void
    {
        Schema::create('firmware_images', function (Blueprint $t) {
            $t->id();
            $t->string('platform', 32);
            $t->string('filename', 128)->unique();
            $t->unsignedBigInteger('size');
            $t->char('md5', 32);
            $t->string('family', 32)->nullable();
            $t->string('release', 32)->nullable();
            $t->string('notes', 255)->nullable();
            $t->foreignId('user_id')->nullable()->constrained()->nullOnDelete();
            $t->timestamps();
        });
        Schema::table('net_jobs', function (Blueprint $t) {
            $t->json('progress')->nullable()->after('result');
        });
    }

    public function down(): void
    {
        Schema::table('net_jobs', function (Blueprint $t) {
            $t->dropColumn('progress');
        });
        Schema::dropIfExists('firmware_images');
    }
};
