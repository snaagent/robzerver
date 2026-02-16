import type { WSData } from '../hooks/useWebSocket';

interface Props {
  data: WSData | null;
}

export function Topics({ data }: Props) {
  const topics = data?.topics ?? [];

  // Also show topic frequency metrics from system metrics
  const topicMetrics = data?.metrics
    ? Object.entries(data.metrics)
        .filter(([k]) => k.startsWith('topic_hz:'))
        .map(([k, v]) => ({
          name: k.replace('topic_hz:', ''),
          frequency: v.value,
        }))
    : [];

  const allTopics = topics.length > 0 ? topics : topicMetrics.map(t => ({
    name: t.name,
    msg_type: 'unknown',
    frequency: t.frequency,
    message_count: 0,
    last_received: 0,
  }));

  return (
    <div>
      <h2 style={{ fontSize: '1.5rem', fontWeight: 600, marginBottom: 8 }}>ROS2 Topics</h2>
      <p style={{ color: '#888', fontSize: '0.9rem', marginBottom: 24 }}>
        {allTopics.length > 0
          ? `${allTopics.length} topics discovered`
          : 'No ROS2 topics detected. Make sure ROS2 is running.'}
      </p>

      {allTopics.length === 0 ? (
        <div style={{
          background: '#141414',
          border: '1px solid #222',
          borderRadius: 12,
          padding: '48px 24px',
          textAlign: 'center' as const,
          color: '#555',
        }}>
          <div style={{ fontSize: '2rem', marginBottom: 12 }}>No Topics</div>
          <p>ROS2 collector is not connected. Topics will appear here when ROS2 is available.</p>
          <p style={{ marginTop: 12, fontSize: '0.85rem' }}>
            System metrics are still being collected and shown on the Overview page.
          </p>
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column' as const, gap: 2 }}>
          {/* Header */}
          <div style={{
            display: 'grid',
            gridTemplateColumns: '2fr 1.5fr 100px 100px',
            gap: 16,
            padding: '12px 20px',
            fontSize: '0.75rem',
            textTransform: 'uppercase' as const,
            letterSpacing: '0.05em',
            color: '#888',
            fontWeight: 600,
          }}>
            <div>Topic</div>
            <div>Message Type</div>
            <div>Frequency</div>
            <div>Messages</div>
          </div>

          {allTopics
            .sort((a, b) => a.name.localeCompare(b.name))
            .map((topic) => (
              <div
                key={topic.name}
                style={{
                  display: 'grid',
                  gridTemplateColumns: '2fr 1.5fr 100px 100px',
                  gap: 16,
                  padding: '14px 20px',
                  background: '#141414',
                  borderBottom: '1px solid #1a1a1a',
                  fontSize: '0.9rem',
                }}
              >
                <div style={{ color: '#e0e0e0', fontFamily: 'monospace', fontWeight: 500 }}>
                  {topic.name}
                </div>
                <div style={{ color: '#888', fontFamily: 'monospace', fontSize: '0.8rem' }}>
                  {topic.msg_type}
                </div>
                <div style={{
                  color: topic.frequency > 0 ? '#22c55e' : '#ef4444',
                  fontFamily: 'monospace',
                  fontWeight: 600,
                }}>
                  {topic.frequency.toFixed(1)} Hz
                </div>
                <div style={{ color: '#888', fontFamily: 'monospace' }}>
                  {topic.message_count.toLocaleString()}
                </div>
              </div>
            ))}
        </div>
      )}
    </div>
  );
}
