import { useState, useEffect, useCallback } from 'react';

interface Incident {
  id: string;
  timestamp: number;
  trigger_rule: string;
  severity: string;
  description: string;
  mcap_path: string | null;
  resolved: number;
}

interface Event {
  id: number;
  timestamp: number;
  source: string;
  severity: string;
  message: string;
  data: string;
}

export function Incidents() {
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [events, setEvents] = useState<Event[]>([]);
  const [triggerStatus, setTriggerStatus] = useState<string>('');

  const fetchData = useCallback(() => {
    fetch('/api/incidents').then(r => r.json()).then(setIncidents).catch(() => {});
    fetch('/api/events?limit=50').then(r => r.json()).then(setEvents).catch(() => {});
  }, []);

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 5000);
    return () => clearInterval(interval);
  }, [fetchData]);

  const triggerBlackbox = async () => {
    setTriggerStatus('Triggering...');
    try {
      const res = await fetch('/api/blackbox/trigger', { method: 'POST' });
      const data = await res.json();
      setTriggerStatus(`Triggered: ${data.incident_id || data.status}`);
      setTimeout(fetchData, 2000);
    } catch {
      setTriggerStatus('Failed to trigger');
    }
    setTimeout(() => setTriggerStatus(''), 5000);
  };

  const forceSave = async () => {
    setTriggerStatus('Saving...');
    try {
      const res = await fetch('/api/blackbox/save', { method: 'POST' });
      const data = await res.json();
      setTriggerStatus(`Saved: ${data.incident_id}`);
      setTimeout(fetchData, 1000);
    } catch {
      setTriggerStatus('Failed to save');
    }
    setTimeout(() => setTriggerStatus(''), 5000);
  };

  const formatTime = (ts: number) => {
    return new Date(ts * 1000).toLocaleString();
  };

  const severityColor: Record<string, string> = {
    info: '#22c55e',
    warning: '#eab308',
    error: '#ef4444',
    critical: '#ef4444',
  };

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <div>
          <h2 style={{ fontSize: '1.5rem', fontWeight: 600 }}>Incidents & Events</h2>
          <p style={{ color: '#888', fontSize: '0.9rem', marginTop: 4 }}>
            {incidents.length} incidents, {events.length} events
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          {triggerStatus && (
            <span style={{ fontSize: '0.85rem', color: '#22c55e' }}>{triggerStatus}</span>
          )}
          <button onClick={triggerBlackbox} style={btnStyle}>Trigger Blackbox</button>
          <button onClick={forceSave} style={{ ...btnStyle, background: '#1a1a1a', border: '1px solid #333' }}>
            Force Save
          </button>
        </div>
      </div>

      {/* Incidents */}
      <h3 style={{ fontSize: '1.1rem', fontWeight: 600, marginBottom: 16, color: '#e0e0e0' }}>
        Incidents ({incidents.length})
      </h3>

      {incidents.length === 0 ? (
        <div style={{
          background: '#141414',
          border: '1px solid #222',
          borderRadius: 12,
          padding: '32px 24px',
          textAlign: 'center' as const,
          color: '#555',
          marginBottom: 32,
        }}>
          No incidents recorded yet. Use "Trigger Blackbox" or configure rules.
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column' as const, gap: 8, marginBottom: 32 }}>
          {incidents.map((inc) => (
            <div key={inc.id} style={{
              background: '#141414',
              border: '1px solid #222',
              borderRadius: 8,
              padding: '16px 20px',
            }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                  <span style={{
                    padding: '2px 8px',
                    borderRadius: 4,
                    fontSize: '0.75rem',
                    fontWeight: 600,
                    textTransform: 'uppercase' as const,
                    background: `${severityColor[inc.severity]}22`,
                    color: severityColor[inc.severity] || '#888',
                    border: `1px solid ${severityColor[inc.severity] || '#333'}44`,
                  }}>
                    {inc.severity}
                  </span>
                  <span style={{ fontFamily: 'monospace', fontSize: '0.85rem', color: '#e0e0e0' }}>
                    {inc.id}
                  </span>
                </div>
                <span style={{ fontSize: '0.8rem', color: '#666' }}>{formatTime(inc.timestamp)}</span>
              </div>
              <div style={{ marginTop: 8, fontSize: '0.9rem', color: '#aaa' }}>{inc.description}</div>
              <div style={{ marginTop: 8, display: 'flex', gap: 16, fontSize: '0.8rem', color: '#666' }}>
                <span>Rule: {inc.trigger_rule}</span>
                {inc.mcap_path && <span>File: {inc.mcap_path}</span>}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Events */}
      <h3 style={{ fontSize: '1.1rem', fontWeight: 600, marginBottom: 16, color: '#e0e0e0' }}>
        Recent Events ({events.length})
      </h3>

      <div style={{ display: 'flex', flexDirection: 'column' as const, gap: 2 }}>
        {events.map((evt) => (
          <div key={evt.id} style={{
            display: 'grid',
            gridTemplateColumns: '80px 100px 1fr',
            gap: 12,
            padding: '10px 16px',
            background: '#141414',
            borderBottom: '1px solid #1a1a1a',
            fontSize: '0.85rem',
          }}>
            <span style={{
              color: severityColor[evt.severity] || '#888',
              fontWeight: 600,
              textTransform: 'uppercase' as const,
              fontSize: '0.75rem',
            }}>
              {evt.severity}
            </span>
            <span style={{ color: '#666', fontSize: '0.8rem' }}>
              {new Date(evt.timestamp * 1000).toLocaleTimeString()}
            </span>
            <span style={{ color: '#aaa' }}>{evt.message}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

const btnStyle: React.CSSProperties = {
  padding: '8px 16px',
  background: '#22c55e',
  color: '#000',
  border: 'none',
  borderRadius: 8,
  fontWeight: 600,
  fontSize: '0.85rem',
  cursor: 'pointer',
};
