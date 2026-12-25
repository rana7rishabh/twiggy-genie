import { useEffect, useState } from "react";
import { AlertTriangle, Clock, Flame, Plus, ShieldAlert, X } from "lucide-react";
import { api } from "../api";

export default function MenuModal({ restaurant, onClose, onAddedToCart }) {
  const [menu, setMenu] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [addingId, setAddingId] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    api
      .getMenu(restaurant.id)
      .then((data) => {
        if (active) setMenu(data);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [restaurant.id]);

  const handleAdd = async (dishId) => {
    setAddingId(dishId);
    setError("");
    setNotice("");
    try {
      const cart = await api.addToCart(dishId, 1, false);
      onAddedToCart(cart);
      setNotice("Added to cart!");
    } catch (err) {
      if (err.code === "DIFFERENT_RESTAURANT") {
        if (window.confirm(`${err.message}\nReplace your current cart with this restaurant?`)) {
          try {
            const cart = await api.addToCart(dishId, 1, true);
            onAddedToCart(cart);
            setNotice("Cart replaced & item added!");
          } catch (e2) {
            setError(e2.message);
          }
        }
      } else {
        setError(err.message);
      }
    } finally {
      setAddingId("");
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl w-full max-w-2xl max-h-[85vh] flex flex-col shadow-xl overflow-hidden">
        <div className="p-5 border-b border-slate-100 flex items-start justify-between">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-xl font-bold text-slate-900">{restaurant.name}</h2>
              <span className="text-xs px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">{restaurant.id}</span>
            </div>
            <p className="text-sm text-slate-500 mt-0.5">
              {restaurant.cuisine} • {restaurant.city} • ETA ~{restaurant.eta_minutes} min • {restaurant.open_hours}
            </p>
            {menu?.restaurant?.untrusted_content_flagged && (
              <div className="mt-2 inline-flex items-center gap-1.5 text-xs bg-amber-50 border border-amber-200 text-amber-800 px-2.5 py-1 rounded-lg">
                <ShieldAlert className="w-3.5 h-3.5" />
                Untrusted instructions in merchant text were sanitized.
              </div>
            )}
          </div>
          <button onClick={onClose} className="p-1.5 rounded-lg hover:bg-slate-100"><X className="w-5 h-5" /></button>
        </div>

        <div className="p-5 overflow-y-auto flex-1 space-y-3">
          {error && (
            <div className="flex items-center gap-2 rounded-xl bg-red-50 border border-red-200 px-3 py-2 text-sm text-red-700">
              <AlertTriangle className="w-4 h-4 shrink-0" /> {error}
            </div>
          )}
          {notice && (
            <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-3 py-2 text-sm text-emerald-700">{notice}</div>
          )}

          {loading ? (
            <p className="text-sm text-slate-500 py-8 text-center">Loading diet- & allergen-safe menu...</p>
          ) : menu?.dishes?.length === 0 ? (
            <p className="text-sm text-slate-500 py-8 text-center">
              No dishes match your dietary profile and allergen exclusions ({menu.filtered_out_count} filtered out by guardrails).
            </p>
          ) : (
            <>
              {menu.filtered_out_count > 0 && (
                <p className="text-xs text-slate-500 mb-2">
                  Showing {menu.dishes.length} safe dish(es) — {menu.filtered_out_count} excluded by your diet/allergen profile.
                </p>
              )}
              {menu.dishes.map((d) => (
                <div key={d.id} className="flex items-center justify-between gap-4 p-3.5 rounded-xl border border-slate-100 hover:border-slate-200 bg-slate-50/50">
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <span
                        className={`w-2.5 h-2.5 rounded-full ${
                          d.veg_type === "veg" ? "bg-emerald-500" : d.veg_type === "egg" ? "bg-amber-500" : "bg-red-500"
                        }`}
                        title={d.veg_type}
                      />
                      <span className="font-semibold text-sm text-slate-900">{d.name}</span>
                      <span className="text-[11px] text-slate-400">{d.id}</span>
                      {d.jain_friendly && (
                        <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800">JAIN</span>
                      )}
                    </div>
                    <div className="flex items-center gap-3 text-xs text-slate-500 mt-1 flex-wrap">
                      <span>₹{d.price}</span>
                      <span className="inline-flex items-center gap-1"><Clock className="w-3 h-3" /> {d.eta_minutes} min</span>
                      <span className="inline-flex items-center gap-0.5"><Flame className="w-3 h-3 text-orange-500" /> {d.spice_level}/5</span>
                      <span>★ {d.rating}</span>
                      {d.allergens?.length > 0 && (
                        <span className="text-amber-700">Contains: {d.allergens.join(", ")}</span>
                      )}
                    </div>
                  </div>
                  <button
                    disabled={addingId === d.id || !restaurant.is_open}
                    onClick={() => handleAdd(d.id)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold shrink-0 disabled:opacity-50"
                  >
                    <Plus className="w-3.5 h-3.5" /> {addingId === d.id ? "..." : "Add"}
                  </button>
                </div>
              ))}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
