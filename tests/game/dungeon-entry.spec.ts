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
  // 기존 실패 사유 및 우선순위 규칙에 따라 다른 두 사유가 표시되지 않는지 확인한다.
  for (const otherReason of [levelShortage, goldShortage, entriesExhausted]) {
    if (otherReason === reason) continue;
    await expect.soft(result.filter({ hasText: otherReason })).not.toBeVisible();
  }
  await expect.soft(page.getByTestId('player-gold')).toHaveText(String(gold));
  await expect.soft(page.getByTestId('remaining-entries')).toHaveText(String(remaining));
}

test.describe('던전 입장 시스템 v1.1', () => {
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
  test('DNG-TC-010 최대 5회 입장 후 여섯 번째 시도', async ({ page }) => {
    // 각 회차의 상태 차이를 기록할 수 있도록 소프트 검증의 대기 시간을 확보한다.
    test.setTimeout(90_000);

    // 초기화 전에 기본값과 다른 상태를 적용하고 화면의 세 값을 확인한다.
    await applyQaSettings(page, { level: 29, gold: 99, remaining: 1 });

    // 기본값으로 초기화한 뒤 입장 전 최대 횟수와 기본 잔여 횟수를 각각 확인한다.
    await resetQaSettings(page);
    await expect.soft(page.getByTestId('max-entries')).toHaveText('5');
    await expect.soft(page.getByTestId('remaining-entries')).toHaveText('5');

    const enter = page.getByTestId('enter-dungeon');

    // 1회차 입장을 시도한다.
    await enter.click();
    await expectSuccess(page, 900, 4);

    // 1회차 결과를 확인한 뒤 2회차 입장을 시도한다.
    await enter.click();
    await expectSuccess(page, 800, 3);

    // 2회차 결과를 확인한 뒤 3회차 입장을 시도한다.
    await enter.click();
    await expectSuccess(page, 700, 2);

    // 3회차 결과를 확인한 뒤 4회차 입장을 시도한다.
    await enter.click();
    await expectSuccess(page, 600, 1);

    // 4회차 결과를 확인한 뒤 5회차 입장을 시도한다.
    await enter.click();
    await expectSuccess(page, 500, 0);

    // 5회차 결과를 확인한 뒤 설정 변경 없이 6회차 입장을 시도한다.
    await expect.soft(page.getByTestId('character-level')).toHaveText('30');
    await enter.click();
    await expectFailure(page, entriesExhausted, 500, 0);
  });
});
