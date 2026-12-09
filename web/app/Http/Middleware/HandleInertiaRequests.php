<?php

namespace App\Http\Middleware;

use App\Models\Device;
use Illuminate\Http\Request;
use Inertia\Middleware;

class HandleInertiaRequests extends Middleware
{
    protected $rootView = 'app';

    public function share(Request $request): array
    {
        $user = $request->user();

        return array_merge(parent::share($request), [
            'app' => [
                'version' => config('netmanager.version'),
                'copyright' => config('netmanager.copyright'),
                'year' => (int) date('Y'),
            ],
            'auth' => [
                'user' => $user ? $user->only('id', 'name', 'email', 'role', 'theme') : null,
            ],
            'flash' => [
                'success' => fn () => $request->session()->get('success'),
                'error' => fn () => $request->session()->get('error'),
                // ports à redémarrer pour appliquer un changement de VLAN (Accès réseau)
                'bounce' => fn () => $request->session()->get('bounce'),
            ],
            'badges' => fn () => $user ? [
                'pending' => Device::where('adoption_state', 'pending')->count(),
            ] : [],
        ]);
    }
}
