import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { SvgLineChart } from '../components/SvgLineChart';

describe('CyberImmune UI core components', () => {
  it('renders empty state when SVG chart has no data', () => {
    render(<SvgLineChart title="Availability" points={[]} />);
    expect(screen.getByText(/Chưa có dữ liệu/)).toBeInTheDocument();
  });

  it('renders SVG polyline when chart receives points', () => {
    render(
      <SvgLineChart
        title="Availability"
        points={[
          { xLabel: 'Tick 0', value: 1.0 },
          { xLabel: 'Tick 1', value: 0.8 },
        ]}
      />,
    );
    expect(screen.getByRole('img', { name: 'Availability' })).toBeInTheDocument();
  });

  it('renders ConfirmDialog when open', () => {
    render(
      <ConfirmDialog
        open
        title="Xác nhận Rollback"
        message="Tạo phiên bản mới từ v1"
        onConfirm={() => {}}
        onCancel={() => {}}
      />,
    );
    const dialog = screen.getByRole('dialog');
    expect(dialog).toBeInTheDocument();
    expect(dialog).toHaveAttribute('aria-describedby', 'confirm-message');
    expect(screen.getByText('Xác nhận Rollback')).toBeInTheDocument();
  });

  it('closes ConfirmDialog on Escape, renders children, and honors confirmDisabled', () => {
    const onCancel = vi.fn();
    const onConfirm = vi.fn();
    render(
      <ConfirmDialog
        open
        title="Xác nhận duyệt"
        message="Cần lý do"
        confirmLabel="Thực hiện"
        confirmDisabled
        onConfirm={onConfirm}
        onCancel={onCancel}
      >
        <div data-testid="extra-child">Nội dung bổ sung</div>
      </ConfirmDialog>,
    );

    expect(screen.getByTestId('extra-child')).toHaveTextContent('Nội dung bổ sung');
    expect(screen.getByRole('button', { name: 'Thực hiện' })).toBeDisabled();

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
  });
});
