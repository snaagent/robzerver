import { MetricCard } from '../components/MetricCard';
import type { WSData } from '../hooks/useWebSocket';

interface Props {
  data: WSData | null;
}

function getMetric(data: WSData | null, name: string): number | null {
  if (!data?.metrics?.[name]) return null;
  return data.metrics[name].value;
}

function getStatus(value: number | null, warnThreshold: number, errorThreshold: number): 'ok' | 'warn' | 'error' {
  if (value === null) return 'ok';
  if (value >= errorThreshold) return 'error';
  if (value >= warnThreshold) return 'warn';
  return 'ok';
}

export function Overview({ data }: Props) {
  const cpu = getMetric(data, 'cpu_percent');
  const mem = getMetric(data, 'memory_percent');
  const memUsed = getMetric(data, 'memory_used_mb');
  const memTotal = getMetric(data, 'memory_total_mb');
  const disk = getMetric(data, 'disk_percent');
  const diskFree = getMetric(data, 'disk_free_gb');
  const load1 = getMetric(data, 'load_avg_1min');
  const swap = getMetric(data, 'swap_percent');
  const procs = getMetric(data, 'process_count');
  const topicCount = data?.topics?.length ?? 0;
  const bbMessages = data?.blackbox?.buffer_messages ?? 0;
  const bbSpan = data?.blackbox?.buffer_time_span ?? 0;
  const bbIncidents = data?.blackbox?.total_incidents_saved ?? 0;
  const bbRecording = data?.blackbox?.recording_post ?? false;

  return (
    <div>
      <h2 style={{ fontSize: '1.5rem', fontWeight: 600, marginBottom: 24 }}>System Overview</h2>

      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
        gap: 16,
        marginBottom: 32,
      }}>
        <MetricCard
          title="CPU"
          value={cpu !== null ? cpu.toFixed(1) : '--'}
          unit="%"
          subtitle={load1 !== null ? `Load: ${load1.toFixed(2)}` : undefined}
          status={getStatus(cpu, 70, 90)}
        />
        <MetricCard
          title="Memory"
          value={mem !== null ? mem.toFixed(1) : '--'}
          unit="%"
          subtitle={memUsed && memTotal ? `${(memUsed / 1024).toFixed(1)} / ${(memTotal / 1024).toFixed(1)} GB` : undefined}
          status={getStatus(mem, 80, 95)}
        />
        <MetricCard
          title="Disk"
          value={disk !== null ? disk.toFixed(1) : '--'}
          unit="%"
          subtitle={diskFree !== null ? `${diskFree.toFixed(0)} GB free` : undefined}
          status={getStatus(disk, 80, 95)}
        />
        <MetricCard
          title="Swap"
          value={swap !== null ? swap.toFixed(1) : '--'}
          unit="%"
          status={getStatus(swap, 50, 80)}
        />
      </div>

      <h2 style={{ fontSize: '1.5rem', fontWeight: 600, marginBottom: 24 }}>ROS2 & Blackbox</h2>

      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
        gap: 16,
        marginBottom: 32,
      }}>
        <MetricCard
          title="ROS2 Topics"
          value={topicCount}
          subtitle={topicCount > 0 ? 'Auto-discovered' : 'No ROS2 detected'}
          status={topicCount > 0 ? 'ok' : 'warn'}
        />
        <MetricCard
          title="Blackbox Buffer"
          value={bbMessages}
          subtitle={`${bbSpan.toFixed(0)}s of data buffered`}
        />
        <MetricCard
          title="Incidents"
          value={bbIncidents}
          subtitle={bbRecording ? 'Recording post-trigger...' : 'Ready'}
          status={bbRecording ? 'warn' : 'ok'}
        />
        <MetricCard
          title="Processes"
          value={procs !== null ? procs : '--'}
        />
      </div>

      {/* Per-core CPU */}
      {data?.metrics && (
        <>
          <h2 style={{ fontSize: '1.5rem', fontWeight: 600, marginBottom: 24 }}>CPU Cores</h2>
          <div style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))',
            gap: 8,
          }}>
            {Object.entries(data.metrics)
              .filter(([k]) => k.startsWith('cpu_percent_core'))
              .sort(([a], [b]) => a.localeCompare(b, undefined, { numeric: true }))
              .map(([key, metric]) => (
                <div key={key} style={{
                  background: '#141414',
                  border: '1px solid #222',
                  borderRadius: 8,
                  padding: '12px 16px',
                }}>
                  <div style={{ fontSize: '0.7rem', color: '#888', marginBottom: 4 }}>
                    {key.replace('cpu_percent_core', 'Core ')}
                  </div>
                  <div style={{ position: 'relative', height: 6, background: '#222', borderRadius: 3 }}>
                    <div style={{
                      position: 'absolute',
                      left: 0,
                      top: 0,
                      height: '100%',
                      width: `${Math.min(metric.value, 100)}%`,
                      background: metric.value > 90 ? '#ef4444' : metric.value > 70 ? '#eab308' : '#22c55e',
                      borderRadius: 3,
                      transition: 'width 0.3s',
                    }} />
                  </div>
                  <div style={{ fontSize: '0.8rem', color: '#e0e0e0', marginTop: 4 }}>
                    {metric.value.toFixed(0)}%
                  </div>
                </div>
              ))}
          </div>
        </>
      )}
    </div>
  );
}
