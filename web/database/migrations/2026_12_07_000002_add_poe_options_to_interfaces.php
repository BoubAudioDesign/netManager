<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::table('interfaces', function (Blueprint $t) {
            $t->string('poe_priority', 16)->nullable()->after('poe_power_w'); // low | high | critical
            $t->decimal('poe_max_w', 6, 2)->nullable()->after('poe_priority');
        });
    }

    public function down(): void
    {
        Schema::table('interfaces', fn (Blueprint $t) => $t->dropColumn(['poe_priority', 'poe_max_w']));
    }
};
