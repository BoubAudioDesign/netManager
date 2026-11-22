<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="color-scheme" content="light dark">
    <link rel="icon" href="/favicon.svg" type="image/svg+xml">
    <script>
        // Applique le thème avant le premier rendu (évite le flash clair/sombre)
        (function () {
            var pref = null;
            try { pref = localStorage.getItem('nm-theme'); } catch (e) {}
            pref = pref || @json(auth()->user()?->theme ?? 'system');
            var dark = pref === 'dark' || (pref === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
            document.documentElement.classList.toggle('dark', dark);
        })();
    </script>
    @vite('resources/js/app.js')
    @inertiaHead
</head>
<body class="antialiased">
    @inertia
</body>
</html>
