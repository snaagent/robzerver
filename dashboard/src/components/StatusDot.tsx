interface StatusDotProps {
  connected: boolean;
}

export function StatusDot({ connected }: StatusDotProps) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <div style={{
        width: 8,
        height: 8,
        borderRadius: '50%',
        background: connected ? '#22c55e' : '#ef4444',
        animation: connected ? 'pulse 2s infinite' : 'none',
      }} />
      <span style={{ fontSize: '0.85rem', color: '#888' }}>
        {connected ? 'Connected — Live' : 'Disconnected'}
      </span>
    </div>
  );
}
