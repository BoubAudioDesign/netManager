<?php

namespace App\Http\Controllers;

use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

/** Ordre manuel des lignes d'une liste (glisser-déplacer), mémorisé pour l'utilisateur connecté. */
class ListOrderController extends Controller
{
    /** Ordres de l'utilisateur, partagés avec toutes les pages : [list_key => [ids…]]. */
    public static function forUser(int $userId): array
    {
        return DB::table('user_list_orders')->where('user_id', $userId)->pluck('ids', 'list_key')
            ->map(fn ($ids) => json_decode($ids, true) ?: [])->all();
    }

    public function update(Request $request, string $key)
    {
        abort_unless(preg_match('/^[a-z0-9][a-z0-9_.-]{0,63}$/', $key), 404);
        $data = $request->validate([
            'ids' => ['present', 'array', 'max:5000'],
            'ids.*' => ['required', 'string', 'max:64'],
        ]);
        $userId = $request->user()->id;
        if (! $data['ids']) {  // liste vide : retour à l'ordre d'origine
            DB::table('user_list_orders')->where('user_id', $userId)->where('list_key', $key)->delete();

            return response()->noContent();
        }
        DB::table('user_list_orders')->upsert(
            [['user_id' => $userId, 'list_key' => $key, 'ids' => json_encode(array_values($data['ids'])),
                'created_at' => now(), 'updated_at' => now()]],
            ['user_id', 'list_key'], ['ids', 'updated_at'],
        );

        return response()->noContent();
    }
}
