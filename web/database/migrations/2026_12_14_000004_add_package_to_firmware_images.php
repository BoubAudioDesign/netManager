<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /**
     * Paquets RouterOS (.npk) : nom du paquet (routeros, wireless, wifi-qcom…), déduit du nom du fichier.
     * Pour ces images, family porte l'architecture (arm, arm64, mipsbe…) et release la version (7.16.2).
     */
    public function up(): void
    {
        Schema::table('firmware_images', function (Blueprint $t) {
            $t->string('package', 64)->nullable()->after('platform');
            $t->index(['platform', 'package', 'release']);
        });
    }

    public function down(): void
    {
        Schema::table('firmware_images', function (Blueprint $t) {
            $t->dropIndex(['platform', 'package', 'release']);
            $t->dropColumn('package');
        });
    }
};
