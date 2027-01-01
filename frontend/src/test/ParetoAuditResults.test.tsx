import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ParetoAuditResults } from '../components/ParetoAuditResults';

const apiRequestTextMock = vi.fn();

vi.mock('../api/client', () => ({
  apiRequestText: (...args: unknown[]) => apiRequestTextMock(...args),
}));

const fixtureData = {
  suite: 'pareto_audit',
  mode_label: 'Simulation / Mô phỏng',
  criteria_unmodified: {
    min_f1: 0.15,
    min_availability: 0.65,
    max_f1_drop_vs_baseline: 0.35,
  },
  counterfactual_ceiling: [
    {
      id: 'cf_passive_monitor',
      description: 'Không phản ứng (luôn MONITOR)',
      f1: null,
      f1_missing_reason: 'no_predicted_positives',
      mean_availability: 0.5582,
      miss_rate: 1.0,
      gate_passed: false,
      l7_availability_causes: {
        services: {
          portal: { mean_capacity: 0.4134 },
          core_api: { mean_capacity: 0.505 },
        },
      },
    },
  ],
  pareto_summary: [
    {
      candidate: 'ppo_warm_rank',
      seeds_count: 5,
      f1_valid: 5,
      f1_mean: 0.2178,
      f1_std: 0.017,
      availability_mean: 0.5181,
      availability_std: 0.0375,
      miss_rate_mean: 0.3631,
      fpr_mean: 0.0012,
      gate_passed_count: 0,
      f1_missing_seeds: [],
    },
    {
      candidate: 'ppo_warm_recover_H1',
      seeds_count: 5,
      f1_valid: 5,
      f1_mean: 0.2025,
      f1_std: 0.0148,
      availability_mean: 0.5616,
      availability_std: 0.0532,
      miss_rate_mean: 0.3853,
      fpr_mean: 0.0005,
      gate_passed_count: 0,
      f1_missing_seeds: [],
    },
  ],
  paired_differences: {
    mean_availability: {
      bootstrap_ci95: [0.0134, 0.0736],
    },
  },
  hypothesis_H1_verdict: {
    availability_delta_mean: 0.0435,
    f1_delta_mean: -0.0153,
    gate_passed_seeds: 0,
    total_seeds: 5,
    outcome: 'improved_availability_still_below_gate',
  },
  memory_sensitivity: [
    {
      top_k: 3,
      min_similarity: 0.72,
      retrieved_rate: 0.9387,
      action_changed_rate: 0.3225,
      outcome_improved_rate: 0.1,
      outcome_degraded_rate: 0.7,
      false_alarm_introduced: 106,
      disruption_escalated: 128,
    },
  ],
  memory_stratum_conclusions: {
    benign_only: {
      ticks: 330,
      hits: 296,
      changed: 147,
      retrieved_rate: 0.897,
      action_changed_rate: 0.4455,
      conclusion: 'Có truy xuất và đổi đề xuất nhưng cần đối chiếu kết quả độc lập',
    },
  },
};

describe('ParetoAuditResults', () => {
  const createObjectURLSpy = vi.fn(() => 'blob:mock-svg');
  const revokeObjectURLSpy = vi.fn();

  beforeEach(() => {
    apiRequestTextMock.mockReset();
    apiRequestTextMock.mockResolvedValue('<svg xmlns="http://www.w3.org/2000/svg"></svg>');
    vi.stubGlobal('URL', {
      ...URL,
      createObjectURL: createObjectURLSpy,
      revokeObjectURL: revokeObjectURLSpy,
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders simulation badge, counterfactual N/A, Pareto H1 verdict, AC20 threshold, and SVG figures', async () => {
    const { unmount } = render(<ParetoAuditResults expId="pareto-research-test" data={fixtureData} />);

    expect(screen.getByText('Simulation / Mô phỏng')).toBeVisible();
    expect(screen.getByText(/min_availability ≥ 0.65/)).toBeVisible();
    expect(screen.getByText(/N\/A \(no_predicted_positives\)/)).toBeVisible();
    expect(screen.getByText('ppo_warm_recover_H1')).toBeVisible();
    expect(screen.getByText('improved_availability_still_below_gate')).toBeVisible();
    expect(screen.getByText(/benign_only/)).toBeVisible();

    await waitFor(() => {
      expect(screen.getByAltText('Biểu đồ Pareto validation')).toBeVisible();
      expect(screen.getByAltText('Đường cong ngưỡng bộ nhớ')).toBeVisible();
    });
    expect(apiRequestTextMock).toHaveBeenCalledWith(
      '/api/v1/experiments/pareto-research-test/figure?index=0',
    );
    expect(apiRequestTextMock).toHaveBeenCalledWith(
      '/api/v1/experiments/pareto-research-test/figure?index=1',
    );
    unmount();
    expect(revokeObjectURLSpy).toHaveBeenCalledTimes(2);
  });
});
