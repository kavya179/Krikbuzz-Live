import { useAuth } from '../context/useAuth';
import Footer from './Footer';
import Navbar from './Navbar';

export default function Layout({ children }) {
  const { flashMessage, clearFlashMessage } = useAuth();

  return (
    <div className="flex min-h-screen flex-col bg-[#F4F5F7] text-slate-900">
      <Navbar />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-5 sm:px-6 sm:py-6">
        {flashMessage && (
          <div
            role="status"
            className="mb-5 flex items-center justify-between gap-3 rounded-md border border-[#B7E1CD] bg-[#E6F4EE] px-4 py-2.5 text-xs font-medium text-[#005C3A]"
          >
            <span>{flashMessage}</span>
            <button
              type="button"
              onClick={clearFlashMessage}
              className="shrink-0 font-semibold text-[#007A4D] hover:text-[#005C3A] hover:underline"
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
