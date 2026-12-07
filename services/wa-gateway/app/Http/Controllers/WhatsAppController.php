<?php

namespace App\Http\Controllers;

use Illuminate\Http\Client\ConnectionException;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Http;

class WhatsAppController extends Controller
{
    public function pair(Request $request, string $deviceId): JsonResponse
    {
        $unauthorized = $this->authorizeCoreApi($request);
        if ($unauthorized !== null) {
            return $unauthorized;
        }

        $validated = $request->validate([
            'name' => ['required', 'string', 'min:1', 'max:128'],
        ]);

        return $this->forwardToSidecar('devices/'.$deviceId.'/pair', [
            'device_id' => $deviceId,
            'name' => $validated['name'],
        ], 'pair');
    }

    public function send(Request $request): JsonResponse
    {
        $unauthorized = $this->authorizeCoreApi($request);
        if ($unauthorized !== null) {
            return $unauthorized;
        }

        $validated = $request->validate([
            'recipient' => ['required', 'string', 'regex:/^\+?[0-9]{8,15}$/'],
            'message' => ['required', 'string', 'min:1', 'max:4096'],
            'idempotency_key' => ['required', 'uuid'],
        ]);

        return $this->forwardToSidecar('messages', $validated, 'send');
    }

    private function authorizeCoreApi(Request $request): ?JsonResponse
    {
        $token = (string) config('services.wa_gateway.token');
        if ($token === '') {
            return $this->error(503, 'NOT_CONFIGURED', 'WA Gateway belum dikonfigurasi.');
        }

        if (! hash_equals($token, (string) $request->bearerToken())) {
            return $this->error(401, 'UNAUTHORIZED', 'Autentikasi layanan tidak valid.');
        }

        return null;
    }

    private function forwardToSidecar(string $path, array $payload, string $operation): JsonResponse
    {
        $url = rtrim((string) config('services.wa_sidecar.url'), '/');
        $token = (string) config('services.wa_sidecar.token');
        if ($url === '' || $token === '') {
            return $this->error(503, 'NOT_CONFIGURED', 'WhatsApp sidecar belum dikonfigurasi.');
        }
        $parts = parse_url($url);
        if (
            ! is_array($parts)
            || ! isset($parts['scheme'], $parts['host'])
            || ! in_array($parts['scheme'], ['http', 'https'], true)
            || isset($parts['user'])
            || isset($parts['pass'])
            || isset($parts['query'])
            || isset($parts['fragment'])
        ) {
            return $this->error(503, 'NOT_CONFIGURED', 'WhatsApp sidecar belum dikonfigurasi.');
        }

        try {
            $response = Http::acceptJson()
                ->withToken($token)
                ->withOptions(['allow_redirects' => false])
                ->connectTimeout(2)
                ->timeout(10)
                ->post($url.'/'.ltrim($path, '/'), $payload);
        } catch (ConnectionException) {
            return $this->error(502, 'SIDECAR_UNAVAILABLE', 'WhatsApp sidecar tidak dapat dihubungi.');
        }

        if (! $response->successful()) {
            return $this->error(502, 'SIDECAR_REJECTED', 'WhatsApp sidecar menolak permintaan.');
        }

        $data = $response->json();
        if (! is_array($data)) {
            return $this->error(502, 'SIDECAR_INVALID_RESPONSE', 'Respons WhatsApp sidecar tidak valid.');
        }

        if ($operation === 'pair') {
            if (! in_array($data['status'] ?? null, ['pairing', 'connected'], true)) {
                return $this->error(502, 'SIDECAR_INVALID_RESPONSE', 'Respons pairing tidak valid.');
            }

            return response()->json([
                'status' => $data['status'],
                'provider_device_id' => is_string($data['device_id'] ?? null) ? $data['device_id'] : null,
                'qr' => is_string($data['qr'] ?? null) ? $data['qr'] : null,
            ], 202);
        }

        if (($data['status'] ?? null) !== 'sent' || ! is_string($data['message_id'] ?? null)) {
            return $this->error(502, 'SIDECAR_INVALID_RESPONSE', 'Respons pengiriman tidak valid.');
        }

        return response()->json([
            'status' => 'sent',
            'message_id' => $data['message_id'],
        ]);
    }

    private function error(int $status, string $code, string $message): JsonResponse
    {
        return response()->json(['error' => ['code' => $code, 'message' => $message]], $status);
    }
}
