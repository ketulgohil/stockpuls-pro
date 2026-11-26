import { Routes, Route } from 'react-router-dom';

function App() {
  return (
    <Routes>
      <Route path="/" element={<div className="min-h-screen bg-background text-foreground">StockPulse Pro</div>} />
    </Routes>
  );
}

export default App;