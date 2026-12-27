import { useAuth } from '../context/useAuth';
import Footer from './Footer';
import Navbar from './Navbar';

export default function Layout({ children }) {
  const { flashMessage, clearFlashMessage } = useAuth();

  return (
    <div className="cricket-shell flex min-h-screen flex-col text-slate-900">
      <Navbar />
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
        {flashMessage && (
          <div role="status" className="mb-6 flex items-center justify-between gap-3 rounded-2xl border border-[#b7dfc1] bg-[#ecf8ef] px-4 py-3 text-xs font-semibold text-[#075c36] shadow-sm">
            <span>{flashMessage}</span>
            <button type="button" onClick={clearFlashMessage} className="shrink-0 font-bold text-[#087044] hover:underline" aria-label="Dismiss notification">Dismiss</button>
          </div>
        )}
        {children}
      </main>
      <Footer />
    </div>
  );
}
