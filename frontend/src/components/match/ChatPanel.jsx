import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/useAuth';
import {
  buildChatWebSocketUrl,
  fetchMatchChat,
  sendMatchChatMessage,
} from '../../services/api';
import Loading from '../Loading';

function mergeChatMessages(existing, incoming) {
  const byId = new Map();
  for (const msg of existing) {
    byId.set(msg.id, msg);
  }
  for (const msg of incoming) {
    byId.set(msg.id, msg);
  }
  return Array.from(byId.values()).sort((a, b) => {
    const timeDiff =
      new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
    if (!Number.isNaN(timeDiff) && timeDiff !== 0) {
      return timeDiff;
    }
    return a.id - b.id;
  });
}

function formatMessageTime(isoString) {
  if (!isoString) return '';
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString(undefined, {
    hour: '2-digit',
    minute: '2-digit',
  });
}

export default function ChatPanel({ matchId }) {
  const { user, isAuthenticated } = useAuth();
  const location = useLocation();
  const isFan = isAuthenticated && user?.role === 'fan';

  const [messagesState, setMessagesState] = useState({
    loading: true,
    error: '',
    items: [],
  });
  const [wsConnected, setWsConnected] = useState(false);
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState('');

  const socketRef = useRef(null);
  const reconnectTimerRef = useRef(null);

  useEffect(() => {
    if (!matchId) return undefined;
    const controller = new AbortController();

    fetchMatchChat(matchId, controller.signal)
      .then((data) => {
        setMessagesState({
          loading: false,
          error: '',
          items: mergeChatMessages([], Array.isArray(data) ? data : []),
        });
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setMessagesState({
          loading: false,
          error: err.message || 'Failed to load chat history.',
          items: [],
        });
      });

    return () => controller.abort();
  }, [matchId]);

  useEffect(() => {
    if (!matchId || !isAuthenticated) return undefined;
    let disposed = false;

    function openChatSocket() {
      if (disposed) return;

      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }

      const ws = new WebSocket(buildChatWebSocketUrl(matchId));
      socketRef.current = ws;

      ws.onopen = () => {
        if (!disposed) setWsConnected(true);
      };

      ws.onerror = () => {
        // Browser emits onclose immediately after onerror.
      };

      ws.onmessage = (event) => {
        let payload;
        try {
          payload = JSON.parse(event.data);
        } catch {
          return;
        }
        if (payload?.type === 'chat_message' && payload.id) {
          setMessagesState((prev) => ({
            ...prev,
            items: mergeChatMessages(prev.items, [payload]),
          }));
        }
      };

      ws.onclose = (closeEvent) => {
        if (disposed || socketRef.current !== ws) return;
        setWsConnected(false);
        if (closeEvent?.code === 4401 || closeEvent?.code === 4403) {
          return;
        }
        reconnectTimerRef.current = setTimeout(openChatSocket, 2500);
      };
    }

    openChatSocket();

    return () => {
      disposed = true;
      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
      if (socketRef.current) {
        const current = socketRef.current;
        socketRef.current = null;
        current.onclose = null;
        current.close();
      }
    };
  }, [matchId, isAuthenticated]);

  async function handleSend(event) {
    event.preventDefault();
    const cleaned = text.trim();
    if (!cleaned) {
      setSendError('Message cannot be empty.');
      return;
    }

    setSending(true);
    setSendError('');

    try {
      const created = await sendMatchChatMessage(matchId, { text: cleaned });
      setMessagesState((prev) => ({
        ...prev,
        items: mergeChatMessages(prev.items, [created]),
      }));
      setText('');
    } catch (err) {
      if (err.status === 422) {
        const reason = err.data?.reason ? ` (${err.data.reason})` : '';
        setSendError(
          `${err.message || 'Message rejected by moderation.'}${reason}`
        );
      } else if (err.status === 429) {
        setSendError(
          err.message ||
            'Rate limit exceeded. Maximum 5 messages allowed per 10 seconds.'
        );
      } else if (err.status === 503) {
        setSendError(
          err.message ||
            'Chat moderation is temporarily unavailable. Please try again later.'
        );
      } else if (err.status === 401) {
        setSendError('Please log in to send chat messages.');
      } else if (err.status === 403) {
        setSendError('Only fan accounts can post chat messages.');
      } else {
        setSendError(err.message || 'Failed to send message.');
      }
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between text-xs">
        <span className="font-bold uppercase tracking-wide text-slate-900">
          Live Match Chat
        </span>
        {isAuthenticated ? (
          <span
            className={`inline-flex items-center gap-1.5 font-semibold ${
              wsConnected ? 'text-[#007A4D]' : 'text-slate-500'
            }`}
          >
            <span
              className={`h-2 w-2 rounded-full ${
                wsConnected ? 'bg-[#007A4D]' : 'bg-slate-400'
              }`}
            />
            {wsConnected ? 'Chat Connected' : 'Connecting Chat...'}
          </span>
        ) : (
          <span className="font-medium text-slate-500">
            Login for live updates
          </span>
        )}
      </div>

      <div className="max-h-80 space-y-2.5 overflow-y-auto rounded-md border border-slate-200 bg-slate-50 p-4">
        {messagesState.loading ? (
          <Loading label="Loading chat messages..." />
        ) : messagesState.error ? (
          <p role="alert" className="text-xs font-medium text-red-700">
            {messagesState.error}
          </p>
        ) : messagesState.items.length === 0 ? (
          <p className="py-6 text-center text-xs text-slate-500">
            No chat messages yet. Start the conversation!
          </p>
        ) : (
          messagesState.items.map((msg) => (
            <div
              key={msg.id}
              className="rounded-md border border-slate-200 bg-white px-3.5 py-2.5 shadow-2xs"
            >
              <div className="flex items-center justify-between gap-2 text-[11px]">
                <span className="font-bold text-[#006B44]">
                  {msg.user?.name || 'Fan'}
                </span>
                <span className="text-slate-400">
                  {formatMessageTime(msg.created_at)}
                </span>
              </div>
              <p className="mt-1 break-words text-sm text-slate-800">
                {msg.text}
              </p>
            </div>
          ))
        )}
      </div>

      {!isAuthenticated ? (
        <div className="rounded-md border border-slate-200 bg-slate-50 p-4 text-xs text-slate-700">
          <span>Sign in with a fan account to join the live chat.</span>
          <Link
            to="/login"
            state={{ from: location }}
            className="ml-3 font-bold text-[#007A4D] hover:underline"
          >
            Login &rarr;
          </Link>
        </div>
      ) : !isFan ? (
        <p className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
          Only fan accounts can post chat messages.
        </p>
      ) : (
        <form onSubmit={handleSend} className="space-y-2.5">
          {sendError && (
            <p
              role="alert"
              className="rounded-md border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-800"
            >
              {sendError}
            </p>
          )}
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              type="text"
              value={text}
              maxLength={500}
              onChange={(e) => {
                setText(e.target.value);
                if (sendError) setSendError('');
              }}
              placeholder="Share your thoughts on the match..."
              aria-label="Chat message"
              className="flex-1 rounded-md border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-[#007A4D] focus:outline-none focus:ring-1 focus:ring-[#007A4D]"
            />
            <button
              type="submit"
              disabled={sending}
              className="shrink-0 rounded-md bg-[#007A4D] px-5 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#00633E] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {sending ? 'Sending...' : 'Send'}
            </button>
          </div>
          <p className="text-[11px] text-slate-500">
            AI moderated • Max 5 messages per 10 seconds • Max 500 characters
          </p>
        </form>
      )}
    </div>
  );
}
