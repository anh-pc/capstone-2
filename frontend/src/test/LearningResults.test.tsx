import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { LearningResults } from '../components/LearningResults';

it('separates no change from missing observations', () => {
  const row = { seed: 10, split: 'test_novel', group: 'all', ticks: 9, hits: 4, changed: 1, changed_on_hit: 0 };
  render(<LearningResults data={{ same_state_memory: [row, { ...row, group: 'repeated_anomaly', ticks: 0, hits: 0, changed: 0 }] }} />);
  expect(screen.getByText('0/4 · 0.0%')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Chọn nhóm đối chứng'), { target: { value: '1' } });
  expect(screen.getByText(/Không có sự kiện thuộc nhóm/)).toBeInTheDocument();
});

it('labels retained checkpoint and rollback separately', () => {
  render(<LearningResults data={{ retained_round: 0, rounds: [
    { round: 1, parent: 0, timesteps: 512, memory_items: 3, f1: 0, mean_availability: 0.4, decision: 'rollback' }
  ] }} />);
  expect(screen.getByText('Giữ mốc 0')).toBeInTheDocument();
  expect(screen.getByText('Quay về mốc trước')).toBeInTheDocument();
});


it('switches validation evidence and exports all rounds', () => {
  const rounds = [0, 1].map(round => ({
    round, parent: null, timesteps: 256, memory_items: 0, f1: null, mean_availability: 1, decision: 'baseline',
    validation: {
      diagnostics: { defensive_proposals: 3, changed_defensive_actions: round,
        defensive_outcomes: { response_skipped: round }, proposals: { FLAG: 3 },
        no_actual_positives: true, no_predicted_positives: false },
      confusion_matrix: { tp: 0, fp: 3 - round, tn: 1, fn: 0 },
      memory_hit_rate: 0, miss_rate: null, total_ticks: 3, reward_per_tick: {}, episode_endings: [],
    },
  }));
  render(<LearningResults data={{ rounds, training_cooldown_penalty: 0 }} />);
  expect(screen.getByText(/Không có mẫu dương/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Chọn checkpoint'), { target: { value: '1' } });
  expect(screen.getByText('Bỏ qua do cooldown 1')).toBeInTheDocument();
  expect(decodeURIComponent(screen.getByText('Tải CSV').getAttribute('href') ?? '')).toContain('1,0,,1,,0,0,2,1,0,3,1');
});


it('reports nonbinding retrieval limits and preserves missing F1 in the CSV', () => {
  const validation = {
    peak_eligible: 1, total_ticks: 7, memory_hit_rate: 0, miss_rate: null, reward_per_tick: {}, episode_endings: [],
    confusion_matrix: { tp: 0, fp: 0, tn: 7, fn: 0 },
    diagnostics: { defensive_proposals: 0, changed_defensive_actions: 0, defensive_outcomes: {},
      proposals: {}, no_actual_positives: true, no_predicted_positives: true },
  };
  render(<LearningResults data={{ retained_round: 0, rounds: [
    { round: 0, parent: null, timesteps: 256, memory_items: 8, f1: null, mean_availability: 1,
      decision: 'baseline', validation },
  ], retrieval_budgets: [
    { limit: 4, limited_ticks: 0, total_ticks: 7, peak_eligible: 1, memory_hit_rate: 0,
      miss_rate: null, mean_availability: 1, f1: null },
  ] }} />);
  fireEvent.click(screen.getByText(/Giới hạn truy xuất bộ nhớ/));
  expect(screen.getByText(/Không có tick nào vượt giới hạn/)).toBeVisible();
  const csv = decodeURIComponent(screen.getByText('Tải CSV bộ nhớ').getAttribute('href') ?? '');
  expect(csv).toContain('all,0,7,1,,,0,,1');
  expect(csv).toContain('4,0,7,1,,,0,,1');
});

it('translates P0 terminal reward fields and memory status into Vietnamese', () => {
  const validation = {
    peak_eligible: 2,
    total_ticks: 10,
    memory_hit_rate: 0.2,
    miss_rate: 0.5,
    reward_per_tick: { protect: 0.5, unresolved: -0.1, early_loss: -0.2 },
    episode_endings: [],
    confusion_matrix: { tp: 1, fp: 0, tn: 8, fn: 1 },
    diagnostics: {
      defensive_proposals: 1,
      changed_defensive_actions: 0,
      defensive_outcomes: { executed: 1 },
      proposals: { RESTRICT_TEMP: 1 },
      no_actual_positives: false,
      no_predicted_positives: false,
    },
  };
  render(
    <LearningResults
      data={{
        retained_round: 0,
        rounds: [
          {
            round: 0,
            parent: null,
            timesteps: 256,
            memory_items: 2,
            f1: 0.5,
            mean_availability: 0.9,
            decision: 'baseline',
            memory_status: { verified: 1, conflicted: 1 },
            validation,
          },
        ],
      }}
    />,
  );
  expect(screen.getByText(/Sự cố mở cuối lượt -0.1/)).toBeVisible();
  expect(screen.getByText(/Xâm phạm sớm -0.2/)).toBeVisible();
  expect(screen.getByText(/Đã xác minh 1 · Mâu thuẫn 1/)).toBeVisible();
});
