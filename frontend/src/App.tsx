import React, { Suspense, lazy } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { AuthProvider, useAuth } from './hooks/useAuth';
import { LoginPage } from './pages/LoginPage';
import { OverviewPage } from './pages/OverviewPage';

const AIPage = lazy(() => import('./pages/AIPage').then((m) => ({ default: m.AIPage })));
const ApprovalsPage = lazy(() =>
  import('./pages/ApprovalsPage').then((m) => ({ default: m.ApprovalsPage })),
);
const AuditPage = lazy(() => import('./pages/AuditPage').then((m) => ({ default: m.AuditPage })));
const ComparePage = lazy(() =>
  import('./pages/ComparePage').then((m) => ({ default: m.ComparePage })),
);
const ExperimentsPage = lazy(() =>
  import('./pages/ExperimentsPage').then((m) => ({ default: m.ExperimentsPage })),
);
const LayersPage = lazy(() =>
  import('./pages/LayersPage').then((m) => ({ default: m.LayersPage })),
);
const MemoryPage = lazy(() =>
  import('./pages/MemoryPage').then((m) => ({ default: m.MemoryPage })),
);
const PresentationPage = lazy(() =>
  import('./pages/PresentationPage').then((m) => ({ default: m.PresentationPage })),
);
const SimulationPage = lazy(() =>
  import('./pages/SimulationPage').then((m) => ({ default: m.SimulationPage })),
);
const TopologyPage = lazy(() =>
  import('./pages/TopologyPage').then((m) => ({ default: m.TopologyPage })),
);
const TracePage = lazy(() => import('./pages/TracePage').then((m) => ({ default: m.TracePage })));
const TrainingPage = lazy(() =>
  import('./pages/TrainingPage').then((m) => ({ default: m.TrainingPage })),
);

const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, loading } = useAuth();
  if (loading) return <div style={{ padding: 24 }}>Đang kiểm tra phiên đăng nhập...</div>;
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
};

const PageLoader: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <Suspense fallback={<div style={{ padding: 18, color: '#94a3b8' }}>Đang tải trang...</div>}>
    {children}
  </Suspense>
);

export const App: React.FC = () => {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <Layout />
              </ProtectedRoute>
            }
          >
            <Route index element={<OverviewPage />} />
            <Route path="topology" element={<PageLoader><TopologyPage /></PageLoader>} />
            <Route path="simulation" element={<PageLoader><SimulationPage /></PageLoader>} />
            <Route path="trace/:stepId" element={<PageLoader><TracePage /></PageLoader>} />
            <Route path="layers" element={<PageLoader><LayersPage /></PageLoader>} />
            <Route path="training" element={<PageLoader><TrainingPage /></PageLoader>} />
            <Route path="memory" element={<PageLoader><MemoryPage /></PageLoader>} />
            <Route path="approvals" element={<PageLoader><ApprovalsPage /></PageLoader>} />
            <Route path="ai" element={<PageLoader><AIPage /></PageLoader>} />
            <Route path="experiments" element={<PageLoader><ExperimentsPage /></PageLoader>} />
            <Route path="compare" element={<PageLoader><ComparePage /></PageLoader>} />
            <Route path="presentation" element={<PageLoader><PresentationPage /></PageLoader>} />
            <Route path="audit" element={<PageLoader><AuditPage /></PageLoader>} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
};

export default App;
