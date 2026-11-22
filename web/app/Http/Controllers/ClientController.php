<?php

namespace App\Http\Controllers;

use App\Models\Client;
use Inertia\Inertia;

class ClientController extends Controller
{
    public function index()
    {
        $clients = Client::with('device:id,name,role')
            ->orderByDesc('online')
            ->orderByDesc('last_seen_at')
            ->limit(2000)
            ->get();

        return Inertia::render('Clients/Index', ['clients' => $clients]);
    }
}
