<?php

namespace App\Http\Controllers;

use App\Models\Client;
use App\Models\Endpoint;
use App\Models\NetworkUser;
use App\Models\Setting;
use App\Models\Vlan;
use App\Support\Jobs;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Inertia\Inertia;

class AccessController extends Controller
{
    public function index(Request $request)
    {
        $endpoints = Endpoint::with('networkUser:id,name,default_vlan_vid')->orderBy('name')->get()
            ->map(fn (Endpoint $e) => $e->toArray() + [
                'effective_vlan' => $e->effectiveVlan(),
                'status' => $e->status(),
                'user_name' => $e->networkUser?->name,
            ]);

        $isAdmin = $request->user()->hasRole('admin');

        return Inertia::render('Access/Index', [
            'tab' => $request->query('tab', 'devices'),
            'endpoints' => $endpoints,
            'users' => NetworkUser::withCount('endpoints')->orderBy('name')->get(),
            'groups' => \App\Models\Group::orderBy('name')->get(['id', 'name', 'color', 'default_vlan_vid', 'default_expiry_days']),
            'log' => DB::table('radius_auth_log')->orderByDesc('id')->limit(300)->get(),
            'vlans' => Vlan::orderBy('vid')->get(['id', 'vid', 'name']),
            'known' => Client::orderByDesc('last_seen_at')->limit(500)->get(['mac', 'hostname', 'ip']),
            'radius' => [
                'server' => Setting::read('radius_server_ip'),
                'secret' => $isAdmin ? Setting::read('radius_secret') : null,
                'default_vlan' => Setting::read('radius_default_vlan'),
                'configured' => (bool) Setting::read('radius_secret'),
            ],
            'prefill' => ['mac' => $request->query('mac'), 'name' => $request->query('name')],
        ]);
    }

    public function settings(Request $request)
    {
        $data = $request->validate([
            'default_vlan' => ['nullable', 'integer', 'between:1,4094'],
            'server' => ['required', 'ip'],
        ]);
        Setting::put('radius_default_vlan', $data['default_vlan']);
        Setting::put('radius_server_ip', $data['server']);
        Jobs::audit('radius.settings', null, $data);

        return back()->with('success', 'Paramètres RADIUS enregistrés.');
    }

    /** Listes du formulaire d'un device (utilisateurs, groupes, VLAN) : formulaire ouvert depuis la fiche d'un client. */
    public function options()
    {
        return response()->json([
            'users' => NetworkUser::orderBy('name')->get(['id', 'name', 'default_vlan_vid']),
            'groups' => \App\Models\Group::orderBy('name')->get(['id', 'name', 'color', 'default_vlan_vid', 'default_expiry_days']),
            'vlans' => Vlan::orderBy('vid')->get(['id', 'vid', 'name']),
        ]);
    }
}
