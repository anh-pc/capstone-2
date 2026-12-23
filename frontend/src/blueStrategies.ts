export const strategies: Record<string, string> = {
  active: 'Theo cấu hình L5 đang hoạt động',
  rank: 'Rank · Ưu tiên bất thường',
  selective: 'Rank + Memory chọn lọc',
  idle: 'Idle · Phục hồi khi rảnh',
  recover: 'Recover · Ưu tiên phục hồi dịch vụ',
};

export function strategyLabel(snapshot: Record<string, unknown> | undefined): string {
  const strategy = snapshot?.blue_strategy;
  return typeof strategy === 'string' && Object.prototype.hasOwnProperty.call(strategies, strategy)
    ? strategies[strategy]
    : strategies.active;
}
