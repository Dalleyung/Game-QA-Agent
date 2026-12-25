'use strict';

const MIN_LEVEL = 30;
const MAX_DAILY_ENTRIES = 5;
const ENTRY_COST = 100;
const DEFAULT_STATE = Object.freeze({ level: 30, gold: 1000, remaining: MAX_DAILY_ENTRIES });

const levelDisplay = document.getElementById('character-level');
const goldDisplay = document.getElementById('player-gold');
const remainingDisplay = document.getElementById('remaining-entries');
const levelInput = document.getElementById('qa-level');
const goldInput = document.getElementById('qa-gold');
const remainingInput = document.getElementById('qa-remaining');
const entryResult = document.getElementById('entry-result');
const qaResult = document.getElementById('qa-result');
const numberFormat = new Intl.NumberFormat('ko-KR');
let state = { ...DEFAULT_STATE };

document.getElementById('minimum-level').textContent = MIN_LEVEL;
document.getElementById('max-entries').textContent = MAX_DAILY_ENTRIES;
document.getElementById('entry-cost').textContent = ENTRY_COST;
remainingInput.max = MAX_DAILY_ENTRIES;

function renderState() {
  levelDisplay.textContent = numberFormat.format(state.level);
  goldDisplay.textContent = numberFormat.format(state.gold);
  remainingDisplay.textContent = state.remaining;
  levelInput.value = state.level;
  goldInput.value = state.gold;
  remainingInput.value = state.remaining;
}

function showNotice(element, message, outcome) {
  element.dataset.outcome = outcome;
  element.textContent = message;
}

function clearNotice(element) {
  element.textContent = '';
  delete element.dataset.outcome;
}

function getEntryFailure() {
  // DNG-R014: 레벨, 골드, 남은 횟수 순으로 판정한다.
  if (state.level < MIN_LEVEL) return `레벨이 부족합니다. 최소 레벨은 ${MIN_LEVEL}입니다.`;
  if (state.gold < ENTRY_COST) return `골드가 부족합니다. ${ENTRY_COST} Gold가 필요합니다.`;
  if (state.remaining === 0) return '남은 입장 횟수가 없습니다.';
  return '';
}

document.getElementById('enter-dungeon').addEventListener('click', () => {
  const failure = getEntryFailure();
  if (failure) {
    showNotice(entryResult, `입장 실패 · ${failure}`, 'error');
    return;
  }

  state.gold -= ENTRY_COST;
  state.remaining -= 1;
  renderState();
  clearNotice(qaResult);
  showNotice(entryResult, '입장 성공 · 심연의 유적에 입장했습니다.', 'success');
});

document.getElementById('qa-form').addEventListener('submit', (event) => {
  event.preventDefault();
  const level = levelInput.valueAsNumber;
  const gold = goldInput.valueAsNumber;
  const remaining = remainingInput.valueAsNumber;

  if (!Number.isSafeInteger(level) || level < 0 ||
      !Number.isSafeInteger(gold) || gold < 0 ||
      !Number.isInteger(remaining) || remaining < 0 || remaining > MAX_DAILY_ENTRIES) {
    showNotice(qaResult,
      `레벨과 골드는 0 이상의 안전한 정수, 남은 입장 횟수는 0~${MAX_DAILY_ENTRIES} 사이의 정수를 입력하세요.`,
      'error');
    return;
  }

  state = { level, gold, remaining };
  renderState();
  clearNotice(entryResult);
  showNotice(qaResult, 'QA 설정을 적용했습니다.', 'success');
});

document.getElementById('reset-data').addEventListener('click', () => {
  state = { ...DEFAULT_STATE };
  renderState();
  clearNotice(entryResult);
  showNotice(qaResult, '기본 테스트 데이터를 복구했습니다.', 'success');
});

renderState();
