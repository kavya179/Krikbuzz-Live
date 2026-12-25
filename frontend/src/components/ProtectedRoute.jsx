import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/useAuth';
import Loading from './Loading';

export default function ProtectedRoute({ children }) {
  const { isAuthenticated, isInitializing } = useAuth();
  const location = useLocation();

  if (isInitializing) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900">
        <Loading label="Verifying your session..." />
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  return children;
}
