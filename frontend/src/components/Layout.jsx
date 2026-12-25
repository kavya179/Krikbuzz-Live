import { useAuth } from '../context/useAuth';
import Footer from './Footer';
import Navbar from './Navbar';

export default function Layout({ children }) {
  const { flashMessage, clearFlashMessage } = useAuth();

  return (
    <div className="flex min-h-screen flex-col bg-slate-950 text-slate-100">
      <Navbar />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 sm:py-8">
        {flashMessage && (
          <div
            role="status"
            className="mb-6 flex items-center justify-between gap-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs font-medium text-emerald-300"
          >
            <span>{flashMessage}</span>
            <button
              type="button"
              onClick={clearFlashMessage}
              className="shrink-0 text-emerald-400 hover:text-emerald-200"
              aria-label="Dismiss notification"
            >
              Dismiss
            </button>
          </div>
        )}
        {children}
      </main>
      <Footer />
    </div>
  );
}
