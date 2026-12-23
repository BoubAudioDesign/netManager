<?php

use App\Http\Middleware\EnsureDeviceScope;
use App\Http\Middleware\EnsureRole;
use App\Http\Middleware\HandleInertiaRequests;
use Illuminate\Foundation\Application;
use Illuminate\Foundation\Configuration\Exceptions;
use Illuminate\Foundation\Configuration\Middleware;

return Application::configure(basePath: dirname(__DIR__))
    ->withRouting(
        web: __DIR__.'/../routes/web.php',
        health: '/up',
    )
    ->withMiddleware(function (Middleware $middleware) {
        $middleware->web(append: [HandleInertiaRequests::class]);
        $middleware->alias(['role' => EnsureRole::class, 'scope' => EnsureDeviceScope::class]);
        $middleware->redirectGuestsTo('/login');
        $middleware->redirectUsersTo('/');
    })
    ->withExceptions(function (Exceptions $exceptions) {
        // pannes signalées à BugTrack, une fois la réponse envoyée : jamais de message ni de valeur (secrets possibles)
        $exceptions->report(function (Throwable $e) {
            app()->terminating(fn () => App\Support\BugTrack::fromConfig()?->report($e, config('netmanager.version'), details: false));
        });
        // refus métier (403 droits de groupe, 422, 423 règle verrouillée…) pendant une navigation Inertia :
        // retour à la page avec le message en notification plutôt qu'une page d'erreur
        $exceptions->render(function (Symfony\Component\HttpKernel\Exception\HttpException $e, Illuminate\Http\Request $request) {
            if ($request->header('X-Inertia') && in_array($e->getStatusCode(), [403, 409, 422, 423], true) && ! $request->isMethod('GET')) {
                return back()->with('error', $e->getMessage() ?: 'Action refusée.');
            }
        });
    })->create();
