import { useState } from "react";
import { AlertTriangle, CheckCircle2, Minus, Plus, ShoppingBag, Trash2, X } from "lucide-react";
import { api } from "../api";

export default function CartDrawer({ cart, onClose, onCartChange, onOrderPlaced }) {
  const [preview, setPreview] = useState(null);
  const [confirmHV, setConfirmHV] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleQty = async (dishId, nextQty) => {
    setError("");
    setPreview(null);
    setConfirmHV(false);
    try {
      const updated = await api.updateCartItem(dishId, nextQty);
      onCartChange(updated);
    } catch (err) {
      setError(err.message);
    }
  };

  const handleClear = async () => {
    setError("");
    setPreview(null);
    setConfirmHV(false);
    try {
      const updated = await api.clearCart();
      onCartChange(updated);
    } catch (err) {
      setError(err.message);
    }
  };

  const handlePreview = async () => {
    setLoading(true);
    setError("");
    setConfirmHV(false);
    try {
      const p = await api.previewOrder();
      setPreview(p);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handlePlace = async () => {
    if (!preview) return;
    setLoading(true);
    setError("");
    try {
      const order = await api.placeOrder(preview.confirmation_id, confirmHV);
      setPreview(null);
      setConfirmHV(false);
      onOrderPlaced(order);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/40 flex justify-end">
      <div className="w-full max-w-md bg-white h-full shadow-2xl flex flex-col">
        <div className="p-5 border-b border-slate-100 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <ShoppingBag className="w-5 h-5 text-brand-500" />
            <h2 className="text-lg font-bold">Your Cart</h2>
          </div>
          <button onClick={onClose} className="p-1.5 rounded-lg hover:bg-slate-100"><X className="w-5 h-5" /></button>
        </div>

        <div className="p-5 flex-1 overflow-y-auto space-y-4">
          {error && (
            <div className="flex items-start gap-2 rounded-xl bg-red-50 border border-red-200 p-3 text-sm text-red-700">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" /> <span>{error}</span>
            </div>
          )}

          {!cart || cart.items.length === 0 ? (
            <p className="text-sm text-slate-500 text-center py-12">Your cart is empty. Browse restaurants or ask Genie!</p>
          ) : (
            <>
              <div className="flex items-center justify-between">
                <div>
                  <p className="font-semibold text-sm">{cart.restaurant_name}</p>
                  <p className="text-xs text-slate-500">ETA ~{cart.eta_minutes} min</p>
                </div>
                <button onClick={handleClear} className="text-xs text-red-600 hover:underline inline-flex items-center gap-1">
                  <Trash2 className="w-3.5 h-3.5" /> Clear
                </button>
              </div>

              <div className="space-y-2.5">
                {cart.items.map((it) => (
                  <div key={it.dish_id} className="flex items-center justify-between p-3 rounded-xl border border-slate-100">
                    <div>
                      <p className="text-sm font-medium">{it.dish_name}</p>
                      <p className="text-xs text-slate-500">₹{it.unit_price_inr} each</p>
                    </div>
                    <div className="flex items-center gap-2">
                      <button onClick={() => handleQty(it.dish_id, it.quantity - 1)} className="w-7 h-7 rounded-lg border border-slate-200 flex items-center justify-center hover:bg-slate-50">
                        <Minus className="w-3.5 h-3.5" />
                      </button>
                      <span className="text-sm font-semibold w-5 text-center">{it.quantity}</span>
                      <button onClick={() => handleQty(it.dish_id, it.quantity + 1)} className="w-7 h-7 rounded-lg border border-slate-200 flex items-center justify-center hover:bg-slate-50">
                        <Plus className="w-3.5 h-3.5" />
                      </button>
                      <span className="text-sm font-semibold w-14 text-right">₹{it.line_total_inr}</span>
                    </div>
                  </div>
                ))}
              </div>

              <div className="rounded-xl bg-slate-50 p-4 space-y-1.5 text-sm">
                <div className="flex justify-between text-slate-600"><span>Subtotal</span><span>₹{cart.subtotal_inr}</span></div>
                <div className="flex justify-between text-slate-600"><span>Delivery</span><span>{cart.delivery_fee_inr === 0 ? "FREE" : `₹${cart.delivery_fee_inr}`}</span></div>
                <div className="flex justify-between text-slate-600"><span>GST (5%)</span><span>₹{cart.tax_inr}</span></div>
                <div className="flex justify-between font-bold text-slate-900 pt-2 border-t border-slate-200">
                  <span>Total</span><span>₹{cart.total_inr}</span>
                </div>
              </div>

              {cart.warnings?.length > 0 && (
                <div className="space-y-1.5">
                  {cart.warnings.map((w, idx) => (
                    <div key={idx} className="flex items-start gap-2 rounded-xl bg-amber-50 border border-amber-200 p-3 text-xs text-amber-800">
                      <AlertTriangle className="w-4 h-4 shrink-0" /> <span>{w}</span>
                    </div>
                  ))}
                </div>
              )}

              {preview && (
                <div className="rounded-xl border-2 border-brand-500 bg-brand-50/40 p-4 space-y-3">
                  <div className="flex items-center gap-2 text-brand-700 font-semibold text-sm">
                    <CheckCircle2 className="w-4 h-4" /> Order Preview Ready
                  </div>
                  <p className="text-xs text-slate-600">
                    Address: <strong>{preview.delivery_address}</strong><br />
                    Confirmation ID: <code className="bg-white px-1 rounded">{preview.confirmation_id}</code>
                  </p>
                  {preview.requires_high_value_confirmation && (
                    <label className="flex items-start gap-2 text-xs text-amber-900 bg-amber-100/80 p-2.5 rounded-lg cursor-pointer">
                      <input type="checkbox" checked={confirmHV} onChange={(e) => setConfirmHV(e.target.checked)} className="mt-0.5" />
                      <span>I explicitly re-confirm placing this high-value order totaling <strong>₹{preview.total_inr}</strong> (over ₹2,000).</span>
                    </label>
                  )}
                  <button
                    disabled={loading || (preview.requires_high_value_confirmation && !confirmHV)}
                    onClick={handlePlace}
                    className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-sm disabled:opacity-50"
                  >
                    {loading ? "Placing Order..." : `Confirm & Place Order (₹${preview.total_inr})`}
                  </button>
                </div>
              )}
            </>
          )}
        </div>

        {cart?.items?.length > 0 && !preview && (
          <div className="p-5 border-t border-slate-100">
            <button
              disabled={loading}
              onClick={handlePreview}
              className="w-full py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 text-white font-semibold text-sm disabled:opacity-50"
            >
              {loading ? "Validating..." : "Preview Order & Get Confirmation ID"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
