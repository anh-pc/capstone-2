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
