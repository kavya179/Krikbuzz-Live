import { Link, Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/useAuth';
import Loading from './Loading';

export default function ProtectedRoute({ children, requiredRole = null }) {
  const { user, isAuthenticated, isInitializing } = useAuth();
  const location = useLocation();

  if (isInitializing) {
    return (
      <div className="rounded-lg border border-slate-200 bg-white shadow-xs">
        <Loading label="Verifying your session..." />
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (requiredRole && user?.role !== requiredRole) {
    return (
      <div
        role="alert"
        className="mx-auto max-w-lg rounded-lg border border-slate-200 bg-white p-6 text-center shadow-xs sm:p-8"
      >
        <span className="inline-block rounded bg-slate-100 px-2.5 py-1 text-xs font-bold uppercase tracking-wide text-slate-700">
          403 • Access Denied
        </span>
        <h1 className="mt-3 text-xl font-bold text-slate-900">
          Admin Access Required
        </h1>
        <p className="mt-2 text-sm text-slate-600">
          Your account role (
          <span className="font-semibold text-slate-900">{user?.role}</span>)
          does not have permission to view the Admin Dashboard.
        </p>
        <Link
          to="/"
          className="mt-5 inline-block rounded bg-[#007A4D] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#00633E]"
        >
          Return to Match Centre
        </Link>
      </div>
    );
  }

  return children;
}
