import { useEffect, useState } from "react";
import { Clock, RefreshCw, XCircle } from "lucide-react";
import { api } from "../api";

const STATUS_STYLE = {
  PLACED: "bg-blue-50 text-blue-700 border-blue-200",
  CONFIRMED: "bg-indigo-50 text-indigo-700 border-indigo-200",
  PREPARING: "bg-amber-50 text-amber-700 border-amber-200",
  OUT_FOR_DELIVERY: "bg-purple-50 text-purple-700 border-purple-200",
  DELIVERED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  CANCELLED: "bg-red-50 text-red-700 border-red-200",
};

export default function OrdersPanel() {
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      setOrders(await api.listOrders());
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const handleCancel = async (orderId) => {
    const reason = window.prompt("Optional reason for cancellation:", "Changed my mind");
    if (reason === null) return;
    try {
      await api.cancelOrder(orderId, reason);
      await load();
    } catch (e) {
      setError(e.message);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-bold text-slate-900">Your Orders</h2>
        <button onClick={load} className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 px-3 py-1.5 rounded-lg border border-slate-200 bg-white">
          <RefreshCw className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      {error && <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-2.5 text-sm text-red-700">{error}</div>}

      {loading ? (
        <p className="text-sm text-slate-500 py-8 text-center">Loading your orders...</p>
      ) : orders.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-100 p-12 text-center text-sm text-slate-500">
          No orders yet. Explore restaurants or chat with Genie to place your first order!
        </div>
      ) : (
        <div className="space-y-3">
          {orders.map((o) => (
            <div key={o.id} className="bg-white rounded-2xl border border-slate-100 p-5 shadow-sm">
              <div className="flex items-start justify-between gap-4 flex-wrap">
                <div>
                  <div className="flex items-center gap-2.5">
                    <span className="font-bold text-slate-900">{o.restaurant_name}</span>
                    <span className={`text-xs font-semibold px-2.5 py-0.5 rounded-full border ${STATUS_STYLE[o.status] || "bg-slate-50 text-slate-700"}`}>
                      {o.status}
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 mt-1">
                    Order <code>{o.id}</code> • <Clock className="w-3 h-3 inline" /> ETA {o.eta_minutes} min • {o.delivery_address}
                  </p>
                </div>
                <div className="text-right">
                  <p className="font-bold text-slate-900">₹{o.total_inr}</p>
                  {["PLACED", "CONFIRMED"].includes(o.status) && (
                    <button
                      onClick={() => handleCancel(o.id)}
                      className="mt-1 inline-flex items-center gap-1 text-xs text-red-600 hover:underline"
                    >
                      <XCircle className="w-3.5 h-3.5" /> Cancel Order
                    </button>
                  )}
                </div>
              </div>

              <div className="mt-3 pt-3 border-t border-slate-100 flex flex-wrap gap-2">
                {o.items.map((it, idx) => (
                  <span key={idx} className="text-xs bg-slate-50 border border-slate-200 px-2.5 py-1 rounded-lg">
                    {it.quantity}× {it.dish_name} (₹{it.line_total_inr})
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
