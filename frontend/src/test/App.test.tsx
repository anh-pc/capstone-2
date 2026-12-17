import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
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
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText('Xác nhận Rollback')).toBeInTheDocument();
  });
});
