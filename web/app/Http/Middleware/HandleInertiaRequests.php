<?php

namespace App\Http\Middleware;

use App\Models\Device;
use Illuminate\Http\Request;
use Illuminate\Support\Str;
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
                // Paramètres → Général : modifications appliquées sans étape de prévisualisation
                'skipPreview' => fn () => (bool) \App\Models\Setting::read('skip_preview', false),
                // adresse de BugTrack (bulle d'aide), pour les personnes connectées
                'bugtrack' => $user && config('netmanager.bugtrack.secret') ? (config('netmanager.bugtrack.url') ?: null) : null,
            ],
            'auth' => [
                'user' => $user ? $user->only('id', 'name', 'email', 'role', 'theme', 'chart_colors') : null,
            ],
            'flash' => [
                // identifiant propre à chaque message : affiché une seule fois, même si la page est rechargée
                // partiellement (rafraîchissement automatique) ou restaurée par l'historique
                'id' => fn () => $request->session()->has('success') || $request->session()->has('error')
                    ? (string) Str::uuid() : null,
                'success' => fn () => $request->session()->get('success'),
                'error' => fn () => $request->session()->get('error'),
                // ports à redémarrer pour appliquer un changement de VLAN (Authentification réseau)
                'bounce' => fn () => $request->session()->get('bounce'),
            ],
            // ordre manuel des listes (glisser-déplacer), propre à l'utilisateur
            'listOrders' => fn () => $user ? \App\Http\Controllers\ListOrderController::forUser($user->id) : [],
            'badges' => fn () => $user ? [
                'pending' => Device::where('adoption_state', 'pending')->count(),
            ] : [],
        ]);
    }
}
