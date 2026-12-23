<?php

namespace App\Http\Controllers;

use App\Support\BugTrack;
use Illuminate\Http\Request;

/** Raccordement à BugTrack (aide et suggestions). */
class BugTrackController extends Controller
{
    /** Jeton de la personne connectée, valable dix minutes. Aucun paramètre n'est lu : personne ne peut demander celui d'un autre. */
    public function token(Request $request)
    {
        $client = BugTrack::fromConfig() ?? abort(404);
        $user = $request->user();

        return response()->json(['token' => $client->token($user->id, $user->name, $user->email)])->header('Cache-Control', 'no-store');
    }
}
