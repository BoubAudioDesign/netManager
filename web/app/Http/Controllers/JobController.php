<?php

namespace App\Http\Controllers;

use App\Models\NetJob;
use App\Support\Jobs;

class JobController extends Controller
{
    public function show(NetJob $job)
    {
        return response()->json(['job' => $job]);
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
