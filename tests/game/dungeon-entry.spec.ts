// spec: specs/game/dungeon-entry-test-plan.md
// seed: tests/game/seed.spec.ts

import { expect, test, type Page } from '@playwright/test';

type CharacterState = { level: number; gold: number; remaining: number };

const levelShortage = /레벨이?\s*부족/;
const goldShortage = /골드가?\s*부족/;
const entriesExhausted = /남은\s*입장\s*횟수가?\s*없|입장\s*횟수\s*소진/;

async function applyQaSettings(page: Page, { level, gold, remaining }: CharacterState) {
  await page.getByTestId('qa-level').fill(String(level));
  await page.getByTestId('qa-gold').fill(String(gold));
  await page.getByTestId('qa-remaining').fill(String(remaining));
  await page.getByTestId('apply-settings').click();

  await expect(page.getByTestId('character-level')).toHaveText(String(level));
  await expect(page.getByTestId('player-gold')).toHaveText(gold.toLocaleString('ko-KR'));
  await expect(page.getByTestId('remaining-entries')).toHaveText(String(remaining));
}

async function resetQaSettings(page: Page) {
  await page.getByTestId('reset-data').click();
  await expect(page.getByTestId('character-level')).toHaveText('30');
  await expect(page.getByTestId('player-gold')).toHaveText('1,000');
}

async function expectSuccess(page: Page, gold: number, remaining: number) {
  await expect.soft(page.getByTestId('entry-result').filter({ hasText: /입장\s*성공/ })).toBeVisible();
  await expect.soft(page.getByTestId('player-gold')).toHaveText(String(gold));
  await expect.soft(page.getByTestId('remaining-entries')).toHaveText(String(remaining));
}

async function expectFailure(page: Page, reason: RegExp, gold: number, remaining: number) {
  const result = page.getByTestId('entry-result');
  await expect.soft(result.filter({ hasText: /입장\s*실패/ })).toBeVisible();
  await expect.soft(result.filter({ hasText: reason })).toBeVisible();
  await expect.soft(page.getByTestId('player-gold')).toHaveText(String(gold));
  await expect.soft(page.getByTestId('remaining-entries')).toHaveText(String(remaining));
}

