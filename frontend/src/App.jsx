import React, { useState } from 'react';
import { Code2, FileText } from 'lucide-react';
import PlaygroundView from './components/PlaygroundView';
import RequestHistoryView from './components/RequestHistoryView';

export default function App() {
  const [activeTab, setActiveTab] = useState('playground');
  const tabs = [
    { id: 'playground', label: 'Solve a problem', icon: Code2 },
    { id: 'history', label: 'Execution history', icon: FileText },
  ];
  return (
    <div className="min-h-screen bg-app-bg text-ink-primary flex flex-col font-sans">
      <a href="#main-content" className="sr-only focus:not-sr-only focus:p-3">Skip to content</a>
      <header className="border-b border-app-border bg-white">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="py-5 flex items-center gap-3">
            <div aria-hidden="true" className="w-10 h-10 rounded-lg bg-blue-600 text-white flex items-center justify-center font-bold">IG</div>
            <div>
              <h1 className="text-lg font-bold">IntelliGate</h1>
              <p className="text-sm text-ink-secondary">Generate a solution. Check it against your tests.</p>
            </div>
          </div>
          <nav aria-label="Main navigation" className="flex flex-wrap gap-1">
            {tabs.map(({ id, label, icon: Icon }) => (
              <button key={id} type="button" onClick={() => setActiveTab(id)}
                aria-current={activeTab === id ? 'page' : undefined}
                className={`px-4 py-3 text-sm font-medium flex items-center gap-2 border-b-2 ${activeTab === id ? 'border-blue-600 text-blue-700' : 'border-transparent text-ink-secondary hover:text-ink-primary'}`}>
                <Icon className="w-4 h-4" aria-hidden="true" />{label}
              </button>
            ))}
          </nav>
        </div>
      </header>
      <main id="main-content" className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6">
        {activeTab === 'playground' ? <PlaygroundView /> : <RequestHistoryView onNavigate={setActiveTab} />}
      </main>
      <footer className="border-t border-app-border bg-white px-4 py-4 text-sm text-ink-secondary text-center">
        Passing the supplied tests does not guarantee correctness for every input.
      </footer>
    </div>
  );
}
