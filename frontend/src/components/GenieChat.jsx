import { useEffect, useState } from "react";
import { AlertTriangle, Bot, CheckCircle2, ChevronDown, ChevronUp, MessageSquarePlus, Send, Wrench } from "lucide-react";
import { api } from "../api";

const SUGGESTIONS = [
  "Order something spicy under 300 in 30 min, no peanuts",
  "Get me a light jain lunch",
  "I want prawn curry",
  "Something nice",
  "Order 10 paneer biryanis for the office",
];

export default function GenieChat({ onCartOrOrderChanged }) {
  const [conversations, setConversations] = useState([]);
  const [activeId, setActiveId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [mode, setMode] = useState("");
  const [pendingConf, setPendingConf] = useState(null);
  const [confirmHV, setConfirmHV] = useState(false);
  const [expandedTools, setExpandedTools] = useState({});
  const [error, setError] = useState("");

  const loadConversations = async () => {
    try {
      const list = await api.listConversations();
      setConversations(list);
    } catch {
      // ignore
    }
  };

  useEffect(() => { loadConversations(); }, []);

  const openConversation = async (id) => {
    setError("");
    setPendingConf(null);
    setConfirmHV(false);
    try {
      const c = await api.getConversation(id);
      setActiveId(c.id);
      setMessages(c.messages || []);
    } catch (e) {
      setError(e.message);
    }
  };

  const newChat = () => {
    setActiveId(null);
    setMessages([]);
    setPendingConf(null);
    setConfirmHV(false);
    setError("");
  };

  const sendMessage = async (textOverride = null) => {
    const text = (textOverride ?? input).trim();
    if (!text || sending) return;
    setInput("");
    setError("");
    setSending(true);
    setMessages((prev) => [...prev, { id: `tmp_${Date.now()}`, role: "user", content: text }]);
    try {
      const res = await api.chatGenie(text, activeId);
      setActiveId(res.conversation_id);
      setMode(res.mode);
      setPendingConf(res.pending_confirmation || null);
      setConfirmHV(false);
      setMessages((prev) => [
        ...prev,
        { id: `asst_${Date.now()}`, role: "assistant", content: res.reply, tool_events: res.tool_events },
      ]);
      loadConversations();
      onCartOrOrderChanged();
    } catch (e) {
      setError(e.message);
    } finally {
      setSending(false);
    }
  };

  const handleConfirmPending = async () => {
    if (!pendingConf) return;
    setSending(true);
    setError("");
    try {
      const order = await api.placeOrder(pendingConf.confirmation_id, confirmHV);
      setMessages((prev) => [
        ...prev,
        {
          id: `conf_${Date.now()}`,
          role: "assistant",
          content: `Order **${order.id}** placed at ${order.restaurant_name}! Total ₹${order.total_inr}, ETA ${order.eta_minutes} min.`,
        },
      ]);
      setPendingConf(null);
      setConfirmHV(false);
      onCartOrOrderChanged();
    } catch (e) {
      setError(e.message);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-4 gap-4 h-[calc(100vh-170px)] min-h-[520px]">
      <div className="bg-white rounded-2xl border border-slate-100 p-3 flex flex-col overflow-hidden">
        <button
          onClick={newChat}
          className="w-full mb-3 py-2 px-3 rounded-xl bg-brand-50 text-brand-700 hover:bg-brand-100 text-sm font-semibold inline-flex items-center justify-center gap-1.5"
        >
          <MessageSquarePlus className="w-4 h-4" /> New Chat
        </button>
        <div className="flex-1 overflow-y-auto space-y-1">
          {conversations.map((c) => (
            <button
              key={c.id}
              onClick={() => openConversation(c.id)}
              className={`w-full text-left px-3 py-2 rounded-xl text-xs truncate transition ${
                activeId === c.id ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-50"
              }`}
            >
              {c.title}
            </button>
          ))}
        </div>
      </div>

      <div className="lg:col-span-3 bg-white rounded-2xl border border-slate-100 flex flex-col overflow-hidden shadow-sm">
        <div className="px-5 py-3 border-b border-slate-100 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Bot className="w-5 h-5 text-brand-500" />
            <span className="font-bold text-sm">Genie Ordering Assistant</span>
          </div>
          {mode && (
            <span className={`text-[11px] font-medium px-2.5 py-0.5 rounded-full ${mode === "gemini" ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-800"}`}>
              mode: {mode}
            </span>
          )}
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {messages.length === 0 && (
            <div className="text-center py-8 space-y-4">
              <p className="text-sm text-slate-600">Tell Genie what you're craving. Every order uses real MCP tools & backend guardrails.</p>
              <div className="flex flex-wrap gap-2 justify-center max-w-xl mx-auto">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    onClick={() => sendMessage(s)}
                    className="text-xs px-3 py-1.5 rounded-full border border-slate-200 bg-slate-50 hover:bg-brand-50 hover:border-brand-200 text-slate-700"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m) => (
            <div key={m.id} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
              <div
                className={`max-w-[82%] rounded-2xl px-4 py-2.5 text-sm whitespace-pre-wrap ${
                  m.role === "user" ? "bg-brand-500 text-white" : "bg-slate-100 text-slate-900"
                }`}
              >
                {m.content}
                {m.tool_events?.length > 0 && (
                  <div className="mt-2 pt-2 border-t border-slate-200/70">
                    <button
                      onClick={() => setExpandedTools((p) => ({ ...p, [m.id]: !p[m.id] }))}
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-600 hover:text-slate-900"
                    >
                      <Wrench className="w-3 h-3" />
                      {m.tool_events.length} MCP tool call(s)
                      {expandedTools[m.id] ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                    </button>
                    {expandedTools[m.id] && (
                      <pre className="mt-2 text-[10px] bg-white border border-slate-200 rounded-lg p-2 overflow-x-auto max-h-48 text-slate-700">
                        {JSON.stringify(m.tool_events.map((e) => ({ tool: e.tool, args: e.args, ok: e.ok, error: e.result?.error_code })), null, 2)}
                      </pre>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}

          {pendingConf && (
            <div className="rounded-2xl border-2 border-brand-500 bg-brand-50/40 p-4 space-y-2.5 max-w-lg">
              <div className="flex items-center gap-2 text-brand-700 font-semibold text-sm">
                <CheckCircle2 className="w-4 h-4" /> Explicit Confirmation Required
              </div>
              <p className="text-xs text-slate-700">
                <strong>{pendingConf.restaurant_name}</strong> • Total <strong>₹{pendingConf.total_inr}</strong> • ETA {pendingConf.eta_minutes} min<br />
                Deliver to: {pendingConf.delivery_address}<br />
                Token: <code>{pendingConf.confirmation_id}</code>
              </p>
              {pendingConf.requires_high_value_confirmation && (
                <label className="flex items-start gap-2 text-xs text-amber-900 bg-amber-100 p-2 rounded-lg cursor-pointer">
                  <input type="checkbox" checked={confirmHV} onChange={(e) => setConfirmHV(e.target.checked)} className="mt-0.5" />
                  <span>This order is over ₹2,000. I explicitly re-confirm placing it.</span>
                </label>
              )}
              <button
                disabled={sending || (pendingConf.requires_high_value_confirmation && !confirmHV)}
                onClick={handleConfirmPending}
                className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold disabled:opacity-50"
              >
                Confirm & Place Order (₹{pendingConf.total_inr})
              </button>
            </div>
          )}

          {error && (
            <div className="flex items-center gap-2 rounded-xl bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700">
              <AlertTriangle className="w-4 h-4 shrink-0" /> {error}
            </div>
          )}
        </div>

        <form
          onSubmit={(e) => { e.preventDefault(); sendMessage(); }}
          className="p-3 border-t border-slate-100 flex gap-2"
        >
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask Genie to find dishes, check allergens, preview or track an order..."
            className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm focus:border-brand-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={sending || !input.trim()}
            className="px-4 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 text-white font-semibold text-sm inline-flex items-center gap-1.5 disabled:opacity-50"
          >
            <Send className="w-4 h-4" /> Send
          </button>
        </form>
      </div>
    </div>
  );
}