test.describe('던전 입장 시스템 v1.0', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('http://127.0.0.1:4173/');
    await expect(page.getByRole('heading', { name: '심연의 유적', exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: '던전 입장', exact: true })).toBeVisible();
  });

  // DNG-R002, DNG-R003, DNG-R004, DNG-R005, DNG-R006, DNG-R012
  test('DNG-TC-001 세 조건의 최소 충족값으로 입장', async ({ page }) => {
    await applyQaSettings(page, { level: 30, gold: 100, remaining: 1 });

    // 던전 입장 버튼을 한 번 누른다.
    await page.getByTestId('enter-dungeon').click();
    await expectSuccess(page, 0, 0);
  });

  // DNG-R002, DNG-R008, DNG-R010, DNG-R011, DNG-R013
  test('DNG-TC-002 레벨만 부족', async ({ page }) => {
    await applyQaSettings(page, { level: 29, gold: 101, remaining: 2 });

    // 던전 입장 버튼을 한 번 누른다.
    await page.getByTestId('enter-dungeon').click();
    await expectFailure(page, levelShortage, 101, 2);
  });

  // DNG-R003, DNG-R009, DNG-R010, DNG-R011, DNG-R013
  test('DNG-TC-003 골드만 부족', async ({ page }) => {
    await applyQaSettings(page, { level: 31, gold: 99, remaining: 2 });

    // 던전 입장 버튼을 한 번 누른다.
    await page.getByTestId('enter-dungeon').click();
    await expectFailure(page, goldShortage, 99, 2);
  });

  // DNG-R007, DNG-R010, DNG-R011, DNG-R013
  test('DNG-TC-004 입장 횟수만 소진', async ({ page }) => {
    await applyQaSettings(page, { level: 31, gold: 101, remaining: 0 });

    // 던전 입장 버튼을 한 번 누른다.
    await page.getByTestId('enter-dungeon').click();
    await expectFailure(page, entriesExhausted, 101, 0);
  });

  // DNG-R008, DNG-R010, DNG-R011, DNG-R013, DNG-R014
  test('DNG-TC-005 레벨과 골드 부족', async ({ page }) => {
    await applyQaSettings(page, { level: 29, gold: 99, remaining: 2 });

    // 던전 입장 버튼을 한 번 누른다.
    await page.getByTestId('enter-dungeon').click();
    await expectFailure(page, levelShortage, 99, 2);
  });

  // DNG-R008, DNG-R010, DNG-R011, DNG-R013, DNG-R014
  test('DNG-TC-006 레벨 부족 및 입장 횟수 소진', async ({ page }) => {
    await applyQaSettings(page, { level: 29, gold: 101, remaining: 0 });

    // 던전 입장 버튼을 한 번 누른다.
    await page.getByTestId('enter-dungeon').click();
    await expectFailure(page, levelShortage, 101, 0);
  });

  // DNG-R009, DNG-R010, DNG-R011, DNG-R013, DNG-R014
  test('DNG-TC-007 골드 부족 및 입장 횟수 소진', async ({ page }) => {
    await applyQaSettings(page, { level: 31, gold: 99, remaining: 0 });

    // 던전 입장 버튼을 한 번 누른다.
    await page.getByTestId('enter-dungeon').click();
    await expectFailure(page, goldShortage, 99, 0);
  });

  // DNG-R008, DNG-R010, DNG-R011, DNG-R013, DNG-R014
  test('DNG-TC-008 세 조건 모두 미충족', async ({ page }) => {
    await applyQaSettings(page, { level: 29, gold: 99, remaining: 0 });

    // 던전 입장 버튼을 한 번 누른다.
    await page.getByTestId('enter-dungeon').click();
    await expectFailure(page, levelShortage, 99, 0);
  });

  // DNG-R002, DNG-R003, DNG-R004, DNG-R005, DNG-R006, DNG-R012
  test('DNG-TC-009 최소 조건을 초과한 정상 입장', async ({ page }) => {
    await applyQaSettings(page, { level: 31, gold: 101, remaining: 2 });

    // 던전 입장 버튼을 한 번 누른다.
    await page.getByTestId('enter-dungeon').click();
    await expectSuccess(page, 1, 1);
  });

  // DNG-R001, DNG-R004, DNG-R005, DNG-R006, DNG-R007, DNG-R010, DNG-R011, DNG-R012, DNG-R013
  test('DNG-TC-010 최대 3회 입장 후 네 번째 시도', async ({ page }) => {
    // 기본값으로 초기화한 뒤 입장 전 최대 횟수와 기본 잔여 횟수를 각각 확인한다.
    await resetQaSettings(page);
    await expect.soft(page.getByTestId('max-entries')).toHaveText('3');
    await expect.soft(page.getByTestId('remaining-entries')).toHaveText('3');

    const enter = page.getByTestId('enter-dungeon');

    // 1회차 입장을 시도한다.
    await enter.click();
    await expectSuccess(page, 900, 2);

    // 1회차 결과를 확인한 뒤 2회차 입장을 시도한다.
    await enter.click();
    await expectSuccess(page, 800, 1);

    // 2회차 결과를 확인한 뒤 3회차 입장을 시도한다.
    await enter.click();
    await expectSuccess(page, 700, 0);

    // 레벨과 골드가 충분한 상태로 설정 변경 없이 4회차 입장을 시도한다.
    await expect(page.getByTestId('character-level')).toHaveText('30');
    await expect(page.getByTestId('player-gold')).toHaveText('700');
    await enter.click();
    await expectFailure(page, entriesExhausted, 700, 0);
  });
});
