import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { AuthProvider, useAuth } from './hooks/useAuth';
import { AIPage } from './pages/AIPage';
import { ApprovalsPage } from './pages/ApprovalsPage';
import { AuditPage } from './pages/AuditPage';
import { ComparePage } from './pages/ComparePage';
import { ExperimentsPage } from './pages/ExperimentsPage';
import { LayersPage } from './pages/LayersPage';
import { LoginPage } from './pages/LoginPage';
import { MemoryPage } from './pages/MemoryPage';
import { OverviewPage } from './pages/OverviewPage';
import { PresentationPage } from './pages/PresentationPage';
import { SimulationPage } from './pages/SimulationPage';
import { TopologyPage } from './pages/TopologyPage';
import { TracePage } from './pages/TracePage';
import { TrainingPage } from './pages/TrainingPage';

const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, loading } = useAuth();
  if (loading) return <div style={{ padding: 24 }}>Đang kiểm tra phiên đăng nhập...</div>;
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
};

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
            <Route path="topology" element={<TopologyPage />} />
            <Route path="simulation" element={<SimulationPage />} />
            <Route path="trace/:stepId" element={<TracePage />} />
            <Route path="layers" element={<LayersPage />} />
            <Route path="training" element={<TrainingPage />} />
            <Route path="memory" element={<MemoryPage />} />
            <Route path="approvals" element={<ApprovalsPage />} />
            <Route path="ai" element={<AIPage />} />
            <Route path="experiments" element={<ExperimentsPage />} />
            <Route path="compare" element={<ComparePage />} />
            <Route path="presentation" element={<PresentationPage />} />
            <Route path="audit" element={<AuditPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
};

export default App;
