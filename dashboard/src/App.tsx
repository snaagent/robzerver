import { useState } from 'react';
import { useWebSocket } from './hooks/useWebSocket';
import { StatusDot } from './components/StatusDot';
import { Overview } from './pages/Overview';
import { Topics } from './pages/Topics';
import { Incidents } from './pages/Incidents';
import './App.css';

type Page = 'overview' | 'topics' | 'incidents';

function App() {
  const { data, connected } = useWebSocket();
  const [page, setPage] = useState<Page>('overview');

  return (
    <div className="app">
      {/* Nav */}
      <nav className="nav">
        <div className="nav-inner">
          <div className="nav-logo">
            Rob<span className="accent">zerver</span>
          </div>
          <div className="nav-links">
            {(['overview', 'topics', 'incidents'] as Page[]).map((p) => (
              <button
                key={p}
                className={`nav-link ${page === p ? 'active' : ''}`}
                onClick={() => setPage(p)}
              >
                {p.charAt(0).toUpperCase() + p.slice(1)}
              </button>
            ))}
          </div>
          <StatusDot connected={connected} />
        </div>
      </nav>

      {/* Content */}
      <main className="content">
        {page === 'overview' && <Overview data={data} />}
        {page === 'topics' && <Topics data={data} />}
        {page === 'incidents' && <Incidents />}
      </main>
    </div>
  );
}

export default App;
