<?php

namespace App\Http\Controllers;

use Illuminate\Http\Request;
use Illuminate\Support\Facades\Auth;
use Illuminate\Validation\ValidationException;
use Inertia\Inertia;

class AuthController extends Controller
{
    public function show()
    {
        return Inertia::render('Auth/Login');
    }

    public function login(Request $request)
    {
        $credentials = $request->validate([
            'email' => ['required', 'email'],
            'password' => ['required', 'string'],
        ]);

        if (! Auth::attempt($credentials, $request->boolean('remember'))) {
            throw ValidationException::withMessages(['email' => 'Identifiants incorrects.']);
        }

        $request->session()->regenerate();

        return redirect()->intended('/');
    }

    public function logout(Request $request)
    {
        Auth::logout();
        $request->session()->invalidate();
        $request->session()->regenerateToken();

        return redirect('/login');
    }

    public function theme(Request $request)
    {
        $data = $request->validate(['theme' => ['required', 'in:light,dark,system']]);
        $request->user()->update($data);

        return response()->noContent();
    }

    /** Clés de couleur modifiables (jetons CSS --nm-<clé>), comme resources/js/lib/colors.js. */
    public const COLOR_KEYS = [
        'traffic-in', 'traffic-out', 'traffic-in-peak', 'traffic-out-peak',
        'load-ok', 'load-warn', 'load-crit',
        'port-10g', 'port-1g', 'port-100', 'port-off',
    ];

    /** Couleurs des graphiques et jauges de l'utilisateur ({clé: "#rrggbb"}) ; null ou vide = couleurs du thème. */
    public function chartColors(Request $request)
    {
        $request->validate(['colors' => ['nullable', 'array']]);
        $colors = collect($request->input('colors') ?? [])
            ->filter(fn ($v, $k) => in_array($k, self::COLOR_KEYS, true) && is_string($v) && preg_match('/^#[0-9a-fA-F]{6}$/', $v))
            ->map(fn ($v) => strtolower($v))->all();
        $request->user()->update(['chart_colors' => $colors ?: null]);

        return response()->noContent();
    }
}
