import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { JobsPage } from './pages/JobsPage';
import './main.css';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <JobsPage />
  </StrictMode>,
);
