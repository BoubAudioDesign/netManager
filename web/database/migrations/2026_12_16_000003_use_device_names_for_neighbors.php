<?php

use App\Support\NeighborNames;
use Illuminate\Database\Migrations\Migration;

return new class extends Migration
{
    // voisins connus : nom de l'équipement dans netManager à la place du nom annoncé en LLDP / CDP (données existantes)
    public function up(): void
    {
        NeighborNames::refresh();
    }

    public function down(): void
    {
        // rien : la collecte suivante réécrit les noms
    }
};
