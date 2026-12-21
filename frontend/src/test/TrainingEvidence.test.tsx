import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { TrainingEvidence } from '../components/TrainingEvidence';

it('preserves missing metrics and zero loss while switching charts', () => {
  render(<TrainingEvidence data={{ checks: { min_f1: null, min_availability: false }, ppo: { f1: null },
    learning_curve: [1, 2].map(i => ({ steps: 128 * i, loss: 0, reward: -i, approx_kl: null,
      entropy_loss: null, value_loss: null })) }} />);
  expect(screen.getByText('Thiếu dữ liệu')).toBeVisible();
  expect(screen.getByText('Chưa đạt')).toBeVisible();
  fireEvent.change(screen.getByLabelText('Chỉ số huấn luyện'), { target: { value: 'loss' } });
  expect(screen.getByRole('img', { name: 'Loss' })).toBeVisible();
  expect(screen.getByText(/Giá trị cuối 0/)).toBeVisible();
  expect(decodeURIComponent(screen.getByRole('link').getAttribute('href') ?? '')).toContain('256,-2,0,,,');
});

it('displays availability, repeat rate, and handles zero-step points without NaN', () => {
  const { container } = render(
    <TrainingEvidence
      data={{
        ppo: { f1: 0.2, mean_availability: 0.85, miss_rate: 0.4, repeat_rate: 0.91 },
        baseline_rules: { f1: 0.1, mean_availability: 0.8, miss_rate: 0.5 },
        availability_delta_vs_baseline: 0.05,
        learning_curve: [
          { steps: 0, reward: -1, loss: 0.5, value_loss: 0.1, entropy_loss: -0.2, approx_kl: 0.01 },
          { steps: 0, reward: -0.5, loss: 0.4, value_loss: 0.1, entropy_loss: -0.2, approx_kl: 0.01 },
        ],
      }}
    />,
  );
  expect(screen.getByText(/Khả dụng PPO 0.85 · Khả dụng luật 0.8 · Δ Khả dụng 0.05 · Lặp đề xuất 0.91/)).toBeVisible();
  const poly = container.querySelector('polyline');
  expect(poly?.getAttribute('points')).not.toContain('NaN');
});
