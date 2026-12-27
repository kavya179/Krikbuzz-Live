import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/useAuth';
import { askMatchQuestion, askRealMatchQuestion } from '../../services/api';

const SUGGESTED_QUESTIONS = [
  {
    category: 'Playing XI',
    text: 'What is the Playing XI and who are captain and keeper?',
  },
  {
    category: 'Batting',
    text: 'Who is the top scorer and what is their strike rate?',
  },
  {
    category: 'Bowling',
    text: 'Who has the best bowling figures and economy rate?',
  },
  {
    category: 'Score & Chase',
    text: 'What is the current score, run rate, and target?',
  },
  {
    category: 'Analysis',
    text: 'Compare both teams and explain turning points.',
  },
];

function getStorageKey(matchId, isRealMatch) {
  return `krikbuzz_ask_${isRealMatch ? 'real' : 'sim'}_${matchId}`;
}

function readStoredHistory(storageKey) {
  try {
    const raw = window.sessionStorage.getItem(storageKey);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function writeStoredHistory(storageKey, list) {
  try {
    if (!list || list.length === 0) {
      window.sessionStorage.removeItem(storageKey);
    } else {
      window.sessionStorage.setItem(storageKey, JSON.stringify(list.slice(0, 12)));
    }
  } catch {
    // Ignore storage unavailability
  }
}

function FormattedAnswer({ text }) {
  const lines = String(text || '').split(/\r?\n/);
  const blocks = [];
  let currentBullets = [];

  function flushBullets() {
    if (currentBullets.length > 0) {
      blocks.push({ type: 'list', items: currentBullets });
      currentBullets = [];
    }
  }

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) {
      flushBullets();
      continue;
    }
    if (/^[-*•]\s+/.test(line)) {
      currentBullets.push(line.replace(/^[-*•]\s+/, ''));
    } else {
      flushBullets();
      blocks.push({ type: 'paragraph', text: line });
    }
  }
  flushBullets();

  if (blocks.length === 0) {
    return <p className="mt-1.5 break-words text-slate-800">{text}</p>;
  }

  return (
    <div className="mt-1.5 space-y-2 text-slate-800">
      {blocks.map((block, idx) =>
        block.type === 'list' ? (
          <ul
            key={idx}
            className="list-disc space-y-1 pl-5 text-sm text-slate-800"
          >
            {block.items.map((item, bIdx) => (
              <li key={bIdx} className="break-words">
                {item}
              </li>
            ))}
          </ul>
        ) : (
          <p key={idx} className="break-words text-sm leading-relaxed">
            {block.text}
          </p>
        )
      )}
    </div>
  );
}

export default function AskMatchPanel({ matchId, isRealMatch = false }) {
  const { isAuthenticated } = useAuth();
  const location = useLocation();
  const storageKey = getStorageKey(matchId, isRealMatch);

  const [question, setQuestion] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [qaList, setQaList] = useState(() => readStoredHistory(storageKey));

  async function submitQuestion(rawQuestion) {
    const cleaned = rawQuestion.trim();
    if (!cleaned) {
      setError('Question cannot be empty.');
      return;
    }

    setSubmitting(true);
    setError('');

    const historyTurns = qaList
      .slice(0, 6)
      .reverse()
      .map((item) => ({ question: item.question, answer: item.answer }));

    try {
      const apiCall = isRealMatch ? askRealMatchQuestion : askMatchQuestion;
      const data = await apiCall(matchId, {
        question: cleaned,
        history: historyTurns,
      });
      setQaList((prev) => {
        const next = [
          { id: Date.now(), question: cleaned, answer: data.answer },
          ...prev,
        ];
        writeStoredHistory(storageKey, next);
        return next;
      });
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

  function handleClearHistory() {
    setQaList([]);
    writeStoredHistory(storageKey, []);
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold uppercase tracking-wide text-slate-900">
            Ask the Match
          </h3>
          <p className="mt-1 text-xs text-slate-600">
            Ask about Playing XI, batting, bowling, match analysis, or follow-ups grounded strictly in this match&apos;s data.
          </p>
        </div>
        {qaList.length > 0 && (
          <button
            type="button"
            onClick={handleClearHistory}
            className="rounded border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-600 hover:border-slate-300 hover:text-slate-900"
          >
            Clear session ({qaList.length})
          </button>
        )}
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
                key={sample.text}
                type="button"
                disabled={submitting}
                onClick={() => setQuestion(sample.text)}
                className="rounded border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:border-[#007A4D] hover:text-[#006B44] disabled:opacity-50"
              >
                <span className="mr-1 font-bold text-[#007A4D]">
                  {sample.category}:
                </span>
                {sample.text}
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
                placeholder="e.g. What is India's 11, top scorer, or bowling figures?"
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
              <FormattedAnswer text={item.answer} />
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
