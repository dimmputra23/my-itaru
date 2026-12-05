<?php

namespace Tests\Feature;

use Tests\TestCase;

class StatusTest extends TestCase
{
    public function test_health_endpoint(): void
    {
        $this->get('/up')->assertOk();
    }

    public function test_whatsapp_unconfigured_when_env_empty(): void
    {
        config(['services.wa_sidecar.url' => '', 'services.wa_sidecar.token' => '']);

        $this->getJson('/api/v1/status')
            ->assertOk()
            ->assertExactJson(['whatsapp' => ['configured' => false]]);
    }

    public function test_status_never_leaks_sidecar_secret(): void
    {
        config([
            'services.wa_sidecar.url' => 'http://127.0.0.1:3001',
            'services.wa_sidecar.token' => 'rahasia-xyz',
        ]);

        $res = $this->getJson('/api/v1/status');

        $res->assertJsonPath('whatsapp.configured', true);
        $this->assertStringNotContainsString('rahasia-xyz', $res->getContent());
        $this->assertStringNotContainsString('127.0.0.1:3001', $res->getContent());
    }
}
