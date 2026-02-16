interface MetricCardProps {
  title: string;
  value: string | number;
  unit?: string;
  subtitle?: string;
  status?: 'ok' | 'warn' | 'error';
}

export function MetricCard({ title, value, unit, subtitle, status = 'ok' }: MetricCardProps) {
  const statusColor = {
    ok: '#22c55e',
    warn: '#eab308',
    error: '#ef4444',
  }[status];

  return (
    <div style={{
      background: '#141414',
      border: `1px solid ${status === 'ok' ? '#222' : statusColor}`,
      borderRadius: 12,
      padding: '20px 24px',
      transition: 'border-color 0.2s',
    }}>
      <div style={{
        fontSize: '0.8rem',
        textTransform: 'uppercase' as const,
        letterSpacing: '0.05em',
        color: statusColor,
        fontWeight: 600,
        marginBottom: 8,
      }}>
        {title}
      </div>
      <div style={{ fontSize: '2rem', fontWeight: 600, color: '#e0e0e0' }}>
        {value}
        {unit && <span style={{ fontSize: '1rem', color: '#888', marginLeft: 4 }}>{unit}</span>}
      </div>
      {subtitle && (
        <div style={{ fontSize: '0.8rem', color: '#666', marginTop: 4 }}>{subtitle}</div>
      )}
    </div>
  );
}
