import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { TrainingPage } from '../pages/TrainingPage';

const apiRequestMock = vi.fn();

vi.mock('../api/client', () => ({
  apiRequest: (...args: unknown[]) => apiRequestMock(...args),
}));

vi.mock('../hooks/useAuth', () => ({
  useAuth: () => ({
    user: { id: 'u-admin', username: 'admin1', role: 'admin', is_active: true },
    loading: false,
    login: vi.fn(),
    logout: vi.fn(),
  }),
}));

vi.mock('../components/TrainingEvidence', () => ({
  TrainingEvidence: () => <div data-testid="training-evidence" />,
}));

describe('TrainingPage admin promotion confirmation workflow', () => {
  beforeEach(() => {
    apiRequestMock.mockReset();
    apiRequestMock.mockImplementation(async (path: string, options?: RequestInit) => {
      if (path === '/api/v1/training-jobs') {
        return [];
      }
      if (path === '/api/v1/models') {
        return {
          active_model_id: null,
          status_label: 'Chưa huấn luyện',
          items: [
            {
              id: 'mdl-v1',
              status: 'validated',
              seed: 42,
              use_memory: true,
              checksum: 'a'.repeat(64),
              validation_metrics: { ppo: { f1: 0.4, mean_availability: 0.8 } },
            },
          ],
        };
      }
      if (path === '/api/v1/models/mdl-v1/promote' && options?.method === 'POST') {
        return { id: 'mdl-v1', status: 'active' };
      }
      return {};
    });
  });

  it('requires confirmation and audit reason before promoting checkpoint', async () => {
    render(<TrainingPage />);

    const openBtn = await screen.findByRole('button', { name: 'Duyệt kích hoạt' });
    fireEvent.click(openBtn);

    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByText('Xác nhận duyệt kích hoạt checkpoint')).toBeInTheDocument();
    expect(within(dialog).getByText(/System Layers L5 đặt mode = ppo/)).toBeInTheDocument();

    const confirmBtn = within(dialog).getByRole('button', { name: 'Duyệt kích hoạt' });
    expect(confirmBtn).toBeDisabled();

    const reasonInput = within(dialog).getByLabelText('Lý do phê duyệt');
    fireEvent.change(reasonInput, { target: { value: 'x' } });
    expect(confirmBtn).toBeDisabled();

    fireEvent.change(reasonInput, { target: { value: 'Đạt tiêu chí validation nội bộ' } });
    expect(confirmBtn).not.toBeDisabled();

    fireEvent.click(confirmBtn);

    await waitFor(() => {
      expect(apiRequestMock).toHaveBeenCalledWith(
        '/api/v1/models/mdl-v1/promote',
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ reason: 'Đạt tiêu chí validation nội bộ' }),
        }),
      );
    });

    expect(
      await screen.findByText('Đã duyệt kích hoạt checkpoint mdl-v1.'),
    ).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('cancels promotion dialog on Escape without calling promote endpoint', async () => {
    render(<TrainingPage />);

    const openBtn = await screen.findByRole('button', { name: 'Duyệt kích hoạt' });
    fireEvent.click(openBtn);
    expect(screen.getByRole('dialog')).toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(apiRequestMock).not.toHaveBeenCalledWith(
      '/api/v1/models/mdl-v1/promote',
      expect.anything(),
    );
  });
});
