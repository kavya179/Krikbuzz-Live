import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/useAuth';
import { askMatchQuestion } from '../../services/api';

const SUGGESTED_QUESTIONS = [
  'Who is batting and what is the current score?',
  'What is the current run rate and how many wickets have fallen?',
  'Summarize the current innings.',
  'What happened in the previous over?',
];

export default function AskMatchPanel({ matchId }) {
  const { isAuthenticated } = useAuth();
  const location = useLocation();

  const [question, setQuestion] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [qaList, setQaList] = useState([]);

  async function submitQuestion(rawQuestion) {
    const cleaned = rawQuestion.trim();
    if (!cleaned) {
      setError('Question cannot be empty.');
      return;
    }

    setSubmitting(true);
    setError('');

    try {
      const data = await askMatchQuestion(matchId, { question: cleaned });
      setQaList((prev) => [
        { id: Date.now(), question: cleaned, answer: data.answer },
        ...prev,
      ]);
      setQuestion('');
    } catch (err) {
      if (err.status === 401) {
        setError('Please log in to ask match questions.');
      } else if (err.status === 429) {
        setError(
          err.message ||
            'AI question rate or quota limit reached. Please try again shortly.'
        );
      } else if (err.status === 503) {
        setError(
          err.message ||
            'AI match assistant is temporarily unavailable. Please try again later.'
        );
      } else {
        setError(err.message || 'Could not answer question.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  function handleAsk(event) {
    event.preventDefault();
    submitQuestion(question);
  }

  return (
    <div className="space-y-4">
      <div>
        <h3 className="text-sm font-bold uppercase tracking-wide text-slate-900">
          Ask the Match
        </h3>
        <p className="mt-1 text-xs text-slate-600">
          Ask factual questions about Match #{matchId} grounded strictly in stored scores, innings, overs, and ball deliveries.
        </p>
      </div>

      {!isAuthenticated ? (
        <div className="rounded-md border border-slate-200 bg-slate-50 p-4 text-xs text-slate-700">
          <p>Log in to ask AI questions about this match.</p>
          <div className="mt-3 flex gap-2.5">
            <Link
              to="/login"
              state={{ from: location }}
              className="rounded bg-[#007A4D] px-3.5 py-1.5 font-semibold text-white hover:bg-[#00633E]"
            >
              Login
            </Link>
            <Link
              to="/signup"
              className="rounded border border-slate-300 bg-white px-3.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-100"
            >
              Sign Up
            </Link>
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            {SUGGESTED_QUESTIONS.map((sample) => (
              <button
                key={sample}
                type="button"
                disabled={submitting}
                onClick={() => setQuestion(sample)}
                className="rounded border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:border-[#007A4D] hover:text-[#006B44] disabled:opacity-50"
              >
                {sample}
              </button>
            ))}
          </div>

          <form onSubmit={handleAsk} className="space-y-3">
            {error && (
              <p
                role="alert"
                className="rounded-md border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-800"
              >
                {error}
              </p>
            )}
            <div className="flex flex-col gap-2 sm:flex-row">
              <input
                type="text"
                value={question}
                maxLength={500}
                onChange={(e) => {
                  setQuestion(e.target.value);
                  if (error) setError('');
                }}
                placeholder="e.g. What is the current score and run rate?"
                aria-label="Ask a question about the match"
                className="flex-1 rounded-md border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
              />
              <button
                type="submit"
                disabled={submitting}
                className="shrink-0 rounded-md bg-[#007A4D] px-5 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#00633E] disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitting ? 'Asking Gemini...' : 'Ask Match'}
              </button>
            </div>
          </form>
        </div>
      )}

      {qaList.length > 0 && (
        <div className="space-y-3">
          {qaList.map((item) => (
            <div
              key={item.id}
              className="rounded-md border border-slate-200 bg-slate-50 p-4 text-sm"
            >
              <p className="break-words text-xs font-bold text-[#006B44]">
                Q: {item.question}
              </p>
              <p className="mt-1.5 break-words text-slate-800">{item.answer}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
