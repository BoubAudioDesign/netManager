<?php

namespace App\Http\Controllers;

use App\Models\NetJob;
use App\Support\Jobs;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

class JobController extends Controller
{
    /**
     * État d'une tâche. Avec « after » (identifiant du dernier événement déjà reçu, 0 au départ) : avancement
     * détaillé (net_job_events) pour la fenêtre de suivi, et nom de l'équipement.
     */
    public function show(Request $request, NetJob $job)
    {
        if (! $request->has('after')) {
            return response()->json(['job' => $job]);
        }
        $events = DB::table('net_job_events')->where('job_id', $job->id)->where('id', '>', (int) $request->query('after'))
            ->orderBy('id')->limit(500)->get(['id', 'level', 'message', 'created_at']);

        return response()->json([
            'job' => $job->toArray() + ['device_name' => $job->device?->name],
            'events' => $events,
        ]);
    }

    /** Applique pour de vrai une prévisualisation réussie. */
    public function confirm(NetJob $job)
    {
        $payload = $job->payload ?? [];
        if ($job->status !== 'done' || empty($payload['dry_run'])) {
            return response()->json(['message' => 'Seule une prévisualisation réussie peut être appliquée.'], 422);
        }
        $payload['dry_run'] = false;

        return response()->json(['job' => Jobs::dispatch($job->type, $job->device, $payload)]);
    }
}
