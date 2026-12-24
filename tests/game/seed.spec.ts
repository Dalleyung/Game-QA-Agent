import { test, expect } from '@playwright/test';

test('Game QA Sandbox 초기 환경 확인', async ({ page }) => {
    await page.goto('http://127.0.0.1:4173');

    await expect(
        page.getByRole('heading', {
            name: '심연의 유적'
        })
    ).toBeVisible();

    await expect(
        page.getByRole('button', {
            name: '던전 입장',
            exact: true
        })
    ).toBeVisible();
});