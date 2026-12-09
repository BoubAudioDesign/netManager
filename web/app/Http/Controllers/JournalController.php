<?php

namespace App\Http\Controllers;

use App\Models\AuditLog;
use App\Models\Device;
use App\Models\NetJob;
use App\Support\Jobs;
use Illuminate\Http\Request;
use Inertia\Inertia;

class JournalController extends Controller
{
    public function index(Request $request)
    {
        $jobs = NetJob::with(['device:id,name', 'user:id,name'])
            ->when($request->query('status'), fn ($q, $s) => $q->where('status', $s))
            ->when($request->query('device'), fn ($q, $d) => $q->where('device_id', $d))
            ->latest('id')
            ->paginate(40)
            ->withQueryString();

        $audit = AuditLog::with('user:id,name')->latest('id')->limit(200)->get();

        return Inertia::render('Journal/Index', [
            'jobs' => $jobs,
            'audit' => $audit,
            'tab' => $request->query('tab', 'jobs'),
            'status' => $request->query('status'),
            'device' => $request->query('device') ? (int) $request->query('device') : null,
            'devices' => Device::whereIn('id', NetJob::whereNotNull('device_id')->distinct()->pluck('device_id'))
                ->orderBy('name')->get(['id', 'name']),
        ]);
    }

    /**
     * Effacement du journal des tâches : sélection (ids) ou par état (failed | done | all), éventuellement pour
     * un équipement. Les tâches en file ou en cours ne sont jamais effacées.
     */
    public function clear(Request $request)
    {
        $data = $request->validate([
            'ids' => ['array'],
            'ids.*' => ['integer'],
            'status' => ['nullable', 'in:failed,done,all'],
            'device' => ['nullable', 'integer'],
        ]);
        abort_unless(! empty($data['ids']) || ! empty($data['status']), 422, 'Rien à effacer.');
        $q = NetJob::whereIn('status', ['done', 'failed']);
        if (! empty($data['ids'])) {
            $q->whereIn('id', $data['ids']);
        } else {
            if ($data['status'] !== 'all') {
                $q->where('status', $data['status']);
            }
            if (! empty($data['device'])) {
                $q->where('device_id', $data['device']);
            }
        }
        $count = $q->delete();
        Jobs::audit('journal.clear', null, array_filter($data) + ['deleted' => $count]);

        return back()->with('success', $count ? "{$count} entrée(s) effacée(s)." : 'Aucune entrée à effacer.');
    }
}
