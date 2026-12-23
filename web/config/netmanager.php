<?php

$versionFile = dirname(__DIR__, 2).'/VERSION';

return [
    // Version de l'application : fichier VERSION à la racine du projet (partagé avec le moteur Python).
    'version' => is_file($versionFile) ? trim((string) file_get_contents($versionFile)) : '0.2.12151',

    // Fuseau horaire d'affichage (noms des fichiers d'export…) ; les dates sont stockées en UTC.
    'timezone' => env('NM_TIMEZONE', 'Europe/Paris'),

    // Mention de copyright affichée en bas de page.
    'copyright' => env('NM_COPYRIGHT', 'BoubAudioDesign'),

    // Clé partagée avec le moteur Python (32 octets en base64) pour chiffrer les secrets.
    'secret_key' => env('NM_SECRET_KEY'),

    // Base des fabricants de cartes réseau (préfixes MAC IEEE, paquet ieee-data) : fiche détail d'un client.
    'oui_file' => env('NM_OUI_FILE', '/usr/share/ieee-data/oui.txt'),

    // Images de firmware déposées depuis l'interface (lues par le worker, servies aux switches en TFTP).
    'firmware_dir' => env('NM_FIRMWARE_DIR', '/var/lib/netmanager/firmware'),

    // API interne du moteur Python (catalogue des plug-ins).
    'engine_url' => env('NM_ENGINE_URL', 'http://127.0.0.1:8000'),

    // BugTrack : demandes des utilisateurs et pannes. Sans secret, la bulle d'aide et les signalements disparaissent.
    'bugtrack' => [
        'url' => rtrim((string) env('BUGTRACK_URL', ''), '/'),
        'app' => env('BUGTRACK_APP', 'netmanager'),
        'secret' => env('BUGTRACK_SECRET'),
    ],

    // Compte administrateur créé au premier démarrage.
    'admin_email' => env('NM_ADMIN_EMAIL', 'admin@example.local'),
    'admin_password' => env('NM_ADMIN_PASSWORD', 'admin'),
];
