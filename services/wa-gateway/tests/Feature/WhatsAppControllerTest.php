<?php

namespace Tests\Feature;

use Illuminate\Http\Client\Request as ClientRequest;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Str;
use Tests\TestCase;

class WhatsAppControllerTest extends TestCase
{
    public function test_pairing_fails_closed_when_sidecar_is_unconfigured(): void
    {
        config([
            'services.wa_gateway.token' => 'gateway-secret',
            'services.wa_sidecar.url' => '',
            'services.wa_sidecar.token' => '',
        ]);

        $this->withToken('gateway-secret')
            ->postJson('/api/v1/devices/50b442bd-16b2-4cf6-87a8-adab3aca21b5/pair', [
                'name' => 'WA utama',
            ])
            ->assertStatus(503)
            ->assertJsonPath('error.code', 'NOT_CONFIGURED');

        Http::assertNothingSent();
    }

    public function test_pairing_forwards_only_validated_sidecar_fields(): void
    {
        config([
            'services.wa_gateway.token' => 'gateway-secret',
            'services.wa_sidecar.url' => 'http://127.0.0.1:3001',
            'services.wa_sidecar.token' => 'sidecar-secret',
        ]);
        Http::fake([
            '*' => Http::response([
                'status' => 'pairing',
                'device_id' => 'provider-device-1',
                'qr' => 'pairing-qr',
                'private_data' => 'must-not-leak',
            ]),
        ]);

        $response = $this->withToken('gateway-secret')->postJson(
            '/api/v1/devices/50b442bd-16b2-4cf6-87a8-adab3aca21b5/pair',
            ['name' => 'WA utama'],
        );

        $response->assertAccepted()->assertExactJson([
            'status' => 'pairing',
            'provider_device_id' => 'provider-device-1',
            'qr' => 'pairing-qr',
        ]);
        Http::assertSent(fn (ClientRequest $request) => $request->hasHeader(
            'Authorization',
            'Bearer sidecar-secret',
        ) && $request->url() === 'http://127.0.0.1:3001/devices/50b442bd-16b2-4cf6-87a8-adab3aca21b5/pair');
    }

    public function test_incoming_service_token_is_required(): void
    {
        config([
            'services.wa_gateway.token' => 'gateway-secret',
            'services.wa_sidecar.url' => 'http://127.0.0.1:3001',
            'services.wa_sidecar.token' => 'sidecar-secret',
        ]);
        Http::fake();

        $this->postJson('/api/v1/messages', [
            'recipient' => '+6281234567890',
            'message' => 'Pesan aman',
            'idempotency_key' => (string) Str::uuid(),
        ])->assertUnauthorized()->assertJsonPath('error.code', 'UNAUTHORIZED');

        Http::assertNothingSent();
    }

    public function test_pairing_fails_closed_when_gateway_token_is_missing(): void
    {
        config([
            'services.wa_gateway.token' => '',
            'services.wa_sidecar.url' => 'http://127.0.0.1:3001',
            'services.wa_sidecar.token' => 'sidecar-secret',
        ]);
        Http::fake();

        $this->withToken('gateway-secret')
            ->postJson('/api/v1/devices/50b442bd-16b2-4cf6-87a8-adab3aca21b5/pair', [
                'name' => 'WA utama',
            ])
            ->assertStatus(503)
            ->assertJsonPath('error.code', 'NOT_CONFIGURED');

        Http::assertNothingSent();
    }

    public function test_message_requires_a_confirmed_sidecar_delivery(): void
    {
        config([
            'services.wa_gateway.token' => 'gateway-secret',
            'services.wa_sidecar.url' => 'http://127.0.0.1:3001',
            'services.wa_sidecar.token' => 'sidecar-secret',
        ]);
        Http::fake([
            '*' => Http::response([
                'status' => 'sent',
                'message_id' => 'provider-message-1',
                'recipient' => '+6281234567890',
                'private_data' => 'must-not-leak',
            ]),
        ]);

        $response = $this->withToken('gateway-secret')->postJson('/api/v1/messages', [
            'recipient' => '+6281234567890',
            'message' => 'Pengingat jadwal.',
            'idempotency_key' => (string) Str::uuid(),
        ]);

        $response->assertOk()->assertExactJson([
            'status' => 'sent',
            'message_id' => 'provider-message-1',
        ]);
        Http::assertSent(fn (ClientRequest $request) => $request->hasHeader(
            'Authorization',
            'Bearer sidecar-secret',
        ) && $request->url() === 'http://127.0.0.1:3001/messages');
    }

    public function test_invalid_sidecar_success_is_not_reported_as_delivery(): void
    {
        config([
            'services.wa_gateway.token' => 'gateway-secret',
            'services.wa_sidecar.url' => 'http://127.0.0.1:3001',
            'services.wa_sidecar.token' => 'sidecar-secret',
        ]);
        Http::fake(['*' => Http::response(['status' => 'queued'])]);

        $this->withToken('gateway-secret')
            ->postJson('/api/v1/messages', [
                'recipient' => '+6281234567890',
                'message' => 'Pengingat jadwal.',
                'idempotency_key' => (string) Str::uuid(),
            ])
            ->assertStatus(502)
            ->assertJsonPath('error.code', 'SIDECAR_INVALID_RESPONSE');
    }
}
