<?php

namespace App\Http\Controllers;

use App\Models\AuditLog;
use App\Models\NetJob;
use Illuminate\Http\Request;
use Inertia\Inertia;

class JournalController extends Controller
{
    public function index(Request $request)
    {
        $jobs = NetJob::with(['device:id,name', 'user:id,name'])
            ->when($request->query('status'), fn ($q, $s) => $q->where('status', $s))
            ->latest('id')
            ->paginate(40)
            ->withQueryString();

        $audit = AuditLog::with('user:id,name')->latest('id')->limit(200)->get();

        return Inertia::render('Journal/Index', [
            'jobs' => $jobs,
            'audit' => $audit,
            'tab' => $request->query('tab', 'jobs'),
            'status' => $request->query('status'),
        ]);
    }
}
