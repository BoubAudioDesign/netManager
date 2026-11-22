<?php

return [
    // Clé partagée avec le moteur Python (32 octets en base64) pour chiffrer les secrets.
    'secret_key' => env('NM_SECRET_KEY'),

    // API interne du moteur Python (catalogue des plug-ins).
    'engine_url' => env('NM_ENGINE_URL', 'http://127.0.0.1:8000'),

    // Compte administrateur créé au premier démarrage.
    'admin_email' => env('NM_ADMIN_EMAIL', 'admin@example.local'),
    'admin_password' => env('NM_ADMIN_PASSWORD', 'admin'),
];
