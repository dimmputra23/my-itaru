<?php

use Illuminate\Support\Facades\Route;

// Hanya status konfigurasi; URL dan token sidecar tidak pernah dikembalikan.
Route::get('/api/v1/status', fn () => response()->json([
    'whatsapp' => [
        'configured' => filled(config('services.wa_sidecar.url'))
            && filled(config('services.wa_sidecar.token')),
    ],
]));
